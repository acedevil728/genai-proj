"""DB 스키마 (SQLite, Oracle 대체). 테이블·컬럼 한글 설명은 TB_META_COLUMN 으로도 제공한다 (Oracle ALL_COL_COMMENTS 대응).

컬럼 정의: (이름, Oracle 타입, 설명, 민감여부)
"""
from __future__ import annotations

T = "VARCHAR2"

TABLES: dict[str, tuple[str, list[tuple]]] = {
    # ---------------------------------------------------------------- 기준 정보
    "TB_EQUIPMENT": ("설비", [
        ("EQP_ID", "VARCHAR2(12)", "설비 ID (PHT-TRK-01 등)"), ("EQP_TYPE", "VARCHAR2(10)", "설비 유형 TRACK/SCANNER"),
        ("CELL_ID", "VARCHAR2(6)", "Litho Cell ID"), ("MODEL", "VARCHAR2(20)", "모델"), ("VENDOR", "VARCHAR2(20)", "벤더"),
        ("SW_VERSION", "VARCHAR2(12)", "설비 SW 버전"), ("STATUS", "VARCHAR2(6)", "설비 상태"), ("USE_YN", "CHAR(1)", "사용 여부"),
        ("HOST", "VARCHAR2(40)", "설비 제어 PC 호스트 (EDI/SSH 대상)"), ("PC_SERIAL", "VARCHAR2(12)", "설비 제어 PC 자산번호")]),
    "TB_SERVER": ("서버", [
        ("SERVER_ID", "VARCHAR2(12)", "서버 ID"), ("HOST", "VARCHAR2(20)", "IP"), ("ROLE", "VARCHAR2(4)", "역할 COL/PRS/SND/PRC/MON"),
        ("CPU_CORES", "NUMBER(3)", "CPU 코어 수"), ("MEM_GB", "NUMBER(4)", "메모리(GB)"), ("SWAP_GB", "NUMBER(4)", "swap(GB)"),
        ("PROC_CNT", "NUMBER(3)", "워커 프로세스 수"), ("RV_DAEMON", "VARCHAR2(20)", "RV daemon"), ("USE_YN", "CHAR(1)", "사용 여부")]),
    "TB_INTERFACE": ("인터페이스 정의 (설비별 수집 대상)", [
        ("IF_ID", "VARCHAR2(12)", "인터페이스 ID (TRK01_SUM 등)"), ("EQP_ID", "VARCHAR2(12)", "설비 ID"),
        ("DATA_KIND", "VARCHAR2(10)", "데이터 종류 SUMMARY/PARAM/RESULT/EVENT"), ("COLLECT_METHOD", "VARCHAR2(6)", "수집 방식 FTP/HTTP/SSH"),
        ("ENDPOINT", "VARCHAR2(200)", "수집 엔드포인트"), ("FILE_PATTERN", "VARCHAR2(60)", "파일명 패턴"),
        ("FILE_FORMAT", "VARCHAR2(6)", "형식 CSV/XML/JSON/FIXED"), ("FIELD_COUNT", "NUMBER(3)", "필드 수 (CSV)"),
        ("SRC_PATH", "VARCHAR2(100)", "원천 경로"), ("TIMEOUT_SEC", "NUMBER(5)", "수집 타임아웃(초)"),
        ("RETRY_CNT", "NUMBER(2)", "재시도 횟수 (최초 1회 제외)"), ("STABLE_WAIT_SEC", "NUMBER(4)", "파일 안정화 대기(초)"),
        ("SPEC_VERSION", "VARCHAR2(16)", "인터페이스 스펙 버전"), ("UPD_DT", "DATE", "수정 일시")]),
    "TB_INTERFACE_FIELD": ("인터페이스 필드 스펙", [
        ("IF_ID", "VARCHAR2(12)", "인터페이스 ID"), ("SEQ", "NUMBER(3)", "필드 순서"), ("FIELD_NAME", "VARCHAR2(30)", "필드명"),
        ("DATA_TYPE", "VARCHAR2(10)", "타입"), ("LENGTH", "NUMBER(4)", "길이"), ("NULLABLE_YN", "CHAR(1)", "NULL 허용")]),
    "TB_RV_SUBJECT": ("RV Subject 정의", [
        ("SUBJECT", "VARCHAR2(40)", "Subject"), ("SERVICE", "VARCHAR2(10)", "RV service"), ("NETWORK", "VARCHAR2(20)", "RV network"),
        ("DAEMON", "VARCHAR2(20)", "RV daemon"), ("PUBLISHER", "VARCHAR2(10)", "발행 모듈"), ("SUBSCRIBER", "VARCHAR2(10)", "구독 모듈"),
        ("USE_YN", "CHAR(1)", "사용 여부")]),
    "TB_RECIPE": ("Recipe 기준", [
        ("RECIPE_ID", "VARCHAR2(20)", "Recipe ID (PH-{PRODUCT}-{LAYER}-{NN})", "Y"), ("EQP_TYPE", "VARCHAR2(10)", "적용 설비 유형"),
        ("PRODUCT", "VARCHAR2(8)", "Product"), ("LAYER", "VARCHAR2(4)", "Layer"), ("STEP_ID", "VARCHAR2(10)", "Step"),
        ("USE_YN", "CHAR(1)", "사용 여부"), ("REG_DT", "DATE", "등록 일시")]),
    "TB_RECIPE_SPEC": ("공정 파라미터 Spec", [
        ("RECIPE_ID", "VARCHAR2(20)", "Recipe ID", "Y"), ("PARAM_NAME", "VARCHAR2(16)", "파라미터 DOSE/FOCUS/SPIN_RPM/PEB_TEMP/FILM_THICK"),
        ("TARGET", "NUMBER", "목표값"), ("LSL", "NUMBER", "하한"), ("USL", "NUMBER", "상한")]),
    "TB_RETICLE": ("Reticle 기준", [
        ("RETICLE_ID", "VARCHAR2(20)", "Reticle ID"), ("PRODUCT", "VARCHAR2(8)", "Product"), ("LAYER", "VARCHAR2(4)", "Layer"),
        ("STATUS", "VARCHAR2(10)", "상태 ACTIVE/INACTIVE"), ("REG_DT", "DATE", "등록 일시")]),
    "TB_ALARM_MASTER": ("등록 알람 마스터 (운영자 관리)", [
        ("ALARM_CODE", "VARCHAR2(12)", "알람 코드"), ("ALARM_NAME", "VARCHAR2(60)", "알람명"), ("LEVEL", "CHAR(1)", "레벨 F/E/W/I"),
        ("MODULE", "VARCHAR2(4)", "모듈"), ("ALARM_TYPE", "VARCHAR2(4)", "유형 SYS/DATA/RV/RES/DB"), ("DESCRIPTION", "VARCHAR2(200)", "설명"),
        ("POSSIBLE_CAUSE", "VARCHAR2(200)", "예상 원인 (운영자 작성)"), ("STANDARD_ACTION", "VARCHAR2(200)", "표준 조치"),
        ("OWNER_TEAM", "VARCHAR2(20)", "담당 팀"), ("NOTIFY_YN", "CHAR(1)", "통보 여부"), ("USE_YN", "CHAR(1)", "사용 여부"),
        ("REG_DT", "DATE", "등록일"), ("UPD_DT", "DATE", "수정일")]),
    "TB_CONFIG": ("운영 파라미터 (서버별 값이 공통값('*')보다 우선)", [
        ("MODULE", "VARCHAR2(8)", "모듈"), ("SERVER_ID", "VARCHAR2(12)", "서버 ID ('*'=공통)"), ("CFG_KEY", "VARCHAR2(60)", "키"),
        ("CFG_VALUE", "VARCHAR2(200)", "값"), ("UPD_DT", "DATE", "수정 일시")]),
    "TB_OPERATOR": ("담당자 (가명)", [
        ("OPER_ID", "VARCHAR2(8)", "담당자 ID"), ("NAME", "VARCHAR2(20)", "이름(가명)"), ("TEAM", "VARCHAR2(20)", "팀"),
        ("ROLE", "VARCHAR2(10)", "역할")]),
    # ---------------------------------------------------------------- 이력
    "TB_ALARM_HIST": ("알람 발생 이력 (AlarmManager 가 저장. DB 장애 중 알람은 저장되지 않을 수 있음)", [
        ("ALARM_ID", "VARCHAR2(20)", "알람 ID"), ("ALARM_CODE", "VARCHAR2(12)", "알람 코드"), ("OCCUR_DT", "DATE", "발생 일시"),
        ("SERVER_ID", "VARCHAR2(12)", "발생 서버"), ("PROC_ID", "VARCHAR2(16)", "발생 프로세스"), ("LOT_ID", "VARCHAR2(10)", "Lot ID"),
        ("EQP_ID", "VARCHAR2(12)", "설비 ID"), ("TXID", "VARCHAR2(24)", "TXID"), ("MESSAGE", "VARCHAR2(400)", "메시지"),
        ("STATUS", "VARCHAR2(8)", "상태 NEW/ACK/CLOSED")]),
    "TB_ACTION_HIST": ("조치 이력 (과거 사례)", [
        ("ACTION_ID", "VARCHAR2(16)", "조치 ID"), ("ALARM_ID", "VARCHAR2(20)", "대표 알람 ID"), ("ROOT_CAUSE", "VARCHAR2(300)", "근본 원인"),
        ("CAUSE_CATEGORY", "VARCHAR2(30)", "원인 카테고리"), ("ACTION_DESC", "VARCHAR2(300)", "조치 내용"),
        ("ACTION_DT", "DATE", "조치 일시"), ("OPER_ID", "VARCHAR2(8)", "담당자")]),
    "TB_FILE_COLLECT_HIST": ("파일 수집 이력", [
        ("COLLECT_SEQ", "NUMBER", "수집 순번"), ("IF_ID", "VARCHAR2(12)", "인터페이스 ID"), ("LOT_ID", "VARCHAR2(10)", "Lot ID"),
        ("TXID", "VARCHAR2(24)", "TXID"), ("COLLECT_METHOD", "VARCHAR2(6)", "수집 방식"), ("FILE_NAME", "VARCHAR2(60)", "파일명"),
        ("FILE_SIZE", "NUMBER", "파일 크기(Byte)"), ("ATTEMPT_CNT", "NUMBER(2)", "시도 횟수 1~3"), ("ELAPSED_MS", "NUMBER", "소요 시간(ms)"),
        ("SERVER_ID", "VARCHAR2(12)", "수집 서버"), ("PROC_ID", "VARCHAR2(16)", "수집 프로세스"), ("COLLECT_DT", "DATE", "수집 시작 일시"),
        ("RESULT", "VARCHAR2(4)", "결과 OK/FAIL"), ("ERR_MSG", "VARCHAR2(200)", "오류 메시지")]),
    "TB_PARSE_HIST": ("파싱 이력", [
        ("PARSE_SEQ", "NUMBER", "파싱 순번"), ("COLLECT_SEQ", "NUMBER", "수집 순번"), ("LOT_ID", "VARCHAR2(10)", "Lot ID"),
        ("TXID", "VARCHAR2(24)", "TXID"), ("IF_ID", "VARCHAR2(12)", "인터페이스 ID"), ("SERVER_ID", "VARCHAR2(12)", "파싱 서버"),
        ("PROC_ID", "VARCHAR2(16)", "파싱 프로세스"), ("FILE_SIZE", "NUMBER", "파일 크기(Byte)"), ("PEAK_MEM_MB", "NUMBER", "최대 메모리(MB)"),
        ("ELAPSED_MS", "NUMBER", "소요 시간(ms)"), ("TOTAL_CNT", "NUMBER", "전체 레코드"), ("SUCCESS_CNT", "NUMBER", "성공"),
        ("FAIL_CNT", "NUMBER", "실패"), ("RESULT", "VARCHAR2(4)", "결과 OK/FAIL"), ("ERR_MSG", "VARCHAR2(200)", "오류"),
        ("PARSE_DT", "DATE", "파싱 시작 일시")]),
    "TB_RV_SEND_HIST": ("RV 송신 이력 (송신 성공 ≠ 수신 보장)", [
        ("SEND_SEQ", "NUMBER", "송신 순번"), ("SUBJECT", "VARCHAR2(40)", "Subject"), ("SEQ_NO", "NUMBER", "Subject 별 시퀀스"),
        ("LOT_ID", "VARCHAR2(10)", "Lot ID"), ("TXID", "VARCHAR2(24)", "TXID"), ("SEND_DT", "DATE", "송신 일시"),
        ("MSG_SIZE", "NUMBER", "메시지 크기"), ("RESULT", "VARCHAR2(4)", "결과 OK/FAIL"), ("ERR_MSG", "VARCHAR2(200)", "오류"),
        ("RESEND_YN", "CHAR(1)", "재전송 여부 (재전송은 원래 SEQ_NO 유지)")]),
    "TB_RV_RECV_HIST": ("RV 수신 이력 (PRC-01 PRIMARY, PRC-02 STANDBY 각각 기록)", [
        ("RECV_SEQ", "NUMBER", "수신 순번"), ("SUBJECT", "VARCHAR2(40)", "Subject"), ("SEQ_NO", "NUMBER", "시퀀스"),
        ("LOT_ID", "VARCHAR2(10)", "Lot ID"), ("TXID", "VARCHAR2(24)", "TXID"), ("RECV_SERVER", "VARCHAR2(12)", "수신 서버"),
        ("RECV_DT", "DATE", "수신(콜백 시작) 일시"), ("GAP_YN", "CHAR(1)", "직전 seq 와 불연속 여부")]),
    "TB_PROCESS_HIST": ("PRC 처리 이력", [
        ("PROC_SEQ", "NUMBER", "처리 순번"), ("LOT_ID", "VARCHAR2(10)", "Lot ID"), ("TXID", "VARCHAR2(24)", "TXID"),
        ("JOB_NAME", "VARCHAR2(20)", "작업 TRK_SUMMARY/SCN_RESULT"), ("SERVER_ID", "VARCHAR2(12)", "처리 서버"),
        ("PROC_ID", "VARCHAR2(16)", "처리 프로세스"), ("START_DT", "DATE", "시작"), ("END_DT", "DATE", "종료"),
        ("RESULT", "VARCHAR2(4)", "결과 OK/FAIL"), ("ERR_MSG", "VARCHAR2(200)", "오류")]),
    "TB_SERVER_RESOURCE_HIST": ("서버 리소스 이력 (1분)", [
        ("SERVER_ID", "VARCHAR2(12)", "서버 ID"), ("SAMPLE_DT", "DATE", "샘플 일시"), ("CPU_PCT", "NUMBER(5,1)", "CPU 사용률(%)"),
        ("MEM_PCT", "NUMBER(5,1)", "메모리 사용률(%)"), ("SWAP_USED_MB", "NUMBER", "swap 사용량(MB)"), ("LOAD_AVG", "NUMBER(6,2)", "load average"),
        ("BUSY_PROC_CNT", "NUMBER(3)", "작업 중 워커 수")]),
    "TB_PROC_STATUS_HIST": ("프로세스 상태 이력", [
        ("SERVER_ID", "VARCHAR2(12)", "서버 ID"), ("PROC_ID", "VARCHAR2(16)", "프로세스 ID"), ("MODULE", "VARCHAR2(4)", "모듈"),
        ("EVENT", "VARCHAR2(8)", "START/STOP/RESTART/OOM/HANG"), ("EVENT_DT", "DATE", "일시"), ("HEAP_USED_MB", "NUMBER", "힙 사용량(MB)"),
        ("CUR_LOT_ID", "VARCHAR2(10)", "처리 중/대기 중이던 Lot"), ("CUR_FILE", "VARCHAR2(60)", "처리 중 파일"),
        ("CUR_FILE_SIZE", "NUMBER", "처리 중 파일 크기")]),
    "TB_DB_SESSION_HIST": ("DB 주목 세션 스냅샷 (5분, ACTIVE·열린 트랜잭션·blocking 세션만)", [
        ("SNAP_DT", "DATE", "스냅샷 일시"), ("SID", "NUMBER", "세션 ID"), ("SERIAL_NO", "NUMBER", "Serial#"), ("DB_USER", "VARCHAR2(20)", "DB 계정"),
        ("CLIENT_SERVER", "VARCHAR2(12)", "클라이언트 서버"), ("CLIENT_PROC_ID", "VARCHAR2(16)", "클라이언트 프로세스"),
        ("MODULE", "VARCHAR2(4)", "모듈"), ("STATUS", "VARCHAR2(8)", "ACTIVE/INACTIVE"), ("LOGON_DT", "DATE", "로그온 일시"),
        ("LAST_CALL_SEC", "NUMBER", "마지막 호출 후 경과(초)"), ("SQL_ID", "VARCHAR2(13)", "SQL ID"), ("SQL_SUMMARY", "VARCHAR2(200)", "SQL 요약"),
        ("WAIT_EVENT", "VARCHAR2(60)", "대기 이벤트"), ("BLOCKING_SID", "NUMBER", "이 세션을 막고 있는 SID"),
        ("TX_START_DT", "DATE", "트랜잭션 시작 일시")]),
    "TB_DB_SESSION_STAT": ("DB 세션 수 (5분, 클라이언트 서버별). 합계를 DB 한도(600)와 비교", [
        ("SNAP_DT", "DATE", "스냅샷 일시"), ("CLIENT_SERVER", "VARCHAR2(12)", "클라이언트 서버"), ("MODULE", "VARCHAR2(4)", "모듈"),
        ("SESSION_CNT", "NUMBER", "세션 수"), ("ACTIVE_CNT", "NUMBER", "ACTIVE"), ("INACTIVE_CNT", "NUMBER", "INACTIVE")]),
    "TB_DB_POOL_HIST": ("커넥션 풀 상태 (프로세스별 10분, 보존 14일)", [
        ("SERVER_ID", "VARCHAR2(12)", "서버 ID"), ("PROC_ID", "VARCHAR2(16)", "프로세스"), ("SAMPLE_DT", "DATE", "샘플 일시"),
        ("ACTIVE_CNT", "NUMBER", "사용 중 커넥션"), ("IDLE_CNT", "NUMBER", "유휴 커넥션"), ("MAX_SIZE", "NUMBER", "풀 최대 크기"),
        ("WAIT_CNT", "NUMBER", "획득 대기 건수"), ("TIMEOUT_CNT", "NUMBER", "획득 타임아웃 건수")]),
    "TB_LOT_HIST": ("Lot 진행 이력", [
        ("LOT_ID", "VARCHAR2(10)", "Lot ID"), ("EQP_ID", "VARCHAR2(12)", "Track 설비"), ("CELL_ID", "VARCHAR2(6)", "Cell"),
        ("RECIPE_ID", "VARCHAR2(20)", "Recipe ID", "Y"), ("RETICLE_ID", "VARCHAR2(20)", "Reticle ID"), ("PRODUCT", "VARCHAR2(8)", "Product"),
        ("LAYER", "VARCHAR2(4)", "Layer"), ("STEP_ID", "VARCHAR2(10)", "Step"), ("WAFER_CNT", "NUMBER(2)", "Wafer 수"),
        ("TRACK_IN_DT", "DATE", "Track In"), ("TRACK_OUT_DT", "DATE", "Track Out")]),
    "TB_WAFER_SUMMARY": ("Wafer 공정 요약값 (PRC 판정 결과)", [
        ("LOT_ID", "VARCHAR2(10)", "Lot ID"), ("WAFER_ID", "VARCHAR2(2)", "Wafer"), ("EQP_ID", "VARCHAR2(12)", "설비"),
        ("PARAM_NAME", "VARCHAR2(16)", "파라미터"), ("VALUE", "NUMBER", "값"), ("JUDGE", "VARCHAR2(4)", "OK/OOS")]),
    "TB_BATCH_JOB_HIST": ("배치 실행 이력", [
        ("JOB_SEQ", "NUMBER", "순번"), ("JOB_NAME", "VARCHAR2(20)", "배치명"), ("SERVER_ID", "VARCHAR2(12)", "실행 서버"),
        ("START_DT", "DATE", "시작"), ("END_DT", "DATE", "종료"), ("STATUS", "VARCHAR2(8)", "상태"), ("PROC_CNT", "NUMBER", "처리 건수")]),
    "TB_MASTER_CHANGE_HIST": ("기준정보·설정 변경 이력", [
        ("CHG_SEQ", "NUMBER", "순번"), ("TABLE_NAME", "VARCHAR2(30)", "대상 테이블"), ("KEY_VAL", "VARCHAR2(80)", "대상 키"),
        ("CHG_TYPE", "VARCHAR2(8)", "INSERT/UPDATE/DELETE"), ("BEFORE_VAL", "VARCHAR2(200)", "변경 전"), ("AFTER_VAL", "VARCHAR2(200)", "변경 후"),
        ("CHG_DT", "DATE", "변경 일시"), ("OPER_ID", "VARCHAR2(8)", "담당자"), ("CHG_NOTE", "VARCHAR2(200)", "변경 사유")]),
}

