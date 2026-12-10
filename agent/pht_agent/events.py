"""진행 이벤트 (Agent UI 계약 agent/API.md §3) — Tool 호출을 화면의 단계(step)로 바꾸고, 끝나면 근거·리포트를 만든다.

LLM 루프는 이 모듈을 모른다: loop.run_loop 가 hooks.tool_start / tool_end 를 부르고, runner 가 마지막에 finish() 를 부른다.
화면용 내용은 로컬에서 만든다 (LLM 으로 가지 않음) — 근거는 원본 값으로 보여 준다.
"""
import json
import re
import sqlite3
import time
from datetime import datetime

from .paths import DB_PATH, SIM

# 아이템별 단계 계획 (manifest.steps). tool → step key
PLANS = {
    "alarm": [
        {"key": "definition", "title": "알람 정의 조회", "short": "정의", "kind": "lookup", "hint": "알람 마스터·코드 발생 위치"},
        {"key": "code", "title": "코드·문서 읽기", "short": "코드", "kind": "code", "hint": "발생 조건·설정·운영 문서"},
        {"key": "log", "title": "로그 조회", "short": "로그", "kind": "log", "hint": "같은 시각 앞뒤 로그"},
        {"key": "db", "title": "DB 이력 조회", "short": "DB", "kind": "db", "hint": "수집·처리·변경·세션 이력"},
        {"key": "cases", "title": "유사 사례·문서 검색", "short": "사례", "kind": "search", "hint": "과거 조치 이력 (BM25)"},
        {"key": "report", "title": "판정·리포트", "short": "리포트", "kind": "report", "hint": "양식 확인·저장 전 검증"},
    ],
    "consistency": [
        {"key": "extract", "title": "코드 속 알람 추출", "short": "추출", "kind": "code"},
        {"key": "compare", "title": "알람 마스터 대조", "short": "대조", "kind": "lookup"},
        {"key": "code", "title": "발생 조건 확인", "short": "코드", "kind": "code"},
        {"key": "db", "title": "변경 이력 조회", "short": "DB", "kind": "db"},
        {"key": "report", "title": "점검표 작성", "short": "점검표", "kind": "report"},
    ],
}
TOOL_STEP = {"lookup_alarm": "definition", "read_code": "code", "splunk_search": "log", "query_db": "db",
             "search_cases": "cases", "use_skill": "report", "extract_alarms": "extract", "compare_master": "compare"}
SOURCE_STEP = {"code": "code", "config": "code", "doc": "code", "log": "log", "db": "db", "case": "cases"}
VERDICT_BADGE = {"fault": ("장애", "fault"), "normal_reason": ("정상 사유", "ok"), "noise": ("정상 범위", "ok"),
                 "undetermined": ("판단 보류", "warn")}
LANG = {".java": "java", ".cs": "csharp", ".md": "markdown", ".json": "json", ".xml": "xml", ".sql": "sql"}
LEVELS = {"INFO", "WARN", "ERROR", "FATAL", "DEBUG"}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class StepTracker:
    """Tool 호출 → step_start / tool_call / step_end. 결과는 근거를 만들 때 다시 쓴다."""

    def __init__(self, item: str, emit):
        self.item = item
        self.emit = emit
        self.current = None        # 지금 진행 중인 step key
        self.started_at = {}
        self.stats = {}            # step → [호출 수, 오류 수]
        self.calls = []            # (tool, input, output, ok) — 원본 값 (로컬 전용)
        self.n = 0

    def _start(self, step):
        if self.current == step:
            return
        self._end(self.current)
        self.current = step
        self.started_at[step] = time.time()
        self.emit("step_start", {"step": step, "ts": now()})

    def _end(self, step, final=False):
        if not step:
            return
        calls, errs = self.stats.get(step, [0, 0])
        status = "warn" if calls and errs == calls else "ok"
        summary = f"Tool {calls}회" + (f" (오류 {errs})" if errs else "") if calls else "완료"
        self.emit("step_end", {"step": step, "status": status, "summary": summary,
                               "elapsed_ms": int((time.time() - self.started_at.get(step, time.time())) * 1000)})
        if self.current == step:
            self.current = None

    # loop.run_loop 가 부르는 훅
    def tool_start(self, name, inp):
        step = TOOL_STEP.get(name, "report")
        self._start(step)
        self.n += 1
        self.emit("tool_call", {"step": step, "call_id": f"c{self.n}", "tool": name, "input": inp, "ts": now()})

    def tool_end(self, name, inp, out, ok):
        step = TOOL_STEP.get(name, "report")
        s = self.stats.setdefault(step, [0, 0])
        s[0] += 1
        s[1] += 0 if ok else 1
        self.calls.append((name, inp, out, ok))

    def finish(self, result, report_md, masker, usage, elapsed, model, errors):
        """마무리: 리포트 단계 → 근거 → 본문 → done."""
        self._start("report")
        evidence = build_evidence(result, self.calls) if self.item == "alarm" else []
        for ev in evidence:
            self.emit("evidence", {"evidence": ev})
        self._end("report")
        for chunk in _chunks(report_md):
            self.emit("report_delta", {"text": chunk})
        display = alarm_display(result, masker, usage, elapsed, model, errors, [e["id"] for e in evidence]) \
            if self.item == "alarm" else consistency_display(result, usage, elapsed, model, errors)
        self.emit("done", {"report": display})


