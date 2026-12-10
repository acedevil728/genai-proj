"""Agent 서비스 — 실제 Agent 를 Agent UI 계약(/v1, agent/API.md)으로 띄운다.

    python service.py --item alarm --port 8100          # 아이템 1: 알람 원인 분석
    python service.py --item consistency --port 8101    # 아이템 2: 코드↔마스터 불일치 점검

- POST /v1/analyze 에서 분석을 백그라운드로 시작하고, 진행 이벤트를 기록에 쌓는다.
- GET /v1/analyze/{id}/stream 은 쌓인 이벤트를 처음부터 보내고, 끝날 때까지 새 이벤트를 이어서 보낸다 (늦게 붙어도·다시 붙어도 같음).
- 기록은 out/service/<item>/records/*.json 에 남는다 (재시작해도 이력 유지). 실행 기록(trace)은 out/service/<item>/runs/<id>/.
- 표준 라이브러리 HTTP 서버. UI 백엔드(Spring)가 /api/agents/{id}/... 를 여기 /v1/... 로 중계한다.
"""
import argparse
import json
import re
import shutil
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(AGENT_DIR))

from pht_agent import runner  # noqa: E402
from pht_agent.config import settings  # noqa: E402
from pht_agent.events import PLANS, now  # noqa: E402

STORE_DIR = AGENT_DIR / "out" / "service"
EXAMPLES_DIR = AGENT_DIR / "examples"
MAX_PARALLEL = 2
TYPE_TONE = {"정상사유": "ok", "정상범위": "ok", "답없음": "neutral", "미등록": "warn", "DB": "fault", "리소스": "warn"}

MANIFESTS = {
    "alarm": {
        "name": "Photo 알람 분석 Agent",
        "description": "알람 한 줄을 받아 코드·로그·DB·과거 조치 이력을 직접 조회하고, 판정(장애/정상)·원인·근거·조치를 리포트로 냅니다.",
        "steps": PLANS["alarm"],
        "input": {"placeholder": "알람 로그 한 줄이나 이벤트 JSON 을 붙여 넣으세요",
                  "hint": "우상단 '테스트 질문' 에서 평가셋 질문을 골라 볼 수 있습니다"},
        "notice": "Recipe ID 는 LLM 에 보내기 전에 마스킹됩니다. 분석 1건에 30~60초 걸립니다.",
        "feedback": {"correction_label": "실제 원인"},
    },
    "consistency": {
        "name": "알람 정합성 점검 Agent",
        "description": "모듈 하나의 코드 속 알람과 알람 마스터를 대조해 미등록·폐기·레벨·문구 불일치·중복 사용을 찾습니다.",
        "steps": PLANS["consistency"],
        "input": {"placeholder": "점검할 모듈 이름 (COL, PRS, PRC, SND, MON, COM, UI)"},
        "notice": "점검 1건에 20~40초 걸립니다.",
        "feedback": {"correction_label": "놓친·잘못 낸 항목"},
    },
}


# ---------------------------------------------------------------- 기록 저장소
class Store:
    def __init__(self, item: str):
        self.dir = STORE_DIR / item
        (self.dir / "records").mkdir(parents=True, exist_ok=True)
        self.records, self.threads = {}, {}
        self.cond = threading.Condition()
        for f in sorted((self.dir / "records").glob("*.json")):
            rec = json.loads(f.read_text(encoding="utf8"))
            if rec["status"] == "running":   # 서비스가 꺼질 때 돌던 것
                rec["status"] = "stopped"
            self.records[rec["analysis_id"]] = rec
        for rec in sorted(self.records.values(), key=lambda r: r["created_at"]):
            self.threads.setdefault(rec["thread_id"], []).append(rec["analysis_id"])

    def save(self, rec):
        (self.dir / "records" / f"{rec['analysis_id']}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf8")

    def new(self, text: str, tid=None) -> dict:
        aid = "an_" + uuid.uuid4().hex[:10]
        tid = tid if tid in self.threads else (tid or "th_" + uuid.uuid4().hex[:10])
        rec = {"analysis_id": aid, "thread_id": tid, "input": text, "created_at": now(), "status": "running", "events": []}
        with self.cond:
            self.records[aid] = rec
            self.threads.setdefault(tid, []).append(aid)
        self.save(rec)
        return rec

    def push(self, rec, etype: str, data: dict):
        with self.cond:
            rec["events"].append({"type": etype, **data})
            self.cond.notify_all()

    def finish(self, rec, status: str):
        with self.cond:
            rec["status"] = status
            self.cond.notify_all()
        self.save(rec)

    def delete_thread(self, tid: str) -> int:
        """대화 하나를 지운다: 기록 파일, 실행 기록(runs/<id>), 피드백 줄. 진행 중이면 지우지 않고 -1."""
        with self.cond:
            aids = self.threads.get(tid)
            if aids is None:
                return 0
            if any(self.records[a]["status"] == "running" for a in aids):
                return -1
            for a in aids:
                self.records.pop(a, None)
                (self.dir / "records" / f"{a}.json").unlink(missing_ok=True)
                shutil.rmtree(self.dir / "runs" / a, ignore_errors=True)
            del self.threads[tid]
        self._drop_feedback(set(aids))
        return len(aids)

    def _drop_feedback(self, aids: set):
        f = self.dir / "feedback.jsonl"
        if not f.exists():
            return
        keep = [ln for ln in f.read_text(encoding="utf8").splitlines()
                if ln.strip() and json.loads(ln).get("analysis_id") not in aids]
        f.write_text("".join(ln + "\n" for ln in keep), encoding="utf8")