INDEXES = [
    ("TB_ALARM_HIST", ["OCCUR_DT"]), ("TB_ALARM_HIST", ["ALARM_CODE", "OCCUR_DT"]), ("TB_ALARM_HIST", ["LOT_ID"]),
    ("TB_FILE_COLLECT_HIST", ["COLLECT_DT"]), ("TB_FILE_COLLECT_HIST", ["LOT_ID"]), ("TB_FILE_COLLECT_HIST", ["IF_ID", "COLLECT_DT"]),
    ("TB_PARSE_HIST", ["PARSE_DT"]), ("TB_PARSE_HIST", ["LOT_ID"]), ("TB_PARSE_HIST", ["SERVER_ID", "PARSE_DT"]),
    ("TB_RV_SEND_HIST", ["SUBJECT", "SEQ_NO"]), ("TB_RV_SEND_HIST", ["SEND_DT"]), ("TB_RV_SEND_HIST", ["LOT_ID"]),
    ("TB_RV_RECV_HIST", ["SUBJECT", "SEQ_NO"]), ("TB_RV_RECV_HIST", ["RECV_DT"]), ("TB_RV_RECV_HIST", ["LOT_ID"]),
    ("TB_PROCESS_HIST", ["LOT_ID"]), ("TB_PROCESS_HIST", ["START_DT"]),
    ("TB_SERVER_RESOURCE_HIST", ["SERVER_ID", "SAMPLE_DT"]), ("TB_PROC_STATUS_HIST", ["SERVER_ID", "EVENT_DT"]),
    ("TB_DB_SESSION_HIST", ["SNAP_DT"]), ("TB_DB_SESSION_STAT", ["SNAP_DT"]), ("TB_DB_POOL_HIST", ["SERVER_ID", "PROC_ID", "SAMPLE_DT"]),
    ("TB_LOT_HIST", ["LOT_ID"]), ("TB_LOT_HIST", ["TRACK_IN_DT"]), ("TB_WAFER_SUMMARY", ["LOT_ID"]),
    ("TB_BATCH_JOB_HIST", ["START_DT"]), ("TB_MASTER_CHANGE_HIST", ["CHG_DT"]), ("TB_ACTION_HIST", ["ALARM_ID"]),
]