def _chunks(text, size=400):
    out, buf = [], ""
    for line in (text or "").splitlines(keepends=True):
        if len(buf) + len(line) > size and buf:
            out.append(buf)
            buf = ""
        buf += line
    if buf:
        out.append(buf)
    return out


# ---------------------------------------------------------------- 근거 (모델이 쓴 E 번호 + 실제 조회 결과)
def build_evidence(result, calls):
    out = []
    for ev in result.get("evidence") or []:
        if not isinstance(ev, dict) or not ev.get("id"):
            continue
        src = ev.get("source", "doc")
        base = {"id": ev["id"], "step": SOURCE_STEP.get(src, "code"), "title": (ev.get("ref") or ev["id"])[:80],
                "summary": ev.get("summary", "")}
        try:
            built = {"code": _code, "config": _code, "doc": _code, "db": _db, "log": _log, "case": _case}.get(src, _code)(ev, calls)
        except Exception:  # 근거 꾸미기가 실패해도 분석 결과는 보여 준다
            built = None
        out.append({**base, **(built or _text(ev, src))})
    return out


def _text(ev, src):
    return {"kind": "query", "source": src, "language": "text", "query": ev.get("ref", ""), "columns": ["확인한 사실"],
            "rows": [[ev.get("summary", "")]]}


PATH_RE = re.compile(r"((?:sample_system|docs_ops)/[\w./\-]+?\.\w+)(?::(\d+))?")


def _code(ev, calls):
    m = PATH_RE.search(ev.get("ref", ""))
    if not m:
        return None
    f = SIM / m.group(1)
    if not f.exists():
        return None
    lines = f.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    line = int(m.group(2)) if m.group(2) else None
    start = max(1, (line or 1) - 6)
    end = min(len(lines), start + 14)
    return {"kind": "code", "file": m.group(1), "start_line": start, "lang": LANG.get(f.suffix, "plaintext"),
            "code": "\n".join(lines[start - 1:end]), "highlight": [line] if line else []}


def _db(ev, calls):
    tables = {t.upper() for t in re.findall(r"TB_[A-Z_]+", (ev.get("ref", "") + " " + ev.get("summary", "")).upper())}
    hits = [(i, o) for (n, i, o, ok) in calls if n == "query_db" and ok and i.get("action") == "query" and o.get("rows")]
    pick = next((c for c in reversed(hits) if any(t in (c[0].get("sql") or "").upper() for t in tables)), None)
    if not pick:
        return None
    i, o = pick
    return {"kind": "query", "source": "db", "language": "sql", "query": i.get("sql", ""), "columns": o["columns"],
            "rows": o["rows"][:20], "total_rows": o.get("returned")}


def _log(ev, calls):
    hits = [(i, o) for (n, i, o, ok) in calls if n == "splunk_search" and ok and o.get("total")]
    if not hits:
        return None
    ref = (ev.get("ref", "") + " " + ev.get("summary", "")).lower()
    pick = next((c for c in reversed(hits) if any(k.lower() in ref for k in (c[0].get("keywords") or []))), hits[-1])
    lines = []
    for e in pick[1].get("events", [])[:15]:
        raw = e.get("_raw", "")
        lvl = raw[24:30].strip()
        lines.append({"ts": raw[:23], "level": lvl if lvl in LEVELS else "INFO", "source": e.get("host", ""),
                      "text": raw[30:].strip()})
    return {"kind": "log", "lines": lines} if lines else None


