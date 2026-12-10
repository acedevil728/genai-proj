"""개선 3 (effort high → medium) 확인: 비용·시간이 줄었는가, 정답이 유지됐는가, 덜 생각하게 하자 어디가 약해졌는가.

    python bench/check_imp3.py bench/runs/<medium run> bench/runs/<high run>

- run_meta 의 effort 가 실제로 medium 인지
- 건당 출력 토큰·시간·비용·Tool 호출 수 (전 → 후)
- 나빠진 문항마다: 조회 수·필수 근거 확보·낸 답 (전 → 후) — 근거를 덜 찾아서인지, 찾고도 틀렸는지
"""
import csv
import json
import statistics
import sys
from pathlib import Path

WATCH = ["C001", "C003", "C004", "C005", "C012", "C013", "C014", "C015", "C028", "C043", "C067", "X01", "Y01"]  # 기록지 3-3


def load(run):
    with open(Path(run) / "scores.csv", encoding="utf-8-sig") as f:
        rows = {r["case_id"]: r for r in csv.DictReader(f)}
    meta = json.loads((Path(run) / "run_meta.json").read_text(encoding="utf8"))
    summ = json.loads((Path(run) / "summary.json").read_text(encoding="utf8"))
    return rows, meta, summ


def avg(rows, k):
    return statistics.mean(float(r[k] or 0) for r in rows.values())


def main(new, base):
    n, nm, ns = load(new)
    b, bm, bs = load(base)
    print(f"effort: {bm['agent_meta'].get('effort')} → {nm['agent_meta'].get('effort')} · 설정 지문 {nm['agent_meta'].get('config_hash')}")
    ok = lambda rs, c: rs[c]["correct"] == "True"   # noqa: E731
    print(f"맞음 {bs['correct']}/{len(b)} → {ns['correct']}/{len(n)} · 판정 {bs['verdict_acc']} → {ns['verdict_acc']} · Top-3 {bs['top3_acc']} → {ns['top3_acc']}")
    for k, name in (("output_tokens", "출력 토큰/건"), ("elapsed_sec", "시간/건(초)"), ("tool_calls", "Tool 호출/건"), ("cost_usd", "비용/건($)")):
        x, y = avg(b, k), avg(n, k)
        print(f"  {name}: {x:.3f} → {y:.3f} ({(y - x) / x * 100:+.0f}%)" if k == "cost_usd" else f"  {name}: {x:.1f} → {y:.1f} ({(y - x) / x * 100:+.0f}%)")
    print(f"  필수 근거 확보 {bs['evidence_coverage']} → {ns['evidence_coverage']} · Tool 오류율 {bs['tool_error_rate']} → {ns['tool_error_rate']} · 형식 실패 {bs['validation_failed']} → {ns['validation_failed']} · 누출 {ns['recipe_leaks']}")
    over = lambda rs: [c for c, r in rs.items() if int(r["tool_calls"]) > 21]   # noqa: E731
    print(f"  조회 상한 도달(Tool 22회 이상): {len(over(b))} → {len(over(n))}")
    better = [c for c in n if ok(n, c) and not ok(b, c)]
    worse = [c for c in n if not ok(n, c) and ok(b, c)]
    print("풀림:", better)
    print("나빠짐:", worse)
    print("지켜볼 문항 중 나빠짐:", [c for c in worse if c in WATCH], "| 지켜볼 문항 밖에서 나빠짐:", [c for c in worse if c not in WATCH])
    for c in worse + [c for c in n if not ok(n, c) and not ok(b, c)]:
        rb, rn = b[c], n[c]
        tag = "나빠짐" if c in worse else "계속 틀림"
        print(f"  [{tag}] {c} {rn['type']}: Tool {rb['tool_calls']} → {rn['tool_calls']} · 근거 {rb['evidence_hit']}/{rb['evidence_checkable']} → "
              f"{rn['evidence_hit']}/{rn['evidence_checkable']} · 정답 {rn['exp_verdict']}/{rn['exp_category']} · 낸 것 {rn['got_verdict']}/{rn['got_category']}")


if __name__ == "__main__":
    main(*sys.argv[1:])