PRIMARY_KEYS = {
    "TB_EQUIPMENT": ["EQP_ID"], "TB_SERVER": ["SERVER_ID"], "TB_INTERFACE": ["IF_ID"], "TB_INTERFACE_FIELD": ["IF_ID", "SEQ"],
    "TB_RV_SUBJECT": ["SUBJECT"], "TB_RECIPE": ["RECIPE_ID"], "TB_RECIPE_SPEC": ["RECIPE_ID", "PARAM_NAME"],
    "TB_RETICLE": ["RETICLE_ID"], "TB_ALARM_MASTER": ["ALARM_CODE"], "TB_CONFIG": ["MODULE", "SERVER_ID", "CFG_KEY"],
    "TB_OPERATOR": ["OPER_ID"], "TB_ALARM_HIST": ["ALARM_ID"], "TB_ACTION_HIST": ["ACTION_ID"],
    "TB_FILE_COLLECT_HIST": ["COLLECT_SEQ"], "TB_PARSE_HIST": ["PARSE_SEQ"], "TB_RV_SEND_HIST": ["SEND_SEQ"],
    "TB_RV_RECV_HIST": ["RECV_SEQ"], "TB_PROCESS_HIST": ["PROC_SEQ"], "TB_BATCH_JOB_HIST": ["JOB_SEQ"],
    "TB_MASTER_CHANGE_HIST": ["CHG_SEQ"], "TB_LOT_HIST": ["LOT_ID"],
}

