"""예시 데이터 전체 생성.

    python generator/build_all.py

산출물
- data/db/photo_ops.sqlite          SQLite (기준·이력·메타)
- data/ddl/sqlite_ddl.sql, oracle_mapping.md
- data/alarm_master.csv             운영자 관리 원본 (엑셀 대체)
- data/splunk/pht_app_YYYY-MM-DD.jsonl   Splunk Mock 원본 이벤트
- eval/  (Agent 접근 금지) scenarios.json, eval_set.jsonl, alarm_in_code_truth.csv, generation_report.json
"""
from __future__ import annotations

import csv
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import contract as C  # noqa: E402
from gen import evalset, history, scenarios, schema, world  # noqa: E402
from gen.code_index import CodeIndex  # noqa: E402
import extra_cases  # noqa: E402
import extra_traps  # noqa: E402
from gen.common import DETAIL_END, DETAIL_START, SEED, Out, Rng, ts  # noqa: E402
from gen.ops import Ops  # noqa: E402
from gen.pipeline import Pipeline  # noqa: E402

DATA = ROOT / "data"
EVAL = ROOT / "eval"


def alarm_master_rows():
    rows, seen = [], set()
    for a in C.ALARMS:
        m = a["master"]
        if a["code"] in seen or m is None or m == "SAME":
            continue
        seen.add(a["code"])
        rows.append((a["code"], m["name"], m["level"] or a["level"], a["module"], a["type"], m["desc"], m["cause"], m["action"],
                     m["owner"] or {"COL": "시스템운영팀", "PRS": "시스템운영팀", "SND": "시스템운영팀", "PRC": "시스템운영팀",
                                    "MON": "인프라팀", "UI": "시스템운영팀", "COM": "시스템운영팀"}[a["module"]],
                     m["notify"], m["use"], m["reg"], m["upd"]))
    for code, level, module, typ, m in C.DEAD_ALARMS:
        rows.append((code, m["name"], level, module, typ, m["desc"], m["cause"], m["action"], "시스템운영팀", m["notify"], m["use"],
                     m["reg"], m["upd"]))
    return sorted(rows)


def write_db(path: Path, tables: dict[str, list[tuple]]):
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(schema.sqlite_ddl())
    for t, rows in tables.items():
        if not rows:
            continue
        n = len(schema.TABLES[t][1])
        con.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * n)})", rows)
    for t, (desc, cols) in schema.TABLES.items():
        con.execute("INSERT INTO TB_META_TABLE VALUES (?,?)", (t, desc))
        for i, c in enumerate(cols, 1):
            sens = c[3] if len(c) > 3 else "N"
            con.execute("INSERT INTO TB_META_COLUMN VALUES (?,?,?,?,?,?,?,?)",
                        (t, i, c[0], c[1], schema.sqlite_type(c[1]), c[2], sens, schema.MASK_RULE if sens == "Y" else None))
    con.commit()
    con.execute("VACUUM")
    con.close()