def _case(ev, calls):
    m = re.search(r"ACT-\d{4}-\d{4}-\d{2}", ev.get("ref", "") + " " + ev.get("summary", ""))
    if not m:
        return None
    aid = m.group(0)
    sim = 0.5
    for (n, i, o, ok) in calls:
        if n == "search_cases" and ok and o.get("results"):
            top = o["results"][0]["score"] or 1
            for r in o["results"]:
                if r["id"] == aid:
                    sim = round(min(1.0, r["score"] / top), 2)
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT ACTION_DT, ROOT_CAUSE, ACTION_DESC FROM TB_ACTION_HIST WHERE ACTION_ID=?", (aid,)).fetchone()
    finally:
        con.close()
    if not row:
        return None
    return {"kind": "case", "case_id": aid, "similarity": sim, "occurred": row[0], "root_cause": row[1], "action": row[2]}


# ---------------------------------------------------------------- 화면용 리포트 (ReportDisplay)
def _trace(usage, elapsed, model):
    return {"model": model, "tool_calls": usage.get("tool_calls", 0), "elapsed_sec": round(elapsed, 1),
            "input_tokens": usage.get("input_tokens", 0) + usage.get("cache_read", 0) + usage.get("cache_write", 0),
            "output_tokens": usage.get("output_tokens", 0)}


def alarm_display(result, masker, usage, elapsed, model, errors, ev_ids):
    v = result.get("verdict", "undetermined")
    label, tone = VERDICT_BADGE.get(v, ("판단 보류", "warn"))
    cands = [c for c in result.get("candidates") or [] if isinstance(c, dict)]
    chips = []
    if v in ("normal_reason", "noise"):
        chips.append({"label": "조치 불필요", "tone": "ok"})
    if result.get("alarm_registered") is False:
        chips.append({"label": "마스터 미등록", "tone": "warn"})
    code = None
    for loc in result.get("code_locations") or []:
        if isinstance(loc, dict):
            code = f"{loc.get('class')}.{loc.get('method')}"
            break
    sections = []
    if len(cands) > 1:
        sections.append({"title": "다른 원인 후보", "items": [f"{c.get('category')} ({c.get('confidence')}) — {c.get('cause', '')}"
                                                         for c in cands[1:]]})
    if result.get("actions"):
        sections.append({"title": "조치", "items": [str(a) for a in result["actions"]]})
    notices = []
    if masker.to_raw:
        notices.append({"tone": "info", "text": f"Recipe ID {len(masker.to_raw)}건은 LLM 에 토큰으로만 전달됐습니다 (화면에서만 복원)."})
    if errors:
        notices.append({"tone": "warn", "text": "리포트 형식 검증을 통과하지 못해 판단 보류로 저장했습니다: " + "; ".join(errors)[:200]})
    return {
        "summary": {"badge": {"label": label, "tone": tone}, "headline": result.get("root_cause", ""),
                    "subject": code, "tag": result.get("category") or None,
                    "confidence": cands[0].get("confidence") if cands else None, "evidence": ev_ids, "chips": chips},
        "sections": sections, "notices": notices,
        "masking": [{"token": t, "value": r} for t, r in masker.to_raw.items()],
        "trace": _trace(usage, elapsed, model), "data": result,
    }


def consistency_display(result, usage, elapsed, model, errors):
    fs = [f for f in result.get("findings") or [] if isinstance(f, dict)]
    by_type = {}
    for f in fs:
        by_type.setdefault(f.get("type"), []).append(f)
    label = f"불일치 {len(fs)}건" if fs else "불일치 없음"
    sections = [{"title": t, "items": [f"{f.get('alarm_code')} — {f.get('evidence', '')}" for f in items]}
                for t, items in by_type.items()]
    notices = [{"tone": "warn", "text": "점검표 형식 검증 실패: " + "; ".join(errors)[:200]}] if errors else []
    return {
        "summary": {"badge": {"label": label, "tone": "warn" if fs else "ok"},
                    "headline": ", ".join(f"{t} {len(v)}" for t, v in by_type.items()) or "불일치 없음",
                    "subject": ", ".join(result.get("modules") or []), "tag": "CONSISTENCY"},
        "sections": sections, "notices": notices, "trace": _trace(usage, elapsed, model), "data": result,
    }


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
