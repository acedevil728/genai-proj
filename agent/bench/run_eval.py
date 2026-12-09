"""평가 일괄 실행기 — 케이스마다 Agent 를 돌려 결과·호출 기록·토큰·시간을 저장하고 채점한다.

    python bench/run_eval.py --agent dummy                      # 파이프라인 점검 (API 호출 없음)
    python bench/run_eval.py --agent pht --tag v0               # 평가셋 52건
    python bench/run_eval.py --agent pht --sample 20 --tag try  # 유형별 표본 20건 (빠른 중간 확인)
    python bench/run_eval.py --agent pht --item consistency     # 아이템 2 (평가 모듈)
    python bench/run_eval.py --agent pht --set test --final     # 테스트셋: 개선을 마친 뒤 한 번만

저장 위치: bench/runs/<시각>_<아이템>_<셋>_<태그>/
  run_meta.json, cases/<케이스>/{report.json, report.md, trace.jsonl, case_meta.json}, 채점 결과(score.py)

Agent 모듈 계약 (pht_agent.runner, bench/dummy_agent.py):
  META() -> dict                                   모델·프롬프트 해시 등 실행 조건
  run_case(item, input_text, out_dir) -> dict      {"result": dict, "report_md": str, "usage": {...}, "stop": str}
  · out_dir/trace.jsonl 에는 LLM 으로 보내고 받은 내용(마스킹된 상태)만 쓴다 → 채점이 원본 Recipe ID 누출을 검사한다.
  · Agent 는 정답(expected)을 받지 않는다. 입력 문자열만 받는다.
"""
import argparse
import importlib
import json
import random
import sys
import time
import traceback
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
ROOT = AGENT_DIR.parent
EVAL_DIR = ROOT / "simulator" / "eval"
RUNS = AGENT_DIR / "bench" / "runs"
TEST_LOCK = RUNS / "TEST_LOCK.json"
AGENTS = {"dummy": "bench.dummy_agent", "pht": "pht_agent.runner", "b0": "pht_agent.baseline"}  # b0: Tool 없이 알람 문장만

sys.path.insert(0, str(AGENT_DIR))


def load_split():
    p = EVAL_DIR / "split.json"
    if not p.exists():
        sys.exit("split.json 없음: 먼저 python bench/split.py")
    return json.loads(p.read_text(encoding="utf8"))


def alarm_cases(set_name, only=None, sample=None):
    """(case_id, 입력 문자열, 유형) 목록. 정답은 넘기지 않는다."""
    ids = set(load_split()["alarm"][set_name])
    rows = []
    with open(EVAL_DIR / "eval_set.jsonl", encoding="utf8") as f:
        for line in f:
            c = json.loads(line)
            if c["case_id"] in ids and (not only or c["case_id"] in only):
                rows.append((c["case_id"], c["input"], c["type"]))
    if sample:
        rows = stratified(rows, sample)
    return [(cid, inp) for cid, inp, _ in rows]


def stratified(rows, n, seed=7):
    """유형 비율대로 약 n 건을 고른다 (유형마다 최소 1건이라 n 보다 조금 많을 수 있음). 시드 고정이라 매번 같은 표본."""
    by_type = defaultdict(list)
    for r in rows:
        by_type[r[2]].append(r)
    rng = random.Random(seed)
    picked = []
    for typ, rs in sorted(by_type.items()):
        k = max(1, round(n * len(rs) / len(rows)))
        picked += rng.sample(sorted(rs), min(k, len(rs)))
    return sorted(picked)


def consistency_cases(set_name):
    return [(m, m) for m in load_split()["consistency"][set_name]]


def run_one(agent, item, case_id, input_text, run_dir):
    out = run_dir / "cases" / case_id
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    meta = {"case_id": case_id, "item": item}
    try:
        r = agent.run_case(item, input_text, out)
        (out / "report.json").write_text(json.dumps(r.get("result"), ensure_ascii=False, indent=2), encoding="utf8")
        (out / "report.md").write_text(r.get("report_md") or "", encoding="utf8")
        meta.update(ok=True, stop=r.get("stop"), usage=r.get("usage") or {})
    except Exception as e:  # 한 케이스 실패가 전체를 멈추지 않게
        meta.update(ok=False, error=f"{type(e).__name__}: {e}", tb=traceback.format_exc(limit=5))
    meta["elapsed_sec"] = round(time.time() - t0, 2)
    (out / "case_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8")
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="pht", choices=sorted(AGENTS))
    ap.add_argument("--item", default="alarm", choices=["alarm", "consistency"])
    ap.add_argument("--set", default="eval", choices=["eval", "test"])
    ap.add_argument("--cases", help="쉼표로 구분한 케이스 ID 만 (디버깅용)")
    ap.add_argument("--sample", type=int, help="유형별 표본 N 건 (중간 확인용, 판정은 전체로)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--final", action="store_true", help="테스트셋 실행에 필요 (개선을 마친 뒤 한 번)")
    ap.add_argument("--force", action="store_true", help="테스트셋을 이미 돌렸어도 다시 (기록에 남음)")
    ap.add_argument("--no-score", action="store_true")
    args = ap.parse_args()

    if args.set == "test":
        if not args.final:
            sys.exit("테스트셋은 개선을 마친 뒤 한 번만: --final 을 붙여야 실행된다")
        if TEST_LOCK.exists() and not args.force:
            sys.exit(f"테스트셋을 이미 돌렸다: {TEST_LOCK.read_text(encoding='utf8')}")

    agent = importlib.import_module(AGENTS[args.agent])
    if args.item == "alarm":
        only = set(args.cases.split(",")) if args.cases else None
        cases = alarm_cases(args.set, only, args.sample)
    else:
        cases = consistency_cases(args.set)
    if not cases:
        sys.exit("실행할 케이스가 없음")

    run_id = f"{datetime.now():%Y%m%d-%H%M%S}_{args.item}_{args.set}_{args.tag}"
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True)
    meta = {"run_id": run_id, "agent": args.agent, "item": args.item, "set": args.set, "tag": args.tag,
            "sample": args.sample, "case_ids": [c for c, _ in cases], "workers": args.workers,
            "agent_meta": agent.META(), "started": datetime.now().isoformat(timespec="seconds")}
    (run_dir / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"{run_id}: {len(cases)}건, 동시 {args.workers}")

    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_one, agent, args.item, cid, inp, run_dir): cid for cid, inp in cases}
        for fut in as_completed(futs):
            m = fut.result()
            done += 1
            status = "ok" if m["ok"] else f"실패 {m['error'][:80]}"
            print(f"  [{done}/{len(cases)}] {m['case_id']} {m['elapsed_sec']}s {status}", flush=True)

    meta.update(finished=datetime.now().isoformat(timespec="seconds"), elapsed_sec=round(time.time() - t0, 1))
    (run_dir / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8")
    if args.set == "test":
        TEST_LOCK.write_text(json.dumps({"run_id": run_id, "at": meta["finished"]}, ensure_ascii=False), encoding="utf8")

    if not args.no_score:
        from bench import score
        score.score_run(run_dir, print_summary=True)


if __name__ == "__main__":
    main()