# Recipe ID 마스킹 규칙 (§7.8)
MASK_RULE = "RECIPE_ID:PH-{PRODUCT}-{LAYER}-{NN} → <RCP_nnn>"


def sqlite_type(oracle: str) -> str:
    o = oracle.upper()
    if o.startswith("NUMBER"):
        return "REAL" if "," in o or o == "NUMBER" else "INTEGER"
    return "TEXT"


def sqlite_ddl() -> str:
    out = ["-- PHT 알람 분석 예시 DB (SQLite). Oracle 타입은 주석과 TB_META_COLUMN 참고", "PRAGMA foreign_keys = OFF;", ""]
    for t, (desc, cols) in TABLES.items():
        out.append(f"-- {t}: {desc}")
        lines = []
        for c in cols:
            lines.append(f"    {c[0]} {sqlite_type(c[1])}  -- {c[1]} {c[2]}")
        pk = PRIMARY_KEYS.get(t)
        body = ",\n".join(l.split("  --")[0] for l in lines)
        comments = "\n".join(l for l in lines)
        out.append(f"CREATE TABLE {t} (\n{body}" + (f",\n    PRIMARY KEY ({', '.join(pk)})" if pk else "") + "\n);")
        out.append("/*\n" + comments + "\n*/\n")
    for i, (t, cols) in enumerate(INDEXES):
        out.append(f"CREATE INDEX IX_{t[3:]}_{i:02d} ON {t} ({', '.join(cols)});")
    out.append("""
CREATE TABLE TB_META_TABLE (TABLE_NAME TEXT PRIMARY KEY, TABLE_DESC TEXT);
CREATE TABLE TB_META_COLUMN (
    TABLE_NAME TEXT, COLUMN_ID INTEGER, COLUMN_NAME TEXT, ORACLE_TYPE TEXT, SQLITE_TYPE TEXT,
    COLUMN_DESC TEXT, SENSITIVE_YN TEXT, MASK_RULE TEXT,
    PRIMARY KEY (TABLE_NAME, COLUMN_NAME)
);""")
    return "\n".join(out)