def main():
    t_start = time.time()
    rng = Rng(SEED)
    ci = CodeIndex(ROOT)
    out = Out(ci)
    w = world.build_world(rng)
    world.background_changes(w, rng)
    scenarios.apply_master_changes(w)
    hooks = scenarios.Hooks(w)
    out.db_down = hooks.db_down_windows()

    print("pipeline ...", flush=True)
    p = Pipeline(w, hooks, out, rng)
    p.run()
    print("ops (resource/process/db/ui) ...", flush=True)
    Ops(p, out, rng).run()
    out.finalize_alarms()
    detail_alarm_ids = {a.alarm_id for a in out.alarms}

    print("history / actions ...", flush=True)
    history.background(out, rng)
    actions = history.past_cases(out, rng)
    # 상세 기간 노이즈 종결 이력 — 정답셋 입력으로 쓰일 수 있는 시나리오 알람 구간은 제외
    cases, missing = evalset.build(out, Rng(SEED + 1))
    eval_ids = {json.loads(c["input"])["alarm_id"] if c["input_format"] == "json" else None for c in cases}
    scen_windows = []
    for s in evalset.SCENARIOS:
        for (code, a, b, server, n) in s["inputs"]:
            scen_windows.append((code, a, b))
    excl = set()
    for al in out.alarms:
        for code, a, b in scen_windows:
            if al.code == code and a <= al.occur.strftime("%Y-%m-%d %H:%M") < b:
                excl.add(al.alarm_id)
    actions += history.routine_actions(out, rng, excl | eval_ids)

    # ---------------------------------------------------------------- 테이블 조립
    tables = defaultdict(list)
    for k, v in world.master_rows(w).items():
        tables[k] = v
    tables["TB_ALARM_MASTER"] = alarm_master_rows()
    action_by_alarm = {a[0] for a in actions}
    for a in sorted(out.alarms, key=lambda a: a.occur):
        if not a.saved_to_db:
            continue
        status = "CLOSED" if a.alarm_id in action_by_alarm else ("NEW" if a.occur > DETAIL_END - timedelta(days=1) else "ACK")
        tables["TB_ALARM_HIST"].append((a.alarm_id, a.code, ts(a.occur), a.server, a.proc, a.lot or None, a.eqp or None,
                                        a.txid or None, a.message[:400], status))
    per_day = Counter()
    for (alarm_id, cause, cat, act, adt, oper) in sorted(actions, key=lambda x: x[4]):
        d = adt.strftime("%Y-%m%d")
        per_day[d] += 1
        tables["TB_ACTION_HIST"].append((f"ACT-{d}-{per_day[d]:02d}", alarm_id, cause, cat, act, ts(adt), oper))
    for k, v in out.rows.items():
        tables[k] = v

    # ---------------------------------------------------------------- 쓰기
    db_path = DATA / "db" / "photo_ops.sqlite"
    print("write sqlite ...", flush=True)
    write_db(db_path, tables)
    (DATA / "ddl").mkdir(parents=True, exist_ok=True)
    (DATA / "ddl" / "sqlite_ddl.sql").write_text(schema.sqlite_ddl(), encoding="utf8")
    (DATA / "ddl" / "oracle_mapping.md").write_text(schema.oracle_mapping_md(), encoding="utf8")
    with open(DATA / "alarm_master.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f)
        wr.writerow([c[0] for c in schema.TABLES["TB_ALARM_MASTER"][1]])
        wr.writerows(tables["TB_ALARM_MASTER"])

    print("write splunk ...", flush=True)
    sp = DATA / "splunk"
    sp.mkdir(parents=True, exist_ok=True)
    for old in sp.glob("pht_app_*.jsonl"):
        old.unlink()
    by_day = defaultdict(list)
    for (t, st, host, src, raw) in out.logs:
        if DETAIL_START <= t < DETAIL_END:
            by_day[t.date()].append((t, st, host, src, raw))
    n_logs = 0
    for d, items in sorted(by_day.items()):
        items.sort(key=lambda x: x[0])
        with open(sp / f"pht_app_{d.isoformat()}.jsonl", "w", encoding="utf8") as f:
            for (t, st, host, src, raw) in items:
                f.write(json.dumps({"_time": t.isoformat(timespec="milliseconds") + "+09:00", "index": "pht_app",
                                    "host": host, "source": src, "sourcetype": st, "_raw": raw}, ensure_ascii=False) + "\n")
                n_logs += 1

    print("write eval ...", flush=True)
    EVAL.mkdir(exist_ok=True)
    (EVAL / "README.md").write_text(
        "# 정답셋 (Agent 접근 금지)\n\n이 폴더는 평가 전용이다. Agent 의 파일 Tool 허용 경로에 넣지 않는다.\n\n"
        "- scenarios.json: 시나리오별 정답 (근본 원인, 카테고리, 판정, 코드 위치, 필수 근거, 기대 조치)\n"
        "- eval_set.jsonl: 평가 케이스 (입력 알람 = 실제 생성된 알람의 로그 라인 또는 이벤트 JSON)\n"
        "- eval_extra.jsonl: 추가 케이스 — 지저분한 입력(X), 단서 없는 입력(Y), 답이 없는 문항(U) (extra_cases.py)\n"
        "- split.json: 평가셋/테스트셋 분할 (agent/bench/split.py 가 만듦, 이 스크립트는 건드리지 않음)\n"
        "- alarm_in_code_truth.csv: 코드 내 알람 정답본 (정적 추출 평가용)\n"
        "- generation_report.json: 생성 통계, 경고\n", encoding="utf8")
    (EVAL / "scenarios.json").write_text(json.dumps(
        [{k: v for k, v in s.items() if k != "inputs"} for s in evalset.SCENARIOS], ensure_ascii=False, indent=2), encoding="utf8")
    with open(EVAL / "eval_set.jsonl", "w", encoding="utf8") as f:
        for c in cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(EVAL / "alarm_in_code_truth.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f)
        wr.writerow(["alarm_code", "level", "module", "alarm_type", "message_template", "file_path", "line_no", "class", "method",
                     "trigger_condition", "registered_in_master", "mismatch_tags"])
        for code, sites in ci.sites.items():
            for s in sites:
                wr.writerow([code, s["level"], s["module"], s["type"], s["template"], s["file"], s["line"], s["cls"], s["method"],
                             s["trigger"], "N" if s["master"] is None else "Y", ";".join(s["tags"])])
        for code, level, module, typ, m in C.DEAD_ALARMS:
            wr.writerow([code, level, module, typ, "", "", "", "", "", "(코드에서 삭제됨)", "Y", "dead"])

    extra = extra_cases.build(EVAL)
    traps = extra_traps.apply(DATA)  # 오도하는 과거 사례·경쟁 원인 로그·읽히는 지시문 (정답은 그대로)
    print("extra traps:", traps, flush=True)

    report = dict(
        seconds=round(time.time() - t_start, 1),
        lots=len(p.lots), files=len(p.files), rv_messages=len(p.msgs),
        rv_dropped=len(p.bus_result.dropped), rv_advisories=len(p.bus_result.advisories),
        splunk_events=n_logs, splunk_days=len(by_day),
        alarms_total=len(out.alarms), alarms_detail=len(detail_alarm_ids),
        alarms_not_saved=sum(1 for a in out.alarms if not a.saved_to_db),
        alarm_by_code=dict(Counter(a.code for a in out.alarms if a.alarm_id in detail_alarm_ids).most_common()),
        actions=len(tables["TB_ACTION_HIST"]),
        table_rows={k: len(v) for k, v in tables.items()},
        eval_cases=len(cases), eval_extra_cases=len(extra), eval_missing=missing,
        code_index_warnings=ci.warnings,
    )
    (EVAL / "generation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("alarm_by_code", "table_rows")}, ensure_ascii=False, indent=1))
    print("table rows:", report["table_rows"])


if __name__ == "__main__":
    main()
