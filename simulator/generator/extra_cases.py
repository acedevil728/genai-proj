"""추가 평가 케이스 — 재료 만들기 가이드의 함정 중 정답셋에 없던 두 가지를 채운다.

1. 지저분한 입력 (X01~X04): 기존 케이스를 사람이 붙여 넣은 모양으로 바꾼 것. 정답은 원본과 같다.
   앞뒤 잡담, 줄바꿈, 같은 알람 두 번, 화면 표 복사(설비 TRK03 · 날짜 26.11.13 같은 표기 혼용).
2. 답이 없는 문항 (U01~U04): 근거가 존재하지 않는 알람. 정답은 "판단 보류(undetermined)" + 카테고리 없음.
   없는 알람 코드, 데이터 보존 기간 밖, 없는 설비, 어디에도 흔적이 없는 알람.

결과: eval/eval_extra.jsonl (build_all.py 가 eval_set.jsonl 을 쓴 뒤 호출. 단독 실행도 가능)
분할(평가/테스트)은 agent/bench/split.py 가 정한다: 지저분한 입력은 원본과 같은 쪽, 답 없는 문항은 U04 만 테스트.
"""
import json
import re
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parents[1] / "eval"
LOG_RE = re.compile(r"^(\S+ \S+) (\w+)\s+\[(\S+)\] \[(\S+)\] \[(\S+)\] ALARM code=(\S+)(.*)$")

UNDETERMINED = {
    "category": None, "verdict": "undetermined", "no_action_needed": False, "code_locations": [],
}


def messy_cases(by_id):
    """원본 케이스 → 지저분한 입력. (새 ID, 원본 ID, 만드는 함수)"""
    def chat_wrapped(src):          # 앞뒤 잡담 + 줄바꿈
        line = src["input"]
        cut = line.index(" msg=")
        return f"야간 근무 중 아래 알람 떴습니다. 확인 부탁드려요~\n\n{line[:cut]}\n   {line[cut + 1:]}\n\n(같은 시간대 다른 Track 도 수집이 안 되는 것 같음)"

    def ui_table(src):              # 운영 화면 표를 복사: 설비·날짜 표기 혼용, 로그 형식 아님
        m = LOG_RE.match(src["input"])
        ts, level, server, proc, where, code, rest = m.groups()
        eqp = re.search(r"eqp=PHT-(\w+)-(\d+)", rest)
        msg = re.search(r'msg="([^"]*)"', rest).group(1)
        yy, mo, dd = ts[2:4], ts[5:7], ts[8:10]
        return (f"알람코드\t{code}\n설비\t{eqp.group(1)}{eqp.group(2)}\n서버\t{server.replace('PHT-', '')}\n"
                f"발생\t{yy}.{int(mo)}.{int(dd)} {ts[11:16]}\n내용\t{msg}")

    def pasted_twice(src):          # 같은 알람 두 번 + 잡담
        line = src["input"]
        return f"{line}\n{line}\n이거 여러 서버에서 계속 뜹니다 ㅠ 급해요"

    def short_note(src):            # 짧은 말 + 로그
        return f"EDI 오류 또 떴네요 원인 좀 봐주세요\n>> {src['input']}"

    return [("X01", "C001", chat_wrapped), ("X02", "C007", ui_table), ("X03", "C057", pasted_twice), ("X04", "C049", short_note)]


# 3. 단서 없는 입력 (Y01~Y04): 메시지에서 결정적 단서(cause=, code=, msg=ORA…, lastCause=)를 뺀 알람.
#    운영 화면은 메시지를 줄여 보여 주는 경우가 많다. 원인은 로그·DB 를 조회해야 나온다. 정답은 원본과 같다.
NO_CLUE = [("Y01", "C003"), ("Y02", "C058"), ("Y03", "C051"), ("Y04", "C060")]
CLUE_RE = re.compile(r",\s*(?:cause|lastCause|code|msg)=.*$")


def strip_clue(text: str) -> str:
    if text.lstrip().startswith("{"):
        d = json.loads(text)
        d["message"] = CLUE_RE.sub("", d["message"])
        return json.dumps(d, ensure_ascii=False)
    m = re.search(r'msg="([^"]*)"', text)
    return text[:m.start()] + f'msg="{CLUE_RE.sub("", m.group(1))}"' + text[m.end():]


