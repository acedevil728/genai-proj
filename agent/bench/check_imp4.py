"""개선 4 (query_db 설명에 테이블별 컬럼·시각 컬럼) 확인.

    python bench/check_imp4.py static                      # API 없이: 설명의 컬럼이 실제 DB 와 같은가
    python bench/check_imp4.py run <새 run> <기준 run>      # 실행 결과: 없는 컬럼 오류·근거 확보가 어떻게 바뀌었나
"""
import csv
import json
import re
import sqlite3
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pht_agent.paths import DB_PATH  # noqa: E402

LIMIT_HIT = ["C001", "C004", "C005", "C012", "C013", "C014", "C043", "C067", "X01", "Y01"]   # 기록지 3-4: 기준(high)에서 조회 상한까지 쓴 10건


def static():
    import tools.query_db as q
    desc = q.SPEC["description"]
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    listed = dict(re.findall(r"- (TB_\w+):.*?\n  컬럼: ([^\n(]+)", desc))
    real = {t: [c[1] for c in con.execute(f"PRAGMA table_info({t})")] for t in listed}
    checks = {
        "설명의 테이블 수 = TB_META_TABLE 수": len(listed) == con.execute("SELECT COUNT(*) FROM TB_META_TABLE").fetchone()[0],
        "테이블마다 설명의 컬럼 = 실제 컬럼": bool(listed) and all([c.strip() for c in listed[t].split(",")] == real[t] for t in listed),
        "변경 이력의 시각 컬럼 CHG_DT 가 설명에 있음": "CHG_DT" in listed.get("TB_MASTER_CHANGE_HIST", ""),
        "이전에 짐작한 없는 이름(CHANGE_DT·changed_at·CONFIG_KEY)은 설명에 없음":
            not re.search(r"\b(CHANGE_DT|changed_at|CONFIG_KEY)\b", desc),
        "LIMIT 로 자르지 말라는 안내가 있음": "LIMIT 으로 자르지 말 것" in desc,
        "Tool 이 그대로 동작 (변경 이력 시각 범위 조회)":
            "rows" in q.run("query", None, "SELECT COUNT(*) n FROM TB_MASTER_CHANGE_HIST WHERE CHG_DT >= '2026-11-10'"),
    }
    for k, v in checks.items():
        print(("통과 " if v else "실패 ") + k)
    print(f"설명 길이 {len(desc)}자")
    return all(checks.values())


def errors(run):
    cnt, cases, total = Counter(), set(), 0
    for c in (Path(run) / "cases").iterdir():
        for line in (c / "trace.jsonl").read_text(encoding="utf8").splitlines():
            if '"tool_call"' not in line:
                continue
            e = json.loads(line)
            total += 1
            if "no such column" in str(e.get("output")):
                m = re.search(r"no such column: ([\w.]+)", str(e.get("output")))
                cnt[m.group(1) if m else "?"] += 1
                cases.add(c.name)
    return cnt, cases, total


def rows(run):
    with open(Path(run) / "scores.csv", encoding="utf-8-sig") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def run(new, base):
    n, b = rows(new), rows(base)
    sn = json.loads((Path(new) / "summary.json").read_text(encoding="utf8"))
    sb = json.loads((Path(base) / "summary.json").read_text(encoding="utf8"))
    meta = json.loads((Path(new) / "run_meta.json").read_text(encoding="utf8"))["agent_meta"]
    print(f"effort {meta.get('effort')} · 설정 지문 {meta.get('config_hash')}")
    for name, r in (("기준", base), ("새 run", new)):
        cnt, cases, total = errors(r)
        print(f"{name}: 없는 컬럼 오류 {sum(cnt.values())}/{total} 호출, {len(cases)}건에서 · 자주: {cnt.most_common(4)}")
    print(f"Tool 오류율 {sb['tool_error_rate']} → {sn['tool_error_rate']} · 필수 근거 확보 {sb['evidence_coverage']} → {sn['evidence_coverage']}"
          f" · Tool 호출/건 {sb['tool_calls_avg']} → {sn['tool_calls_avg']} · 건당 ${sb['cost_per_case']} → ${sn['cost_per_case']} · {sb['elapsed_avg_sec']} → {sn['elapsed_avg_sec']}초")
    print(f"맞음 {sb['correct']} → {sn['correct']}/{len(n)} · 4칸 {sb['four_box']} → {sn['four_box']}")
    ok = lambda rs, c: rs[c]["correct"] == "True"   # noqa: E731
    print("풀림:", [c for c in n if ok(n, c) and not ok(b, c)], "| 나빠짐:", [c for c in n if not ok(n, c) and ok(b, c)])
    ev = lambda r: f"{r['evidence_hit']}/{r['evidence_checkable']}"   # noqa: E731
    hit = lambda rs: [c for c in rs if int(rs[c]["tool_calls"]) > 21]   # noqa: E731  (조회 20 + use_skill 을 넘음 = 상한 도달)
    print(f"상한 도달 {len(hit(b))} → {len(hit(n))}건:", hit(n))
    print("기준에서 상한까지 쓴 10건 (Tool 전 → 후, 근거 전 → 후, 맞음):",
          " ".join(f"{c} {b[c]['tool_calls']}→{n[c]['tool_calls']} {ev(b[c])}→{ev(n[c])}{'○' if ok(n, c) else '×'}" for c in LIMIT_HIT))
    for c in [c for c in n if not ok(n, c)]:
        r = n[c]
        print(f"  틀림 {c} {r['type']}: 낸 것 {r['got_verdict']}/{r['got_category']} (정답 {r['exp_category']}) · Tool {r['tool_calls']} · 근거 {ev(r)}")


if __name__ == "__main__":
    if sys.argv[1] == "static":
        sys.exit(0 if static() else 1)
    run(sys.argv[2], sys.argv[3])
