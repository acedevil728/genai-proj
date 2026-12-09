"""인과 검증: 시나리오별 근거가 DB·Splunk·코드에 실제로 남아 있는지 확인한다 (§11 3단계 완료 기준).

    python generator/verify.py
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "db" / "photo_ops.sqlite"
SPLUNK = ROOT / "data" / "splunk"

con = sqlite3.connect(DB)


def q1(sql, *a):
    return con.execute(sql, a).fetchone()[0]


def splunk_grep(day: str, pattern: str, sourcetype: str | None = None, host: str | None = None) -> list[dict]:
    rx = re.compile(pattern)
    out = []
    with open(SPLUNK / f"pht_app_{day}.jsonl", encoding="utf8") as f:
        for line in f:
            e = json.loads(line)
            if sourcetype and e["sourcetype"] != sourcetype:
                continue
            if host and e["host"] != host:
                continue
            if rx.search(e["_raw"]):
                out.append(e)
    return out


CHECKS = []


def check(sid, desc):
    def deco(fn):
        CHECKS.append((sid, desc, fn))
        return fn
    return deco


@check("S1", "TRK_SUM FTP 실패(530) 03:00~07:40, Scanner 수집은 정상")
def _():
    trk = q1("select count(*) from TB_FILE_COLLECT_HIST where IF_ID like 'TRK%_SUM' and RESULT='FAIL' and ATTEMPT_CNT=3 "
             "and ERR_MSG like '530%' and COLLECT_DT between '2026-11-10 03:00' and '2026-11-10 07:41'")
    scn = q1("select count(*) from TB_FILE_COLLECT_HIST where IF_ID like 'SCN%' and RESULT='FAIL' and COLLECT_DT between '2026-11-10 03:00' and '2026-11-10 07:41'")
    return trk >= 20 and scn == 0, f"TRK FAIL {trk}, SCN FAIL {scn}"


@check("S2", "TRK03_SUM 파싱 실패가 SW 변경 후 시작, 스펙 갱신 후 종료")
def _():
    before = q1("select count(*) from TB_PARSE_HIST where IF_ID='TRK03_SUM' and RESULT='FAIL' and PARSE_DT < '2026-11-12 13:30'")
    during = q1("select count(*) from TB_PARSE_HIST where IF_ID='TRK03_SUM' and RESULT='FAIL' and PARSE_DT between '2026-11-12 13:30' and '2026-11-13 10:00'")
    after = q1("select count(*) from TB_PARSE_HIST where IF_ID='TRK03_SUM' and RESULT='FAIL' and ERR_MSG like 'Field count%' and PARSE_DT > '2026-11-13 10:01'")
    chg = q1("select count(*) from TB_MASTER_CHANGE_HIST where KEY_VAL='PHT-TRK-03.SW_VERSION'")
    return before == 0 and during >= 10 and after == 0 and chg == 1, f"before {before} during {during} after {after}"


@check("S3", "PRC-01 만 수신 누락 (SND 송신 OK, PRC-02 수신), 배치 PRC-01 실행, DATALOSS advisory")
def _():
    gaps = con.execute("select RECV_DT, SUBJECT, SEQ_NO from TB_RV_RECV_HIST where RECV_SERVER='PHT-PRC-01' and GAP_YN='Y' "
                       "and RECV_DT between '2026-11-30 17:20' and '2026-12-02 11:00'").fetchall()
    missing = q1("""select count(*) from TB_RV_SEND_HIST s where s.SEND_DT between '2026-11-30 17:20' and '2026-12-02 11:00'
        and not exists (select 1 from TB_RV_RECV_HIST r where r.SUBJECT=s.SUBJECT and r.SEQ_NO=s.SEQ_NO and r.RECV_SERVER='PHT-PRC-01')
        and exists (select 1 from TB_RV_RECV_HIST r where r.SUBJECT=s.SUBJECT and r.SEQ_NO=s.SEQ_NO and r.RECV_SERVER='PHT-PRC-02')""")
    batch = q1("select count(*) from TB_BATCH_JOB_HIST where JOB_NAME='AGG_HOURLY' and SERVER_ID='PHT-PRC-01'")
    loss = sum(len(splunk_grep(d, "DATALOSS", "pht:rv", "PHT-PRC-01")) for d in ("2026-11-30", "2026-12-01", "2026-12-02"))
    return len(gaps) > 0 and missing > 0 and batch > 0 and loss > 0, f"gap {len(gaps)}, PRC-01 only missing {missing}, batch@PRC-01 {batch}, DATALOSS {loss}"


@check("S4", "PRC-02 수신 0 (13:40~17:10), PRC-01 정상")
def _():
    p2 = q1("select count(*) from TB_RV_RECV_HIST where RECV_SERVER='PHT-PRC-02' and RECV_DT between '2026-11-15 13:41' and '2026-11-15 17:09'")
    p1 = q1("select count(*) from TB_RV_RECV_HIST where RECV_SERVER='PHT-PRC-01' and RECV_DT between '2026-11-15 13:41' and '2026-11-15 17:09'")
    return p2 == 0 and p1 > 100, f"PRC-02 {p2}, PRC-01 {p1}"


@check("S5", "Reticle 미등록 구간 PRC-E-4012, 등록 이후 없음")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-E-4012' and OCCUR_DT between '2026-11-18 08:00' and '2026-11-18 11:30'")
    b = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-E-4012' and OCCUR_DT > '2026-11-18 11:31'")
    lots = q1("select count(*) from TB_LOT_HIST where RETICLE_ID='RT-P0522-V1-B1' and TRACK_IN_DT < '2026-11-18 11:30'")
    return a >= 1 and b == 0 and lots >= 1, f"4012 {a}, after {b}, lots {lots}"


@check("S6", "N3A Lot PRC-E-4010, Recipe 등록 11:00")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-E-4010' and OCCUR_DT between '2026-12-06 07:40' and '2026-12-06 11:00'")
    reg = q1("select REG_DT from TB_RECIPE where PRODUCT='N3A'")
    return a >= 1 and reg == "2026-12-06 11:00:00", f"4010 {a}, reg {reg}"


@check("S7", "wafer reject 로그 + PRC-W-4040")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-W-4040' and OCCUR_DT >= '2026-11-08'")
    r = len(splunk_grep("2026-11-20", "Wafer rejected by scanner")) + len(splunk_grep("2026-12-03", "Wafer rejected by scanner"))
    return a >= 2 and r >= 2, f"4040 {a}, reject log {r}"


@check("S8", "Spec 변경 구간 OOS 급증, 값 분포는 동일")
def _():
    oos = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-W-4201' and OCCUR_DT between '2026-11-22 08:00' and '2026-11-23 09:10'")
    base = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-W-4201' and OCCUR_DT between '2026-11-20 08:00' and '2026-11-21 09:10'")
    return oos > base * 3 and oos >= 5, f"OOS during {oos}, same span 2 days before {base}"


@check("S9", "안정화 대기 0 → COL-W-1021 + PRS-E-2010 (SCN02_RES)")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='COL-W-1021' and OCCUR_DT between '2026-11-24 09:00' and '2026-11-24 16:31'")
    b = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRS-E-2010' and OCCUR_DT between '2026-11-24 09:00' and '2026-11-24 17:00'")
    return a >= 3 and b >= 2, f"1021 {a}, 2010 {b}"


@check("S10", "COL-02 디스크 Full → COL-E-1010 (Scanner 만)")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='COL-E-1010' and SERVER_ID='PHT-COL-02' and OCCUR_DT between '2026-11-26 14:20' and '2026-11-26 16:06'")
    other = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='COL-E-1010' and SERVER_ID='PHT-COL-01' and OCCUR_DT >= '2026-11-08'")
    return a >= 5 and other == 0, f"COL-02 {a}, COL-01 {other}"


@check("S11", "같은 시각 AGG_HOURLY 2건 + PRC-E-4021")
def _():
    dup = q1("select count(*) from (select substr(START_DT,1,16) m, count(*) c from TB_BATCH_JOB_HIST where JOB_NAME='AGG_HOURLY' "
             "and START_DT between '2026-11-28 10:40' and '2026-11-28 15:10' group by m having c >= 2)")
    lk = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-E-4021' and OCCUR_DT between '2026-11-28 10:40' and '2026-11-28 15:30'")
    return dup >= 3 and lk >= 2, f"dup hours {dup}, 4021 {lk}"


@check("S12", "UI-E-5001 단발 + PRC-W-4301 직전")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='UI-E-5001' and OCCUR_DT >= '2026-11-08'")
    b = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-W-4301' and OCCUR_DT between '2026-11-29 14:00' and '2026-11-29 14:03'")
    return a == 1 and b == 1, f"5001 {a}, 4301 {b}"


@check("S13", "PRS-E-2015 미등록 + SCN-02 SW 변경")
def _():
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRS-E-2015'")
    m = q1("select count(*) from TB_ALARM_MASTER where ALARM_CODE='PRS-E-2015'")
    after = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRS-E-2015' and OCCUR_DT > '2026-12-03 15:01'")
    return a >= 10 and m == 0 and after == 0, f"2015 {a}, master {m}, after fix {after}"


@check("S14", "재전송(RESEND_YN=Y) 대량 + SND-W-3105")
def _():
    r = q1("select count(*) from TB_RV_SEND_HIST where RESEND_YN='Y' and SEND_DT between '2026-11-28 20:30' and '2026-11-29 00:00'")
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='SND-W-3105'")
    return r >= 500 and a >= 1, f"resend {r}, 3105 {a}"


@check("S15", "PRS-02 대용량 3건 동시 + swap 임계 초과")
def _():
    big = q1("select count(*) from TB_PARSE_HIST where SERVER_ID='PHT-PRS-02' and FILE_SIZE > 4e9 and PARSE_DT between '2026-12-03 14:00' and '2026-12-03 15:00'")
    swap = q1("select max(SWAP_USED_MB) from TB_SERVER_RESOURCE_HIST where SERVER_ID='PHT-PRS-02' and SAMPLE_DT between '2026-12-03 14:00' and '2026-12-03 16:00'")
    return big == 3 and swap > 128 * 1024 * 0.1, f"big files {big}, max swap {swap}MB"


@check("S16", "OOM + CUR_LOT_ID Lot 의 SCN.RESULT 미처리")
def _():
    row = con.execute("select CUR_LOT_ID from TB_PROC_STATUS_HIST where EVENT='OOM'").fetchone()
    lot = row[0] if row else None
    parsed = q1("select count(*) from TB_PARSE_HIST where LOT_ID=? and IF_ID like 'SCN%_RES'", lot)
    a4105 = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-W-4105' and LOT_ID=?", lot)
    return lot is not None and parsed == 0 and a4105 == 1, f"lot {lot}, SCN_RES parsed {parsed}, 4105 {a4105}"


@check("S17", "COL-01 CPU 단발 초과 후 회복")
def _():
    rows = con.execute("select CPU_PCT from TB_SERVER_RESOURCE_HIST where SERVER_ID='PHT-COL-01' and SAMPLE_DT between '2026-12-02 08:00' and '2026-12-02 08:05' order by SAMPLE_DT").fetchall()
    over = sum(1 for (c,) in rows if c > 80)
    a = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='MON-W-6001' and SERVER_ID='PHT-COL-01' and OCCUR_DT between '2026-12-02 08:00' and '2026-12-02 08:05'")
    return 2 <= over <= 3 and a == 1, f"over80 {over} min, alarm {a}"


@check("S18", "EDI 재시도 후 성공이 대부분")
def _():
    ok = q1("select count(*) from TB_FILE_COLLECT_HIST where COLLECT_METHOD='HTTP' and ATTEMPT_CNT > 1 and RESULT='OK'")
    fail = q1("select count(*) from TB_FILE_COLLECT_HIST where COLLECT_METHOD='HTTP' and RESULT='FAIL'")
    return ok > fail * 5, f"retry-OK {ok}, FAIL {fail}"


@check("S19", "TRK-04 EDI Connection refused 연속, 다른 설비 정상")
def _():
    a = q1("select count(*) from TB_FILE_COLLECT_HIST where IF_ID='TRK04_EDI' and RESULT='FAIL' and COLLECT_DT between '2026-11-21 10:00' and '2026-11-21 13:30'")
    o = q1("select count(*) from TB_FILE_COLLECT_HIST where IF_ID<>'TRK04_EDI' and COLLECT_METHOD='HTTP' and RESULT='FAIL' and COLLECT_DT between '2026-11-21 10:00' and '2026-11-21 13:30'")
    return a >= 3 and o <= 1, f"TRK04 FAIL {a}, others {o}"


@check("S20", "TRK01_EVT SSH host key 실패")
def _():
    a = q1("select count(*) from TB_FILE_COLLECT_HIST where IF_ID='TRK01_EVT' and RESULT='FAIL' and ERR_MSG like 'HostKey%'")
    return a >= 3, f"FAIL {a}"


@check("S21", "SCN01_EVT 대용량 타임아웃 (ELAPSED=TIMEOUT)")
def _():
    a = q1("select count(*) from TB_FILE_COLLECT_HIST where IF_ID='SCN01_EVT' and RESULT='FAIL' and ELAPSED_MS=1800000 and FILE_SIZE > 4e9")
    return a >= 2, f"timeout FAIL {a}"


@check("S22", "전 서버 COM-F-9002 (Splunk), 알람 이력 저장 공백")
def _():
    ev = splunk_grep("2026-11-25", r"code=COM-F-9002")
    hosts = {e["host"] for e in ev}
    saved = q1("select count(*) from TB_ALARM_HIST where OCCUR_DT between '2026-11-25 08:21' and '2026-11-25 10:04'")
    codes = {re.search(r"code=(\d+)", e["_raw"]).group(1) for e in ev if re.search(r"code=(\d+)", e["_raw"])}
    return len(hosts) == 7 and saved == 0 and {"28001", "28000"} <= codes, f"hosts {len(hosts)}, saved {saved}, ora {sorted(codes)}"


@check("S23", "세션 합계 85% 초과 + ORA-00018 + 풀 MAX=8")
def _():
    mx = q1("select max(t) from (select SNAP_DT, sum(SESSION_CNT) t from TB_DB_SESSION_STAT where SNAP_DT between '2026-11-30 06:00' and '2026-11-30 11:30' group by SNAP_DT)")
    p8 = q1("select count(*) from TB_DB_POOL_HIST where MAX_SIZE=8")
    e = len(splunk_grep("2026-11-30", "ORA-00018"))
    return mx > 510 and p8 > 0 and e > 0, f"max sessions {mx}, pool max=8 rows {p8}, ORA-00018 {e}"


@check("S24", "prs-p09 풀 ACTIVE 4 + 누수 세션 + COM-E-9003")
def _():
    a = q1("select max(ACTIVE_CNT) from TB_DB_POOL_HIST where SERVER_ID='PHT-PRS-01' and PROC_ID='prs-p09' and SAMPLE_DT between '2026-12-05 15:00' and '2026-12-05 16:20'")
    s = q1("select count(distinct SID) from TB_DB_SESSION_HIST where CLIENT_PROC_ID='prs-p09' and STATUS='INACTIVE' and TX_START_DT is not null")
    e = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='COM-E-9003' and PROC_ID='prs-p09'")
    o = len(splunk_grep("2026-12-05", "ORA-01722"))
    return a == 4 and s == 4 and e >= 1 and o >= 4, f"active {a}, leaked sessions {s}, 9003 {e}, ORA-01722 {o}"


@check("S25", "blocking 세션(TX_START 22:00) + MON-E-6021 + PRC-E-4021")
def _():
    b = q1("select count(*) from TB_DB_SESSION_HIST where BLOCKING_SID=9001")
    m = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='MON-E-6021' and OCCUR_DT between '2026-12-02 22:00' and '2026-12-03 00:40'")
    l = q1("select count(*) from TB_ALARM_HIST where ALARM_CODE='PRC-E-4021' and OCCUR_DT between '2026-12-02 22:00' and '2026-12-03 00:40'")
    return b > 5 and m >= 1 and l >= 2, f"blocked snaps {b}, 6021 {m}, 4021 {l}"


@check("S26", "전 서버 ORA-12541 02:00~02:07 후 재접속")
def _():
    ev = splunk_grep("2026-12-06", r"code=COM-F-9001")
    hosts = {e["host"] for e in ev}
    rec = len(splunk_grep("2026-12-06", "DB reconnected"))
    late = [e for e in ev if e["_time"][11:16] > "02:07"]
    return len(hosts) == 7 and rec >= 100 and not late, f"hosts {len(hosts)}, reconnected {rec}, late {len(late)}"


@check("ALL", "정답셋 입력 알람이 Splunk 에 실재하고 코드 라인이 맞음")
def _():
    truth = {}
    with open(ROOT / "eval" / "alarm_in_code_truth.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["line_no"]:
                truth.setdefault(r["alarm_code"], set()).add((r["class"], r["line_no"]))
    bad, n = [], 0
    for line in open(ROOT / "eval" / "eval_set.jsonl", encoding="utf8"):
        c = json.loads(line)
        n += 1
        if c["input_format"] == "log":
            m = re.search(r"\[(\w+)(?:\.\w+)?:(\d+)\] ALARM code=(\S+)", c["input"])
            if not m or (m.group(1), m.group(2)) not in truth.get(m.group(3), set()):
                bad.append(c["case_id"])
    return not bad and n >= 50, f"cases {n}, bad {bad}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fails = 0
    for sid, desc, fn in CHECKS:
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"error: {e}"
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {sid:<4} {desc}  —  {detail}")
    print(f"\n{len(CHECKS) - fails}/{len(CHECKS)} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