def oracle_mapping_md() -> str:
    return """# SQLite ↔ Oracle 매핑

예시 환경은 SQLite, 실제 환경은 Oracle 이다. 테이블·컬럼 이름은 동일하게 유지한다.

| Oracle | SQLite | 비고 |
|---|---|---|
| VARCHAR2(n), CHAR(n) | TEXT | |
| NUMBER(p) | INTEGER | |
| NUMBER, NUMBER(p,s) | REAL | |
| DATE / TIMESTAMP | TEXT (`YYYY-MM-DD HH24:MI:SS`) | 문자열 비교로 기간 조건 가능 |
| `ALL_TAB_COMMENTS` / `ALL_COL_COMMENTS` | `TB_META_TABLE` / `TB_META_COLUMN` | 민감 컬럼 표시(SENSITIVE_YN, MASK_RULE) 포함 |

## 자주 쓰는 함수

| 용도 | Oracle | SQLite |
|---|---|---|
| 행 수 제한 | `FETCH FIRST n ROWS ONLY` | `LIMIT n` |
| 날짜 리터럴 | `TO_DATE('2026-12-01 09:00:00','YYYY-MM-DD HH24:MI:SS')` | `'2026-12-01 09:00:00'` |
| 분 더하기 | `dt + INTERVAL '10' MINUTE` | `datetime(dt, '+10 minutes')` |
| 시간 단위 절삭 | `TRUNC(dt, 'HH24')` | `strftime('%Y-%m-%d %H:00:00', dt)` |
| 날짜 차이(초) | `(b - a) * 86400` | `(julianday(b) - julianday(a)) * 86400` |
| 문자열 연결 | `a \\|\\| b` | `a \\|\\| b` |
| NULL 대체 | `NVL(a, b)` | `IFNULL(a, b)` |

## 세션 뷰

실제 환경에서 DB 세션은 `V$SESSION`, `V$TRANSACTION` 으로 조회하지만, Agent 용 읽기 전용 계정은 세션 뷰 권한이 없을 수 있다.
그래서 MON(DbSessionMonitor)이 5분마다 수집한 `TB_DB_SESSION_HIST`, `TB_DB_SESSION_STAT` 을 조회한다.
"""
