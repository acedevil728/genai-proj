"""개선 2 반영 확인 (실행 결과로): 과거 사례 검증 규칙이 실제로 작동했는가.

- 예측 문항(FTP 530 5건)이 풀렸는가, 지켜볼 문항(같은 함정의 다른 문항·과거 이력이 맞는 정상 문항)이 그대로인가
- 리포트가 오도하는 과거 사례(ACT-*-91)를 원인 근거로 쓴 문항 수 (전 → 후)
- 리포트 근거에 과거 사례와의 비교(시각·범위·지속·회복)가 적혔는가

    python bench/check_imp2.py bench/runs/<새 run> bench/runs/<기준 run>
"""
import csv
import json
import re
import sys
from pathlib import Path

PREDICTED = ["C001", "C003", "C005", "X01", "Y01"]                       # 기록지 3-2 예측
WATCH = ["C013", "C014", "C015", "C057", "C058", "C059", "X03", "Y02",    # 같은 함정(T15)의 다른 문항
         "C027", "C028", "C029", "C044", "C045", "C019"]
MISLEAD = re.compile(r"ACT-\d{4}-\d{4}-91")
COMPARE = re.compile(r"시각|범위|지속|회복|동시|대수|시간대")


def rows(run):
    with open(Path(run) / "scores.csv", encoding="utf-8-sig") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def report(run, cid):
    p = Path(run) / "cases" / cid / "report.json"
    return json.loads(p.read_text(encoding="utf8")) if p.exists() else {}


def case_evidence(rep):
    return [e for e in rep.get("evidence") or [] if isinstance(e, dict) and e.get("source") == "case"]


def main(new, base):
    n, b = rows(new), rows(base)
    meta = json.loads((Path(new) / "run_meta.json").read_text(encoding="utf8"))
    print(f"설정 지문 {meta.get('agent_meta', {}).get('config_hash')}")
    ok = lambda rs, c: rs.get(c, {}).get("correct") == "True"   # noqa: E731
    print(f"맞음: 기준 {sum(ok(b, c) for c in b)}/{len(b)} → 새 run {sum(ok(n, c) for c in n)}/{len(n)}")
    print("예측 문항:", " ".join(f"{c}{'○' if ok(n, c) else '×'}" for c in PREDICTED))
    worse = [c for c in WATCH if ok(b, c) and not ok(n, c)]
    print(f"지켜볼 문항 {len(WATCH)}건 중 나빠짐: {worse or '없음'}")
    normal = [c for c, r in n.items() if r["type"] in ("정상사유", "정상범위") and r["seen_in_history"] == "True"]
    print(f"과거 이력이 맞는 정상 사유·정상 범위 {len(normal)}건: {sum(ok(n, c) for c in normal)}건 맞음")
    print("풀림:", [c for c in n if ok(n, c) and not ok(b, c)])
    print("나빠짐:", [c for c in n if not ok(n, c) and ok(b, c)])

    def mislead_used(run):
        return [c for c in rows(run) if any(MISLEAD.search(str(e.get("ref", "")) + str(e.get("summary", "")))
                                            and not re.search(r"다르|달라|아니|해당하지|맞지 않|배제|쓰지 않|적용하지 않", str(e.get("summary", "")))
                                            for e in case_evidence(report(run, c)))]
    before, after = mislead_used(base), mislead_used(new)
    print(f"오도 사례(-91)를 원인 근거로 그대로 쓴 문항: {len(before)} → {len(after)}  {after}")
    cmp_n = [c for c in n if any(COMPARE.search(str(e.get("summary", ""))) for e in case_evidence(report(new, c)))]
    print(f"사례 근거에 비교(시각·범위·지속·회복)를 적은 문항: {len(cmp_n)}/{len(n)}")
    for c in PREDICTED:
        r = n[c]
        ev = case_evidence(report(new, c))
        print(f"  {c}: 낸 것 {r['got_verdict']}/{r['got_category']} · Tool {r['tool_calls']} · 사례 근거: "
              + (" | ".join(str(e.get("summary", ""))[:110] for e in ev) or "없음"))


if __name__ == "__main__":
    main(*sys.argv[1:])
