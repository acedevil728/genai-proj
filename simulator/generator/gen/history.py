"""과거 알람·조치 이력 (상세 로그 보존 기간 이전, 2026-05-01 ~ 11-07).

- 배경 알람: 상세 기간의 코드별 일 평균(중앙값)을 그대로 이어서 생성
- 과거 사례: 시나리오와 같은 유형(학습된 사례)과 헷갈리게 하는 유사 사례를 TB_ACTION_HIST 로 남긴다 (RAG 대상)
- 상세 기간의 노이즈 알람 일부에도 '조치 불필요' 종결 이력을 남긴다 (시나리오 알람에는 남기지 않음)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta

import contract as C

from .common import AlarmRec, DETAIL_START, Out, Rng, dt, fmt_slf4j

PAST_START = dt(C.ALARM_HIST_START)

# (시각, 대표 알람 코드, 서버, 프로세스, 설비, 연쇄 알람 [(code, n)], 원인, 카테고리, 조치, 담당)
PAST_CASES = [
    ("2026-05-12 03:05:00", "COL-E-1003", "PHT-COL-02", "col-p07", "PHT-SCN-01", [("COL-W-1002", 24), ("COL-E-1003", 12)],
     "원천 FTP 계정(scnftp) 비밀번호 정기 변경(180일) 후 COL 설정 미반영 → 530 Login incorrect", "FTP_ACCOUNT",
     "원천 시스템 담당에게 변경 비밀번호 확인, COL 설정(암호화) 갱신 후 실패 파일 수동 재수집. 변경 공지 수신 절차 보완", "OP-011"),
    ("2026-05-29 08:12:00", "COM-F-9002", "PHT-PRS-01", "prs-p03", "", [("COM-F-9002", 180), ("COL-E-1401", 20), ("PRS-E-2050", 24)],
     "PHT_APP 비밀번호 만료(90일 주기) → 재접속 반복 실패로 계정 잠김(ORA-28000)", "DB_ACCOUNT_EXPIRED",
     "DBA 계정 잠금 해제·비밀번호 변경, 전 서버 설정 갱신 후 재기동. 저장 실패 이력 재처리", "OP-041"),
    ("2026-06-07 02:00:40", "COM-F-9001", "PHT-COL-01", "col-p02", "", [("COM-F-9001", 112)],
     "DB 정기 점검(첫째 일요일 02:00~02:10) 중 리스너 재기동", "DB_PLANNED_MAINTENANCE", "점검 종료 후 재접속 확인, 실패 파일 2건 재처리", "OP-012"),
    ("2026-07-05 02:00:30", "COM-F-9001", "PHT-PRC-01", "prc-p01", "", [("COM-F-9001", 110)],
     "DB 정기 점검 시간대 일시 단절", "DB_PLANNED_MAINTENANCE", "조치 불필요 (실패 건 없음)", "OP-012"),
    ("2026-08-02 02:00:50", "COM-F-9001", "PHT-PRS-02", "prs-p11", "", [("COM-F-9001", 112)],
     "DB 정기 점검 시간대 일시 단절", "DB_PLANNED_MAINTENANCE", "점검 후 실패 파일 4건 재처리", "OP-011"),
    ("2026-09-06 02:00:35", "COM-F-9001", "PHT-SND-01", "snd-p02", "", [("COM-F-9001", 112)],
     "DB 정기 점검 시간대 일시 단절", "DB_PLANNED_MAINTENANCE", "조치 불필요", "OP-012"),
    ("2026-10-04 02:00:45", "COM-F-9001", "PHT-COL-02", "col-p05", "", [("COM-F-9001", 112)],
     "DB 정기 점검 시간대 일시 단절", "DB_PLANNED_MAINTENANCE", "점검 후 실패 파일 1건 재처리", "OP-013"),
    ("2026-11-01 02:00:38", "COM-F-9001", "PHT-PRC-02", "prc-p01", "", [("COM-F-9001", 112)],
     "DB 정기 점검 시간대 일시 단절", "DB_PLANNED_MAINTENANCE", "조치 불필요", "OP-012"),
    ("2026-06-11 15:22:00", "PRC-W-4040", "PHT-PRC-01", "prc-p01", "PHT-SCN-03", [],
     "Scanner Alignment 실패로 wafer 1장 reject (SCN_RES Status=REJECTED, SCN_EVT WAFER_REJECT)", "SCANNER_WAFER_REJECT",
     "정상 사유 — 조치 불필요", "OP-001"),
    ("2026-08-19 09:47:00", "PRC-W-4040", "PHT-PRC-01", "prc-p01", "PHT-SCN-02", [],
     "Scanner wafer reject(ALIGN_FAIL)로 Track/Scanner wafer 수 차이", "SCANNER_WAFER_REJECT", "정상 사유 — 조치 불필요", "OP-002"),
    ("2026-10-27 13:05:00", "PRC-W-4040", "PHT-PRC-01", "prc-p01", "PHT-SCN-04", [],
     "Scanner wafer reject로 wafer 수 불일치", "SCANNER_WAFER_REJECT", "정상 사유 — 조치 불필요", "OP-001"),
    ("2026-07-14 13:40:00", "PRS-E-2005", "PHT-PRS-01", "prs-p05", "PHT-TRK-02", [("PRS-E-2005", 9)],
     "Track SW 5.2.1 패치 후 Summary CSV 에 컬럼이 추가되어 필드 수 불일치", "EQP_SW_CHANGE",
     "설비 담당과 확인 후 인터페이스 스펙(TB_INTERFACE.FIELD_COUNT) 갱신, 실패 파일 재처리", "OP-031"),
    ("2026-09-17 09:21:00", "PRC-E-4030", "PHT-PRC-01", "prc-p01", "", [("PRC-W-4032", 4), ("PRC-E-4030", 3)],
     "집계 배치(AGG_HOURLY)를 PRC-01 에서 임시 실행 → 수신 콜백 지연, slow consumer 로 RV 유실", "RV_RECEIVER_OVERLOAD",
     "배치 실행 서버 PRC-02 로 원복, 누락 seq 재전송 요청 (TB_RV_SEND_HIST/RECV_HIST 대조)", "OP-013"),
    ("2026-08-12 16:02:00", "PRC-E-4030", "PHT-PRC-02", "prc-p01", "", [("COM-W-9021", 2)],
     "PRC-02 rvd 재기동 중 수신 단절 (STANDBY 서버, 처리 영향 없음)", "RV_DAEMON_RESTART", "조치 불필요 (PRC-01 정상 수신 확인)", "OP-042"),
    ("2026-06-30 08:35:00", "PRC-E-4012", "PHT-PRC-01", "prc-p01", "PHT-SCN-01", [("PRC-E-4012", 4)],
     "신규 Reticle 제작분 기준정보 등록 전 투입", "MASTER_MISSING_RETICLE", "Reticle 등록 후 해당 Lot 재처리", "OP-031"),
    ("2026-09-03 10:10:00", "PRC-E-4012", "PHT-PRC-01", "prc-p01", "PHT-SCN-04", [("PRC-E-4012", 2)],
     "Reticle 기준정보 등록 누락", "MASTER_MISSING_RETICLE", "Reticle 등록 요청, 재처리", "OP-032"),
    ("2026-07-21 07:55:00", "PRC-E-4010", "PHT-PRC-01", "prc-p01", "PHT-SCN-02", [("PRC-E-4010", 5), ("PRC-W-4105", 1)],
     "신규 Product 첫 투입 시 Recipe 매핑 미등록", "MASTER_MISSING_RECIPE", "기준정보팀 Recipe 등록 후 재처리", "OP-031"),
    ("2026-10-13 14:20:00", "PRC-E-4010", "PHT-PRC-01", "prc-p01", "PHT-SCN-03", [("PRC-E-4010", 3)],
     "Layer 추가에 따른 Recipe 등록 누락", "MASTER_MISSING_RECIPE", "Recipe 등록 후 재처리", "OP-032"),
    ("2026-08-05 22:40:00", "COL-E-1010", "PHT-COL-01", "col-p03", "PHT-TRK-01", [("COL-E-1010", 14), ("PRS-W-2101", 6)],
     "수집 서버 /data 디스크 Full (임시 파일 정리 배치 실패)", "DISK_FULL", "임시 파일 정리, PURGE 작업 재실행, 실패 파일 재수집", "OP-011"),
    ("2026-07-08 14:31:00", "UI-E-5001", "OPS-PC-01", "PhotoMonitorUI", "", [],
     "API 서버 컴포넌트 재배포 중 UI 접속", "API_RESTART", "조치 불필요 (재기동 후 정상)", "OP-002"),
    ("2026-09-24 17:05:00", "UI-E-5001", "OPS-PC-03", "PhotoMonitorUI", "", [],
     "API 서버 재기동 시간대 단발성 연결 실패", "API_RESTART", "조치 불필요", "OP-001"),
    ("2026-11-04 14:18:00", "MON-W-6002", "PHT-PRS-02", "mon-agent", "", [("MON-W-6003", 1), ("PRS-W-2301", 2)],
     "정시 Scanner 이벤트 대용량 파일 여러 건이 같은 PRS 서버에 할당되어 메모리 부족 → swap", "RES_MEMORY_LARGE_FILE",
     "처리 완료 후 자연 회복. 대용량 파일 동시 처리 제한(크기 기반 분배) 개선 과제 등록", "OP-012"),
    ("2026-07-02 11:30:00", "MON-W-6002", "PHT-PRC-02", "mon-agent", "", [("MON-W-6003", 2)],
     "prc 프로세스 메모리 누수(캐시 미해제)로 swap 증가", "RES_MEMORY_LEAK", "해당 프로세스 재기동, 캐시 만료 설정 수정 배포", "OP-012"),
    ("2026-10-19 10:12:00", "COM-E-9003", "PHT-PRC-01", "prc-p01", "", [("COM-E-9003", 6)],
     "인덱스 누락으로 느린 SQL → 커넥션 반환 지연으로 풀 대기", "DB_SLOW_SQL", "DBA 인덱스 추가 후 정상화", "OP-041"),
    ("2026-10-08 09:15:00", "COL-E-1103", "PHT-COL-01", "col-p11", "PHT-TRK-02", [("COL-W-1102", 22), ("COL-E-1103", 11)],
     "TRK-02 설비 EDI 웹 서비스 hang (Connection refused 연속)", "EDI_SERVICE_DOWN", "설비 담당 EDI 서비스 재기동 요청 후 정상", "OP-021"),
    ("2026-07-29 07:10:00", "COL-E-1201", "PHT-COL-01", "col-p04", "PHT-TRK-03", [("COL-E-1201", 3)],
     "설비 PC OS 재설치로 SSH 호스트 키 변경 → Host key verification failed", "SSH_HOSTKEY_CHANGED",
     "보안팀 승인 후 known_hosts 갱신, 누락 시간대 이벤트 재수집", "OP-021"),
    ("2026-10-22 14:31:00", "COL-E-1003", "PHT-COL-02", "col-p09", "PHT-SCN-04", [("COL-W-1002", 2)],
     "4GB 이상 이벤트 파일이 FTP 타임아웃(1800초) 안에 전송되지 않음", "FTP_TIMEOUT_LARGE_FILE",
     "수동 재수집, 대용량 파일 타임아웃 상향 검토", "OP-011"),
]


def background(out: Out, rng: Rng):
    """상세 기간 알람 분포로 과거 기간 배경 알람을 만든다"""
    by_day = defaultdict(Counter)
    for a in out.alarms:
        by_day[a.occur.date()][a.code] += 1
    days = sorted(by_day)
    codes = {c for d in days for c in by_day[d]}
    rates = {}
    for c in sorted(codes):  # set 순서는 실행마다 달라진다(hash 무작위화) → 정렬해야 난수 소비 순서가 고정됨
        vals = sorted(by_day[d][c] for d in days)
        med = vals[len(vals) // 2]
        if med > 0:
            rates[c] = med
    proto = defaultdict(list)
    for a in out.alarms:
        if a.code in rates and len(proto[a.code]) < 40:
            proto[a.code].append(a)
    d = PAST_START
    while d < DETAIL_START:
        for c, r in rates.items():
            # 과거 W 레벨 반복 알람은 일부만 보존된 것으로 가정 (보존 정책: 90일 이전 W 는 표본 보관)
            keep = 0.5 if code_level(c) in ("E", "F") else 0.3
            n = sum(1 for _ in range(r * 2) if rng.chance(0.5 * keep))
            for _ in range(n):
                p = rng.choice(proto[c])
                t = d + timedelta(seconds=rng.uniform(0, 86399))
                add_past(out, c, t, p.server, p.proc, p.eqp, p.message, rng)
        d += timedelta(days=1)


def add_past(out: Out, code: str, t: datetime, server: str, proc: str, eqp: str, msg: str, rng: Rng) -> AlarmRec:
    day = t.strftime("%Y%m%d")
    out.alarm_seq[day] += 1
    lot = f"L{t.strftime('%y%m%d')}{rng.randint(0, 5)}{chr(65 + rng.randint(0, 25))}" if code[:3] in ("COL", "PRS", "PRC") else ""
    rec = AlarmRec(f"ALM-{day}-{out.alarm_seq[day]:06d}", code, t, server, proc, lot, eqp, "", "", "", None, msg, True, None)
    out.alarms.append(rec)
    return rec


def past_cases(out: Out, rng: Rng) -> list[tuple]:
    actions = []
    for (t_s, code, server, proc, eqp, chain, cause, cat, action, oper) in PAST_CASES:
        t = dt(t_s)
        a = alarm_by_code(code)
        msg = generic_msg(a, eqp)
        rep = add_past(out, code, t, server, proc, eqp, msg, rng)
        for c, n in chain:
            for k in range(n):
                tt = t + timedelta(seconds=rng.uniform(-300, 3600))
                srv = server if c[:3] in ("COL", "PRS", "PRC", "UI-") else server
                add_past(out, c, tt, srv, proc, eqp, generic_msg(alarm_by_code(c), eqp), rng)
        actions.append((rep.alarm_id, cause, cat, action, t + timedelta(hours=rng.uniform(0.5, 6)), oper))
    return actions


def routine_actions(out: Out, rng: Rng, exclude_ids: set[str]) -> list[tuple]:
    """노이즈 알람의 '조치 불필요' 종결 이력"""
    rules = {
        "COL-W-1102": ("설비 EDI 응답 지연, 재시도 후 성공", "EDI_TRANSIENT", "조치 불필요 (재시도 내 성공 확인)", 0.06),
        "COL-E-1103": ("EDI 단발성 재시도 소진, 다음 주기 정상 수집", "EDI_TRANSIENT", "다음 주기 재수집 확인, 조치 불필요", 0.5),
        "MON-W-6001": ("정시 수집 몰림으로 1~2분 CPU 초과 후 회복", "CPU_TRANSIENT", "조치 불필요", 0.35),
        "PRS-W-2040": ("Scanner 이벤트 대용량 파일 (정상)", "LARGE_FILE_NORMAL", "조치 불필요", 0.08),
        "PRC-W-4201": ("설비 파라미터 실제 이탈", "SPEC_OOS_REAL", "설비 담당 통보, 설비 점검 후 정상", 0.3),
        "UI-W-5002": ("조회 범위 과다로 응답 지연", "UI_SLOW_QUERY", "조회 기간 축소 안내", 0.2),
        "PRS-W-2007": ("설비 대기 구간 빈 파일", "EMPTY_FILE_NORMAL", "조치 불필요", 0.4),
        "MON-W-6030": ("대용량 파싱 중 Full GC", "GC_LARGE_FILE", "조치 불필요", 0.3),
    }
    acts = []
    for a in out.alarms:
        if a.alarm_id in exclude_ids or a.code not in rules or not a.saved_to_db:
            continue
        cause, cat, act, p = rules[a.code]
        if rng.chance(p):
            oper = rng.choice(["OP-001", "OP-002", "OP-003", "OP-011", "OP-012"])
            acts.append((a.alarm_id, cause, cat, act, a.occur + timedelta(minutes=rng.uniform(20, 300)), oper))
    return acts


def code_level(code: str) -> str:
    return code.split("-")[1]


def alarm_by_code(code: str) -> dict:
    return next(a for a in C.ALARMS if a["code"] == code)


def generic_msg(a: dict, eqp: str) -> str:
    n = a["template"].count("{}")
    return fmt_slf4j(a["template"], tuple(["-"] * n)) if n else a["template"]
