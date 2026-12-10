"""개선 1 반영 확인 (실행 결과로): 새 run 에서 use_skill 이 한도에 막혔는지, 형식 실패가 남았는지, 예측 문항이 풀렸는지.

    python bench/check_imp1.py bench/runs/<새 run> bench/runs/<기준 run> [bench/runs/<기준 2회차>]
"""
import csv
import json
import sys
from pathlib import Path

PREDICTED = ["C001", "C003", "C010", "C014", "C015", "C027", "C031"]   # 기록지 3-1 예측
WATCH = ["C043"]                                                       # 안 풀릴 수 있다고 한 문항


def rows(run):
    with open(Path(run) / "scores.csv", encoding="utf-8-sig") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def trace_calls(run, cid):
    p = Path(run) / "cases" / cid / "trace.jsonl"
    if not p.exists():
        return []
    return [e for e in map(json.loads, p.read_text(encoding="utf8").splitlines()) if e.get("type") == "tool_call"]


def main(new, base, base2=None):
    n, b = rows(new), rows(base)
    b2 = rows(base2) if base2 else {}
    meta = json.loads((Path(new) / "run_meta.json").read_text(encoding="utf8"))
    print(f"설정 지문 {meta.get('agent_meta', {}).get('config_hash')} · 상한 제외 {meta.get('agent_meta', {}).get('max_tool_calls_exempt')}")

    skill_blocked, skill_missing, over_limit = [], [], []
    for cid in n:
        calls = trace_calls(new, cid)
        skills = [c for c in calls if c.get("name") == "use_skill"]
        if any("한도" in str(c.get("output", "")) for c in skills):
            skill_blocked.append(cid)
        if not any(c.get("ok") for c in skills):
            skill_missing.append(cid)
        if sum(1 for c in calls if c.get("name") != "use_skill") > 20:
            over_limit.append(cid)
    fmt_fail = [c for c, r in n.items() if r["validation_errors"] not in ("0", "")]
    print(f"use_skill 이 한도에 막힌 문항: {skill_blocked or '없음'}")
    print(f"use_skill 을 정상으로 읽지 못한 문항: {skill_missing or '없음'}")
    print(f"조회 Tool 이 20회를 넘은 문항(한도 오류를 받은 문항): {over_limit or '없음'}")
    print(f"형식 실패(저장 전 검증 끝내 실패): {fmt_fail or '없음'}")

    ok = lambda rs, c: rs.get(c, {}).get("correct") == "True"   # noqa: E731
    print(f"맞음: 기준 {sum(ok(b, c) for c in b)}/{len(b)}" + (f" · 기준 2회차 {sum(ok(b2, c) for c in b2)}/{len(b2)}" if b2 else "")
          + f" → 새 run {sum(ok(n, c) for c in n)}/{len(n)}")
    print("예측 문항:", " ".join(f"{c}{'○' if ok(n, c) else '×'}" for c in PREDICTED), "| 지켜볼 문항:",
          " ".join(f"{c}{'○' if ok(n, c) else '×'}" for c in WATCH))
    print("풀림:", [c for c in n if ok(n, c) and not ok(b, c)])
    print("나빠짐:", [c for c in n if not ok(n, c) and ok(b, c)])
    if b2:
        print("나빠짐 중 기준 2회차에서도 틀렸던 것(흔들림):", [c for c in n if not ok(n, c) and ok(b, c) and not ok(b2, c)])
    for c in [c for c in n if not ok(n, c)]:
        r = n[c]
        print(f"  틀림 {c} {r['type']}: 정답 {r['exp_verdict']}/{r['exp_category']} · 낸 것 {r['got_verdict']}/{r['got_category']}"
              f" · Tool {r['tool_calls']} · 검증오류 {r['validation_errors']}")


if __name__ == "__main__":
    main(*sys.argv[1:])