def analyze(store: Store, rec: dict, item: str, sem: threading.Semaphore):
    with sem:
        out_dir = store.dir / "runs" / rec["analysis_id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        store.push(rec, "plan", {"steps": PLANS[item]})
        try:
            r = runner.run_case(item, rec["input"].strip() if item == "alarm" else rec["input"].strip().upper(), out_dir,
                                on_event=lambda t, d: store.push(rec, t, d))
            (out_dir / "report.json").write_text(json.dumps(r["result"], ensure_ascii=False, indent=2), encoding="utf8")
            (out_dir / "report.md").write_text(r["report_md"], encoding="utf8")
            store.finish(rec, "done")
        except Exception as e:  # API 오류·설정 오류 등은 화면에 그대로 알린다 (키 값은 메시지에 없음)
            store.push(rec, "error", {"message": f"{type(e).__name__}: {str(e)[:300]}"})
            store.finish(rec, "error")


# ---------------------------------------------------------------- 예시·테스트 질문
def _label(text: str) -> str:
    code = re.search(r"[A-Z]{2,3}-[FEWI]-\d{4}", text)
    msg = re.search(r'(?:msg|message)"?\s*[:=]\s*"([^"]{0,60})', text)
    first = text.strip().splitlines()[0][:50] if text.strip() else ""
    return f"{code.group(0) if code else ''} {msg.group(1) if msg else first}".strip()


def examples(item: str) -> list:
    if item == "consistency":
        return [{"id": m, "label": f"{m} 모듈 점검", "tag": "평가 모듈", "input": m} for m in ("COL", "PRS", "PRC", "COM", "UI")]
    out = []
    for f in sorted(EXAMPLES_DIR.glob("*.txt")):
        text = f.read_text(encoding="utf-8-sig").strip()
        out.append({"id": f"demo-{f.stem}", "label": _label(text), "tag": f.stem, "kind": {"label": "데모", "tone": "info"},
                    "input": text})
    q = EXAMPLES_DIR / "eval_questions.jsonl"
    if q.exists():
        for line in q.read_text(encoding="utf8").splitlines():
            c = json.loads(line)
            out.append({"id": c["case_id"], "label": _label(c["input"]), "tag": f"{c['case_id']} · {c['input_format']}",
                        "kind": {"label": c["type"], "tone": TYPE_TONE.get(c["type"], "info")}, "input": c["input"]})
    return out


# ---------------------------------------------------------------- HTTP
def make_handler(item: str, store: Store, sem: threading.Semaphore):
    manifest = {**MANIFESTS[item], "version": f"v0 · {runner.config_hash()}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "pht-agent/0.1"

        def log_message(self, fmt, *args):
            print(f"{self.log_date_time_string()} {self.headers.get('X-Request-Id', '-')} {fmt % args}", flush=True)

        def _json(self, status: int, obj):
            b = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except json.JSONDecodeError:
                return self._json(400, {"error": "INVALID_REQUEST", "message": "invalid json"})
            if self.path == "/v1/analyze":
                text = (body.get("input") or "").strip()
                if not text:
                    return self._json(400, {"error": "INVALID_REQUEST", "message": "input 이 비었음"})
                rec = store.new(text, body.get("thread_id"))
                threading.Thread(target=analyze, args=(store, rec, item, sem), daemon=True).start()
                return self._json(200, {"analysis_id": rec["analysis_id"], "thread_id": rec["thread_id"]})
            if self.path == "/v1/feedback":
                rec = store.records.get(body.get("analysis_id"))
                if not rec:
                    return self._json(404, {"error": "NOT_FOUND", "message": "analysis not found"})
                rec["feedback"] = body
                store.save(rec)
                with open(store.dir / "feedback.jsonl", "a", encoding="utf8") as f:
                    f.write(json.dumps({**body, "at": now(), "input": rec["input"]}, ensure_ascii=False) + "\n")
                return self._json(200, {})
            self._json(404, {"error": "NOT_FOUND", "message": self.path})

        def do_DELETE(self):
            p = self.path.split("?")[0]
            if p == "/v1/history":   # 전체 삭제 (진행 중인 대화는 남긴다)
                done = skipped = 0
                for tid in list(store.threads):
                    n = store.delete_thread(tid)
                    done += n > 0
                    skipped += n < 0
                return self._json(200, {"deleted_threads": done, "skipped_running": skipped})
            m = re.fullmatch(r"/v1/thread/([\w-]+)", p)
            if m:
                n = store.delete_thread(m.group(1))
                if n == 0:
                    return self._json(404, {"error": "NOT_FOUND", "message": m.group(1)})
                if n < 0:
                    return self._json(409, {"error": "CONFLICT", "message": "분석이 진행 중인 대화는 지울 수 없습니다"})
                return self._json(200, {"deleted": n})
            self._json(404, {"error": "NOT_FOUND", "message": p})

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/v1/health":
                return self._json(200, {"status": "UP", "item": item})
            if p == "/v1/manifest":
                return self._json(200, manifest)
            if p == "/v1/examples":
                return self._json(200, examples(item))
            if p == "/v1/history":
                items = []
                for tid, aids in store.threads.items():
                    first, last = store.records[aids[0]], store.records[aids[-1]]
                    done = next((e for e in reversed(last["events"]) if e["type"] == "done"), None)
                    title = first["input"].strip().splitlines()[0] if first["input"].strip() else "대화"
                    items.append({"thread_id": tid, "title": _label(first["input"]) or title[:40], "created_at": first["created_at"],
                                  "last_status": last["status"], "badge": done["report"]["summary"].get("badge") if done else None,
                                  "turns": len(aids)})
                return self._json(200, sorted(items, key=lambda x: x["created_at"], reverse=True))
            m = re.fullmatch(r"/v1/thread/([\w-]+)", p)
            if m:
                return self._json(200, [store.records[a] for a in store.threads.get(m.group(1), [])])
            m = re.fullmatch(r"/v1/report/([\w-]+)", p)
            if m:
                rec = store.records.get(m.group(1))
                return self._json(200, rec) if rec else self._json(404, {"error": "NOT_FOUND", "message": m.group(1)})
            m = re.fullmatch(r"/v1/analyze/([\w-]+)/stream", p)
            if m:
                return self._stream(m.group(1))
            self._json(404, {"error": "NOT_FOUND", "message": p})

        def _stream(self, aid: str):
            rec = store.records.get(aid)
            if not rec:
                return self._json(404, {"error": "NOT_FOUND", "message": aid})
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            sent = 0
            try:
                while True:
                    with store.cond:
                        if sent >= len(rec["events"]) and rec["status"] == "running":
                            store.cond.wait(timeout=15)
                        batch = rec["events"][sent:]
                        finished = rec["status"] != "running"
                    if not batch and not finished:
                        self.wfile.write(b": ping\n\n")   # 15초 넘게 조용하면 연결 유지용 주석
                    for ev in batch:
                        data = {k: v for k, v in ev.items() if k != "type"}
                        self.wfile.write(f"event: {ev['type']}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
                    self.wfile.flush()
                    sent += len(batch)
                    if finished and sent >= len(rec["events"]):
                        break
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # 화면이 끊어도 분석은 계속된다 (다시 붙으면 처음부터 재생)

    return Handler


def main():
    ap = argparse.ArgumentParser(description="Photo 알람 분석 Agent 서비스 (/v1)")
    ap.add_argument("--item", choices=sorted(MANIFESTS), default="alarm")
    ap.add_argument("--port", type=int, default=8100)
    args = ap.parse_args()
    s = settings()  # 키가 없으면 여기서 멈춘다 (키 값은 출력하지 않음)
    store = Store(args.item)
    sem = threading.Semaphore(MAX_PARALLEL)
    print(f"agent service '{args.item}' on http://127.0.0.1:{args.port} · 모델 {s.model} · 기록 {len(store.records)}건", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.item, store, sem)).serve_forever()


if __name__ == "__main__":
    main()