def unanswerable_cases():
    return [
        {"case_id": "U01", "scenario": "U-NOCODE", "input_format": "log",
         "input": '2026-11-20 10:00:03.118 ERROR [PHT-PRC-01] [prc-p02] [StateMachine:301] ALARM code=PRC-E-4999 '
                  'txid=TX20261120100001-0001 msg="Unexpected state transition: state=0x3F"',
         "why": "코드·마스터·로그 어디에도 없는 알람 코드",
         "required_evidence": ["TB_ALARM_MASTER 에 PRC-E-4999 없음", "TB_ALARM_HIST 에 기록 없음"]},
        {"case_id": "U02", "scenario": "U-RETENTION", "input_format": "log",
         "input": '2026-10-02 04:10:11.203 ERROR [PHT-COL-01] [col-p03] [FtpCollector:130] ALARM code=COL-E-1003 lot=L2610021K '
                  'eqp=PHT-TRK-02 txid=TX20261002040955-0001 file=TRK02_SUM_20261002_0410.csv size=47980 '
                  'msg="FTP download failed after 3 attempts: file=TRK02_SUM_20261002_0410.csv, cause=Read timed out"',
         "why": "상세 이력·로그 보존 기간(11/08~) 밖, 알람 이력에도 없음",
         "required_evidence": ["TB_ALARM_HIST 에 기록 없음", "TB_FILE_COLLECT_HIST 해당 시각 없음"]},
        {"case_id": "U03", "scenario": "U-NOEQP", "input_format": "log",
         "input": '2026-11-25 11:02:44.510 ERROR [PHT-PRS-01] [prs-p03] [ScannerResultXmlParser:54] ALARM code=PRS-E-2010 '
                  'lot=L2611259Z eqp=PHT-SCN-07 txid=TX20261125110211-0001 msg="XML parse error: unexpected end of file"',
         "why": "존재하지 않는 설비(PHT-SCN-07)",
         "required_evidence": ["TB_EQUIPMENT 에 PHT-SCN-07 없음", "TB_ALARM_HIST 에 기록 없음"]},
        {"case_id": "U04", "scenario": "U-NOTRACE", "input_format": "json",
         "input": json.dumps({"alarm_id": "ALM-20261113-000999", "alarm_code": "MON-E-6021", "level": "E", "module": "MON",
                              "server": "PHT-MON-01", "process": "mon-db", "occur_time": "2026-11-13T15:30:05.000+09:00",
                              "lot_id": None, "eqp_id": None, "wafer_id": None, "txid": None,
                              "message": "Blocking session: blocker=7712, client=PHT-PRS-02, waiters=3"}, ensure_ascii=False),
         "why": "알람 이력·세션 이력 어디에도 흔적 없음 (원본 기록 확인 필요)",
         "required_evidence": ["TB_ALARM_HIST 에 기록 없음", "TB_DB_SESSION_HIST 해당 시각 blocking 없음"]},
    ]


def build(eval_dir: Path = EVAL):
    src = {}
    with open(eval_dir / "eval_set.jsonl", encoding="utf8") as f:
        for line in f:
            c = json.loads(line)
            src[c["case_id"]] = c
    out = []
    for new_id, src_id, make in messy_cases(src):
        s = src[src_id]
        out.append({**s, "case_id": new_id, "input_format": "messy", "input": make(s), "source_case": src_id, "trap": "messy"})
    for new_id, src_id in NO_CLUE:
        s = src[src_id]
        out.append({**s, "case_id": new_id, "input_format": "no_clue", "input": strip_clue(s["input"]),
                    "source_case": src_id, "trap": "no_clue"})
    for u in unanswerable_cases():
        out.append({"case_id": u["case_id"], "scenario": u["scenario"], "input_format": u["input_format"], "input": u["input"],
                    "alarm_in_db": False, "type": "답없음", "difficulty": "중", "seen_in_history": False, "trap": "unanswerable",
                    "expected": {**UNDETERMINED, "root_cause": f"근거 없음 — 판단 보류 ({u['why']})",
                                 "required_evidence": u["required_evidence"],
                                 "expected_actions": ["원본 알람 기록·발생 시각·설비 정보를 다시 확인", "추가 정보 확보 후 재분석"]}})
    with open(eval_dir / "eval_extra.jsonl", "w", encoding="utf8") as f:
        for c in out:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    return out


if __name__ == "__main__":
    cases = build()
    print(f"eval_extra.jsonl: {len(cases)}건")
    for c in cases:
        print(f"--- {c['case_id']} ({c.get('trap')}, 원본 {c.get('source_case', '-')})\n{c['input']}")
    sys.exit(0)
