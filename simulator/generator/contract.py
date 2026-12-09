"""
예시 시스템 공통 계약 (Single source of truth).

- sample_system/ 의 Java/C# 코드, 설정, 운영 문서, 데이터 생성기(generator/)가 모두 이 정의를 따른다.
- 코드 작성자는 ALARMS 의 code / class / method / template 과 LOGS 의 template 을 **그대로** 코드에 넣어야 한다.
  (생성기가 코드에서 해당 문장의 라인 번호를 찾아 Splunk 로그의 [Class:line] 을 만든다)
- 모든 데이터는 가상(합성)이다.
"""
from __future__ import annotations

# ---------------------------------------------------------------- 기간
DETAIL_START = "2026-11-08"  # 상세 이력·Splunk 로그 보존 시작 (30일+)
DETAIL_END = "2026-12-08"  # 마지막 날 (포함)
ALARM_HIST_START = "2026-05-01"  # 알람·조치 이력은 더 길게 보존
POOL_HIST_START = "2026-11-25"  # 커넥션 풀 이력 보존 14일

# ---------------------------------------------------------------- 서버 / 프로세스
# PROC_CNT: 서버당 워커 프로세스 수 (약 16)
SERVERS = [
    # id, role, host, cores, mem_gb, swap_gb, proc_cnt, rv_daemon
    ("PHT-COL-01", "COL", "10.10.21.11", 16, 64, 16, 16, "tcp:7500"),
    ("PHT-COL-02", "COL", "10.10.21.12", 16, 64, 16, 16, "tcp:7500"),
    ("PHT-PRS-01", "PRS", "10.10.21.21", 32, 128, 32, 16, "tcp:7500"),
    ("PHT-PRS-02", "PRS", "10.10.21.22", 32, 128, 32, 16, "tcp:7500"),
    ("PHT-SND-01", "SND", "10.10.21.31", 16, 64, 16, 16, "tcp:7500"),
    ("PHT-PRC-01", "PRC", "10.10.21.41", 32, 128, 32, 16, "tcp:7500"),
    ("PHT-PRC-02", "PRC", "10.10.21.42", 32, 128, 32, 16, "tcp:7500"),
    ("PHT-MON-01", "MON", "10.10.21.51", 8, 32, 8, 2, "tcp:7500"),
]
DB_MODULE_SERVERS = [s[0] for s in SERVERS if s[1] in ("COL", "PRS", "SND", "PRC")]

# 프로세스 ID 규칙: {module 소문자}-p{01..16}, MON: mon-agent(각 서버), mon-db(PHT-MON-01)
def proc_ids(server_id: str) -> list[str]:
    role = next(s[1] for s in SERVERS if s[0] == server_id)
    if role == "MON":
        return ["mon-agent", "mon-db"]
    n = next(s[6] for s in SERVERS if s[0] == server_id)
    return [f"{role.lower()}-p{i:02d}" for i in range(1, n + 1)]

# UI 클라이언트 (운영자 PC). UI 알람은 이 호스트에서 발생
UI_HOSTS = ["OPS-PC-01", "OPS-PC-02", "OPS-PC-03"]
API_SERVER = "PHT-PRC-01"  # UI가 호출하는 REST API(PrcApiServer)가 PRC-01에서 동작

# ---------------------------------------------------------------- 설비 / Cell
CELLS = [
    ("LC01", "PHT-TRK-01", "PHT-SCN-01"),
    ("LC02", "PHT-TRK-02", "PHT-SCN-02"),
    ("LC03", "PHT-TRK-03", "PHT-SCN-03"),
    ("LC04", "PHT-TRK-04", "PHT-SCN-04"),
]
TRK_MODEL, SCN_MODEL = "TRK-MODEL-X", "SCN-MODEL-K"
TRK_VENDOR, SCN_VENDOR = "VENDOR_A", "VENDOR_B"
TRK_SW_BASE, SCN_SW_BASE = "5.2.1", "3.8.0"
# 원천 파일 서버 (FTP)
SOURCE_FTP = {"TRK": "trk-src.fab1.local", "SCN": "scn-src.fab1.local"}
# 수집 담당: COL-01 = Track 계열, COL-02 = Scanner 계열
COLLECT_SERVER = {"TRK": "PHT-COL-01", "SCN": "PHT-COL-02"}

PRODUCTS = ["P0231", "P0418", "P0522", "P0607"]
LAYERS = ["CT", "M1", "V1", "M2"]
NEW_PRODUCT = "N3A"  # S6: 12/06 첫 투입, Recipe 미등록

# ---------------------------------------------------------------- 인터페이스 (TB_INTERFACE)
# DATA_KIND / COLLECT_METHOD / FORMAT / FIELD_COUNT / TIMEOUT_SEC / STABLE_WAIT_SEC / SPEC_VERSION
INTERFACE_KINDS = {
    "TRK_SUM": ("SUMMARY", "FTP", "CSV", 24, 120, 30, "TRK-SUM-2.3"),
    "TRK_EDI": ("PARAM", "HTTP", "JSON", 0, 10, 0, "TRK-EDI-1.1"),
    "TRK_EVT": ("EVENT", "SSH", "FIXED", 12, 300, 30, "TRK-EVT-1.4"),
    "SCN_RES": ("RESULT", "FTP", "XML", 0, 600, 30, "SCN-RES-4.2"),
    "SCN_EVT": ("EVENT", "FTP", "XML", 0, 1800, 30, "SCN-EVT-2.0"),  # 시간당 이벤트 XML, 100MB~5GB
}
FILE_PATTERNS = {
    "TRK_SUM": "TRK{n}_SUM_{yyyymmdd}_{hhmm}.csv",
    "TRK_EDI": "TRK{n}_EDI_{lot}.json",
    "TRK_EVT": "TRK{n}_EVT_{yyyymmdd}_{hh}00.log",
    "SCN_RES": "SCN{n}_RES_{lot}.xml",
    "SCN_EVT": "SCN{n}_EVT_{yyyymmdd}_{hh}00.xml",
}

# ---------------------------------------------------------------- RV
RV_SERVICE, RV_NETWORK, RV_DAEMON = "7500", ";239.10.21.1", "tcp:7500"
RV_SUBJECTS = [
    # subject, publisher, subscriber
    ("FAB1.PHT.TRK.SUMMARY", "SND", "PRC"),
    ("FAB1.PHT.SCN.RESULT", "SND", "PRC"),
    ("FAB1.PHT.TRK.EVENT", "SND", "PRC"),
    ("FAB1.PHT.SCN.EVENT", "SND", "PRC"),
    ("FAB1.PHT.CTRL.REPROCESS", "UI/PRC", "SND"),
    ("FAB1.PHT.ALARM.COL", "COL", "UI"),
    ("FAB1.PHT.ALARM.PRS", "PRS", "UI"),
    ("FAB1.PHT.ALARM.SND", "SND", "UI"),
    ("FAB1.PHT.ALARM.PRC", "PRC", "UI"),
    ("FAB1.PHT.ALARM.MON", "MON", "UI"),
]
RV_PENDING_MSG_LIMIT = 200  # 수신 큐 한도 (초과 시 slow consumer → DATALOSS)

# ---------------------------------------------------------------- DB
DB_SESSION_LIMIT = 600  # Oracle sessions 파라미터 (가정)
POOL_MIN, POOL_MAX = 2, 4  # 프로세스당 커넥션 풀
LONG_SESSION_MIN = 30
SESSION_WARN_PCT = 85
DB_USER_APP = "PHT_APP"
DB_PASSWORD_EXPIRE_DAYS = 90
DB_MAINTENANCE = "매월 첫째 일요일 02:00~02:10"

# ---------------------------------------------------------------- 리소스 임계값
CPU_WARN_PCT = 80  # 연속 2회 샘플(1분 간격) 초과 시 MON-W-6001
MEM_WARN_PCT = 90
SWAP_WARN_PCT_OF_MEM = 10
LARGE_FILE_BYTES = 1_073_741_824  # 1GB
PROC_MAX_HEAP_MB = 12_288

# ---------------------------------------------------------------- 배치 (TB_BATCH_JOB_HIST, batch_schedule.md)
BATCHES = [
    # job, server, schedule(cron 설명), avg_minutes
    ("AGG_HOURLY", "PHT-PRC-02", "매시 05분", 6),
    ("AGG_DAILY", "PHT-PRC-02", "매일 06:30", 25),
    ("PURGE_TMP", "PHT-PRC-02", "매일 03:00", 3),
    ("RESOURCE_ROLLUP", "PHT-MON-01", "매시 10분", 2),
    ("SPEC_SYNC", "PHT-PRC-01", "매일 05:00", 4),
]

# ---------------------------------------------------------------- 알람 카탈로그
# 각 항목:
#   code, level, module, type, cls(클래스명), method, file(모듈 루트 기준 경로), style(const|literal),
#   const(AlarmCode 상수명, style=const일 때), template(코드 메시지, SLF4J {} 형식), trigger(발생 조건 요약),
#   master: None 이면 미등록. dict 이면 마스터 등록 정보 (name/desc/cause/action/level/owner/notify)
#   tags: 불일치 유형 등 (unregistered / msg_mismatch / level_mismatch / dup_use)
J = "java"
PKG = {
    "COM": ("common", "com/pht/common"),
    "COL": ("collector", "com/pht/col"),
    "PRS": ("parser", "com/pht/prs"),
    "SND": ("sender", "com/pht/snd"),
    "PRC": ("processor", "com/pht/prc"),
    "MON": ("monitor", "com/pht/mon"),
}


def jpath(module: str, sub: str, cls: str) -> str:
    root, pkg = PKG[module]
    return f"sample_system/java/{root}/src/main/java/{pkg}/{sub}/{cls}.java" if sub else \
        f"sample_system/java/{root}/src/main/java/{pkg}/{cls}.java"


def A(code, cls, sub, method, const, template, trigger, master, tags=(), style="const", type_=None):
    module = code.split("-")[0]
    level = code.split("-")[1]
    t = type_ or {"COM": "DB", "MON": "RES"}.get(module, "SYS")
    ui_dir = f"sample_system/csharp/PhotoMonitorUI/{sub}/" if sub else "sample_system/csharp/PhotoMonitorUI/"
    path = jpath(module, sub, cls) if module != "UI" else f"{ui_dir}{cls}.cs"
    return dict(code=code, level=level, module=module, type=t, cls=cls, method=method, file=path,
                style=style, const=const, template=template, trigger=trigger, master=master, tags=list(tags))


def M(name, desc, cause, action, level=None, owner=None, notify="N", use="Y", reg="2025-03-10", upd="2026-02-14"):
    return dict(name=name, desc=desc, cause=cause, action=action, level=level, owner=owner, notify=notify,
                use=use, reg=reg, upd=upd)


ALARMS = [
    # ============================ COM (9xxx) — DB 접속·RV·설정 ============================
    A("COM-F-9001", "DbConnectionPool", "db", "createConnection", "DB_CONNECT_FAILED",
      "DB connect failed: url={}, cause={}",
      "SQLException(ORA-12541/ORA-12170/ORA-03113 등) 발생 시 (인증 오류 제외)",
      M("DB 접속 실패", "애플리케이션이 DB에 접속하지 못함", "리스너 중단, 네트워크 단절, DB 재기동",
        "DB 상태 확인 후 DBA 연락. 회복 후 누락 데이터 재처리 여부 확인", owner="DBA", notify="Y"), type_="DB"),
    A("COM-F-9002", "DbConnectionPool", "db", "createConnection", "DB_AUTH_FAILED",
      "DB authentication failed: user={}, code={}, msg={}",
      "SQLException errorCode in (1017, 28000, 28001) — 인증 실패·계정 잠김·비밀번호 만료",
      M("DB 인증 실패", "DB 계정 인증 실패 또는 계정 잠김", "비밀번호 만료·변경, 반복 실패로 계정 잠김",
        "계정 상태 확인(DBA), 비밀번호 갱신 후 전 서버 설정 반영", owner="DBA", notify="Y"), type_="DB"),
    A("COM-E-9003", "DbConnectionPool", "db", "getConnection", "DB_POOL_TIMEOUT",
      "Connection pool exhausted: active={}, max={}, waited={}ms",
      "풀에서 커넥션 획득 대기가 acquireTimeoutMs를 초과",
      M("커넥션 획득 타임아웃", "커넥션 풀에서 커넥션을 얻지 못함", "풀 크기 부족, 느린 SQL",
        "풀 상태 확인, 필요 시 프로세스 재기동", owner="운영팀"), type_="DB"),
    A("COM-E-9004", "DbConnectionPool", "db", "createConnection", "DB_SESSION_LIMIT",
      "DB session limit exceeded: code={}, msg={}",
      "SQLException errorCode in (18, 20) — 세션·프로세스 한도 초과",
      M("DB 세션 한도 초과", "DB 세션/프로세스 한도 초과로 접속 거부", "동시 접속 과다",
        "DBA와 세션 현황 확인, 풀 설정 점검", owner="DBA", notify="Y"), type_="DB"),
    A("COM-E-9010", "ConfigLoader", "config", "load", "CONFIG_LOAD_FAILED",
      "Config load failed: file={}, cause={}",
      "설정 파일 읽기/파싱 실패 시",
      M("설정 로드 실패", "설정 파일을 읽지 못함", "파일 누락, 형식 오류", "배포 설정 파일 확인"), type_="SYS"),
    A("COM-E-9020", "RvTransportWrapper", "rv", "open", "RV_TRANSPORT_FAILED",
      "RV transport create failed: service={}, network={}, daemon={}, cause={}",
      "RV transport 생성 실패 (daemon 미기동, 설정 오류)",
      M("RV Transport 생성 실패", "RV 연결 실패", "rvd 미기동, service/network 설정 오류",
        "rvd 상태 확인, 설정 확인 후 재기동", owner="인프라팀", notify="Y"), type_="RV"),
    A("COM-W-9021", "RvTransportWrapper", "rv", "onDaemonDisconnect", "RV_DAEMON_RECONNECT",
      "RV daemon disconnected, reconnecting: daemon={}, attempt={}",
      "RV daemon 연결 끊김 감지 후 재연결 시도",
      M("RV daemon 재연결", "RV daemon 연결이 끊겨 재연결함", "rvd 재기동, 네트워크 순단", "재연결 성공 여부 확인"),
      type_="RV"),
    A("COM-W-9030", "AlarmManager", "alarm", "broadcast", None,
      "Alarm broadcast failed: code={}, subject={}, cause={}",
      "알람 RV 브로드캐스트 실패 (DB 저장은 계속)",
      M("알람 브로드캐스트 실패", "알람 이벤트 RV 전송 실패", "RV 연결 문제", "RV 상태 확인"),
      style="literal", type_="RV"),

    # ============================ COL (1xxx) ============================
    A("COL-W-1002", "FtpCollector", "ftp", "download", "COL_FTP_RETRY",
      "FTP download retry: file={}, attempt={}, cause={}",
      "FTP 다운로드 실패 후 재시도 (attempt <= retryCnt)",
      M("FTP 다운로드 재시도", "FTP 다운로드 실패로 재시도", "원천 서버 응답 지연", "재시도 결과 확인")),
    A("COL-E-1003", "FtpCollector", "ftp", "download", "COL_FTP_FAILED",
      "FTP download failed after {} attempts: file={}, cause={}",
      "최초 1회 + 재시도 2회 모두 실패",
      M("FTP 수집 실패", "FTP 파일 수집 실패 (재시도 소진)", "원천 서버 장애, 네트워크 문제",
        "원천 서버 상태 확인 후 수동 재수집", notify="Y")),
    A("COL-W-1005", "FtpCollector", "ftp", "listRemote", "COL_REMOTE_NOT_FOUND",
      "Remote file not found: pattern={}, path={}",
      "파일 패턴과 일치하는 원천 파일이 없음",
      M("원천 파일 없음", "수집 대상 파일이 원천 서버에 없음", "설비 미가동, 파일 생성 지연", "설비 가동 상태 확인")),
    A("COL-E-1010", "FtpCollector", "ftp", "saveLocal", "COL_LOCAL_SAVE_FAILED",
      "Local file save failed: path={}, cause={}",
      "수집 파일 로컬 저장 중 IOException (디스크 공간 부족 등)",
      M("로컬 저장 실패", "수집 파일을 로컬 디스크에 저장하지 못함", "디스크 공간 부족, 권한",
        "디스크 사용량 확인, 정리 후 재수집", notify="Y"), tags=["dup_use"]),
    A("COL-W-1011", "FtpCollector", "ftp", "verifySize", "COL_PARTIAL_DOWNLOAD",
      "Downloaded size mismatch: file={}, remote={}, local={}",
      "다운로드 후 로컬 크기 != 원격 크기 (부분 전송)",
      M("부분 다운로드", "다운로드 파일 크기 불일치", "전송 중 끊김", "재수집")),
    A("COL-W-1020", "FileStabilityChecker", "ftp", "waitStable", "COL_FILE_NOT_STABLE",
      "File not stable within wait: file={}, size1={}, size2={}, waitSec={}",
      "안정화 대기 후에도 파일 크기가 계속 변함 (쓰는 중)",
      M("파일 전송 지연", "원천 서버에서 파일 전송이 지연됨", "네트워크 지연", "전송 완료 후 재수집"),
      tags=["msg_mismatch"]),
    A("COL-W-1021", "FileStabilityChecker", "ftp", "waitStable", None,
      "Stability check skipped: stableWaitSec={}, file={}",
      "STABLE_WAIT_SEC 가 0 이하이면 안정화 확인 없이 바로 수집",
      None, tags=["unregistered"], style="literal"),
    A("COL-W-1102", "HttpEdiCollector", "edi", "request", "COL_EDI_RETRY",
      "EDI request retry: eqp={}, attempt={}, cause={}",
      "EDI HTTP 호출 실패(타임아웃·연결 거부·5xx) 후 재시도",
      M("EDI 재시도", "설비 EDI 호출 재시도", "설비 응답 지연 (일상적으로 발생)", "재시도 후 성공 여부 확인")),
    A("COL-E-1103", "HttpEdiCollector", "edi", "request", "COL_EDI_EXHAUSTED",
      "EDI retry exhausted: eqp={}, attempts={}, lastCause={}",
      "EDI 호출 3회 모두 실패",
      M("EDI 수집 실패", "설비 EDI 호출 재시도 소진", "설비 EDI 서비스 장애", "설비 담당자에게 EDI 서비스 점검 요청",
        notify="Y")),
    A("COL-E-1104", "HttpEdiCollector", "edi", "parseResponse", "COL_EDI_BAD_RESPONSE",
      "EDI invalid response: eqp={}, status={}, body={}",
      "HTTP 200이지만 응답 본문이 JSON 형식이 아님",
      M("EDI 응답 오류", "EDI 응답 형식 오류", "설비 SW 오류", "설비 담당자 확인")),
    A("COL-E-1201", "SshCommandExecutor", "ssh", "execute", "COL_SSH_FAILED",
      "SSH command failed: host={}, cmd={}, exit={}, err={}",
      "SSH 원격 명령 실패 (호스트 키 검증 실패, exit code != 0)",
      M("SSH 명령 실패", "원격 명령 실행 실패", "명령 오류, 권한 문제", "원격 서버 확인", level="W"),
      tags=["level_mismatch"]),
    A("COL-W-1202", "SshCommandExecutor", "ssh", "execute", "COL_SSH_TIMEOUT",
      "SSH command timeout: host={}, cmd={}, timeoutSec={}",
      "원격 명령이 timeoutSec 안에 끝나지 않음",
      M("SSH 명령 타임아웃", "원격 명령 시간 초과", "원격 서버 부하", "원격 서버 부하 확인")),
    A("COL-E-1203", "SshCommandExecutor", "ssh", "connect", "COL_SSH_AUTH_FAILED",
      "SSH authentication failed: host={}, user={}",
      "SSH 인증 실패 (키/비밀번호)",
      M("SSH 인증 실패", "SSH 접속 인증 실패", "계정 비밀번호 만료, 키 변경", "계정 상태 확인", notify="Y")),
    A("COL-E-1010", "SshCommandExecutor", "ssh", "fetchOutput", "COL_LOCAL_SAVE_FAILED",
      "Remote output fetch failed: host={}, path={}, cause={}",
      "(코드 중복 사용) SSH 원격 압축 파일 가져오기 실패 — 원격 임시 디렉터리 부족도 같은 코드로 보고",
      "SAME", tags=["dup_use"]),
    A("COL-W-1301", "CollectScheduler", "", "runCycle", "COL_CYCLE_DELAYED",
      "Collect cycle delayed: if={}, previousRunning={}s",
      "이전 수집 주기가 끝나지 않아 이번 주기를 건너뜀",
      M("수집 주기 지연", "이전 수집이 끝나지 않아 지연", "대용량 파일 수집", "수집 소요 시간 확인")),
    A("COL-E-1302", "WorkerProcessPool", "", "spawn", "COL_WORKER_START_FAILED",
      "Worker process start failed: proc={}, cause={}",
      "워커 프로세스 기동 실패",
      M("워커 기동 실패", "수집 워커 프로세스 기동 실패", "메모리 부족, 설정 오류", "서버 리소스 확인 후 재기동")),
    A("COL-E-1401", "CollectHistoryDao", "dao", "insert", "COL_HIST_SAVE_FAILED",
      "Collect history save failed: if={}, file={}, cause={}",
      "수집 이력 INSERT 실패",
      M("수집 이력 저장 실패", "수집 이력 DB 저장 실패", "DB 오류", "DB 상태 확인")),

    # ============================ PRS (2xxx) ============================
    A("PRS-E-2005", "CsvSummaryParser", "parser", "parseLine", "PRS_FIELD_COUNT_MISMATCH",
      "Field count mismatch: expected={}, actual={}, file={}",
      "fields.length != spec.getFieldCount()",
      M("CSV 필드 수 불일치", "Track Summary CSV 필드 수가 인터페이스 스펙과 다름", "설비 SW 변경, 파일 손상",
        "설비 SW 변경 여부 확인 후 인터페이스 스펙 갱신", notify="Y")),
    A("PRS-E-2006", "CsvSummaryParser", "parser", "toNumber", "PRS_NUMBER_FORMAT",
      "Numeric format error: field={}, value={}, line={}",
      "숫자 필드 변환 실패 (NumberFormatException)",
      M("숫자 형식 오류", "숫자 필드 값 형식 오류", "설비 데이터 이상", "원천 파일 확인")),
    A("PRS-W-2007", "CsvSummaryParser", "parser", "parse", "PRS_EMPTY_FILE",
      "Empty file (header only): file={}, size={}",
      "헤더만 있고 데이터 행이 0건",
      M("빈 파일", "데이터 없이 헤더만 있는 파일", "설비 미가동 구간", "조치 불필요 (반복 시 확인)")),
    A("PRS-E-2010", "ScannerResultXmlParser", "parser", "parse", "PRS_XML_PARSE_ERROR",
      "XML parse error: file={}, size={}, cause={}",
      "SAXParseException (unexpected EOF 등)",
      M("XML 파싱 오류", "Scanner 결과 XML 파싱 실패", "파일 손상", "원천 파일 확인 후 재수집")),
    A("PRS-E-2011", "ScannerResultXmlParser", "parser", "readWafer", "PRS_XML_REQUIRED_MISSING",
      "Required element missing: element={}, file={}",
      "필수 요소(LotId, WaferId, Dose 등) 누락",
      M("필수 요소 누락", "XML 필수 요소 누락", "설비 SW 변경", "인터페이스 스펙 확인")),
    A("PRS-E-2015", "ScannerResultXmlParser", "parser", "checkSchemaVersion", None,
      "Unsupported schema version: file={}, version={}, supported={}",
      "XML schemaVersion 속성이 지원 목록에 없음",
      None, tags=["unregistered"], style="literal"),
    A("PRS-E-2020", "EventLogFixedParser", "parser", "parseRecord", "PRS_RECORD_LENGTH",
      "Record length mismatch: expected={}, actual={}, lineNo={}",
      "고정길이 레코드 길이 불일치",
      M("레코드 길이 오류", "고정길이 이벤트 레코드 길이 불일치", "파일 손상", "원천 파일 확인")),
    A("PRS-W-2021", "EventLogFixedParser", "parser", "parseRecord", "PRS_UNKNOWN_EVENT",
      "Unknown event code: code={}, eqp={}",
      "정의되지 않은 이벤트 코드",
      M("미정의 이벤트", "정의되지 않은 이벤트 코드", "설비 SW 업데이트", "이벤트 코드 정의 갱신")),
    A("PRS-E-2030", "InterfaceSpecLoader", "spec", "load", "PRS_SPEC_NOT_FOUND",
      "Interface spec not found: if={}, version={}",
      "TB_INTERFACE / TB_INTERFACE_FIELD 에 스펙 없음",
      M("인터페이스 스펙 없음", "인터페이스 스펙 미등록", "기준정보 누락", "인터페이스 기준정보 등록")),
    A("PRS-W-2040", "FileSizeGuard", "dispatch", "check", "PRS_LARGE_FILE",
      "Large file: file={}, size={}, threshold={}",
      "파일 크기 > large.file.bytes (경고만, 처리는 계속)",
      M("대용량 파일", "대용량 파일 수신", "Scanner 이벤트 로그", "조치 불필요 (동시 처리 여부 확인)")),
    A("PRS-E-2050", "ParseResultDao", "store", "saveSummary", "PRS_RESULT_SAVE_FAILED",
      "Parse result save failed: lot={}, txid={}, cause={}",
      "파싱 결과 저장 중 SQLException",
      M("파싱 결과 저장 실패", "파싱 결과 DB 저장 실패", "DB 오류", "DB 상태 확인 후 재처리"), tags=["dup_use"]),
    A("PRS-E-2050", "FileAssigner", "dispatch", "assign", "PRS_RESULT_SAVE_FAILED",
      "Assign failed, no available worker: file={}, alive={}",
      "(코드 중복 사용) 처리 가능한 워커가 없어 할당 실패 시에도 같은 코드 사용",
      "SAME", tags=["dup_use"]),
    A("PRS-W-2101", "ParseWorker", "dispatch", "awaitInput", "PRS_INPUT_MISSING",
      "Input file not arrived: if={}, lot={}, waitedMin={}",
      "Lot 진행 이력은 있는데 기대 파일이 waitMin 안에 들어오지 않음",
      M("입력 파일 없음", "파싱 대상 파일 미도착", "수집 실패", "수집 이력 확인")),
    A("PRS-W-2301", "ParseWorker", "dispatch", "run", "PRS_PARSE_DELAYED",
      "Parse delayed: file={}, queueWait={}ms, elapsed={}ms",
      "큐 대기 + 처리 시간이 parse.delay.warn.ms 초과",
      M("파싱 지연", "파싱 처리 지연", "부하 증가", "서버 부하 확인")),
    A("PRS-E-2302", "ParseWorker", "dispatch", "run", "PRS_WORKER_OOM",
      "Parse worker out of memory: file={}, size={}, heapMax={}MB",
      "OutOfMemoryError catch (파일 전체 메모리 적재)",
      M("파싱 메모리 부족", "파싱 중 메모리 부족", "대용량 파일", "프로세스 재기동, 재처리", notify="Y")),

    # ============================ SND (3xxx) ============================
    A("SND-E-3001", "RvPublisher", "", "publish", "SND_PUBLISH_FAILED",
      "RV publish failed: subject={}, seq={}, lot={}, cause={}",
      "transport.send() 예외 (TibrvException)",
      M("RV 발행 실패", "RV 메시지 발행 실패", "RV daemon 문제", "rvd 상태 확인 후 재전송", notify="Y"), type_="RV"),
    A("SND-W-3002", "MessageBuilder", "", "build", "SND_MSG_TOO_LARGE",
      "Message size exceeded, splitting: lot={}, size={}, limit={}",
      "메시지 크기 > rv.max.msg.bytes → 분할 전송",
      M("메시지 크기 초과", "RV 메시지 크기 초과로 분할", "대용량 결과", "조치 불필요"), type_="RV"),
    A("SND-W-3003", "RvPublisher", "", "publish", None,
      "Publish latency high: subject={}, elapsed={}ms",
      "send() 소요 시간이 rv.publish.warn.ms 초과",
      None, tags=["unregistered"], style="literal", type_="RV"),
    A("SND-E-3010", "SequenceGenerator", "", "next", "SND_SEQ_STORE_FAILED",
      "Sequence store update failed: subject={}, cause={}",
      "시퀀스 저장 파일/DB 갱신 실패",
      M("시퀀스 저장 실패", "RV 시퀀스 번호 저장 실패", "디스크/DB 오류", "시퀀스 정합성 확인"), type_="RV"),
    A("SND-E-3020", "MessageBuilder", "", "build", "SND_REQUIRED_FIELD",
      "Required field missing: field={}, txid={}",
      "LOT_ID 또는 TXID 가 비어 있음",
      M("필수 필드 누락", "RV 메시지 필수 필드 누락", "파싱 결과 오류", "파싱 결과 확인")),
    A("SND-W-3105", "ReprocessListener", "", "onRequest", "SND_QUEUE_BACKLOG",
      "Send queue backlog: size={}, limit={}",
      "송신 큐 길이가 send.queue.warn 초과 (재전송 요청 몰림)",
      M("송신 큐 적체", "송신 큐 적체", "재전송 요청 과다", "요청 출처 확인", level="E"), tags=["level_mismatch"], type_="RV"),
    A("SND-E-3106", "ReprocessListener", "", "onRequest", "SND_REPROCESS_NOT_FOUND",
      "Reprocess target not found: lot={}, txid={}",
      "재전송 대상 파싱 결과가 없음",
      M("재전송 대상 없음", "재전송 대상 데이터 없음", "보존 기간 경과", "재수집 필요 여부 확인")),
    A("SND-E-3201", "SendHistoryDao", "", "insert", "SND_HIST_SAVE_FAILED",
      "Send history save failed: subject={}, seq={}, cause={}",
      "송신 이력 INSERT 실패",
      M("송신 이력 저장 실패", "송신 이력 DB 저장 실패", "DB 오류", "DB 상태 확인")),

    # ============================ PRC (4xxx) ============================
    A("PRC-E-4010", "RecipeMapper", "master", "resolve", "PRC_RECIPE_NOT_FOUND",
      "Recipe not found: recipe={}, product={}, layer={}",
      "TB_RECIPE 에 (RECIPE_ID) 없음 또는 USE_YN='N'",
      M("Recipe 미존재", "Recipe 기준정보 없음", "신규 Product 기준정보 미등록", "기준정보 등록 후 재처리", notify="Y"),
      type_="DATA"),
    A("PRC-E-4012", "ReticleValidator", "master", "validate", "PRC_RETICLE_NOT_FOUND",
      "Reticle not found: reticle={}, lot={}",
      "TB_RETICLE 에 Reticle 없음",
      M("Reticle 미존재", "Reticle 기준정보 없음", "신규 Reticle 미등록", "Reticle 등록 요청", level="W"),
      tags=["level_mismatch"], type_="DATA"),
    A("PRC-W-4013", "ReticleValidator", "master", "validate", "PRC_RETICLE_INACTIVE",
      "Reticle not active: reticle={}, status={}",
      "Reticle STATUS != 'ACTIVE'",
      M("Reticle 비활성", "비활성 Reticle 사용", "Reticle 상태 미갱신", "Reticle 상태 확인"), type_="DATA"),
    A("PRC-E-4020", "AggregationBatch", "batch", "run", "PRC_BATCH_FAILED",
      "Aggregation batch failed: job={}, cause={}",
      "집계 배치 예외 종료",
      M("집계 배치 실패", "집계 배치 실패", "DB 오류", "배치 재실행")),
    A("PRC-E-4021", "ProcessHistoryDao", "store", "saveResult", "PRC_LOCK_TIMEOUT",
      "Lock timeout: table={}, lot={}, waited={}ms, code={}",
      "SQLException errorCode in (54, 30006) — Lock 대기 초과",
      M("Lock timeout", "DB Lock 대기 시간 초과", "동시 처리 경합", "재처리"), type_="DB"),
    A("PRC-E-4030", "RvResultListener", "rv", "onMsg", "PRC_SEQ_GAP",
      "RV sequence gap: subject={}, expected={}, actual={}",
      "seq != lastSeq + 1 (중간 메시지 유실)",
      M("RV 시퀀스 누락", "RV 수신 시퀀스 누락", "RV 메시지 유실", "누락 seq 확인 후 재전송 요청", notify="Y"), type_="RV"),
    A("PRC-W-4031", "RvResultListener", "rv", "onMsg", "PRC_SEQ_DUPLICATE",
      "Duplicate sequence received: subject={}, seq={}",
      "seq <= lastSeq (재전송·중복 수신)",
      M("RV 중복 수신", "이미 받은 시퀀스 수신", "재전송", "조치 불필요"), type_="RV"),
    A("PRC-W-4032", "RvResultListener", "rv", "onAdvisory", "PRC_RV_ADVISORY",
      "RV advisory received: name={}, detail={}",
      "RV advisory(DATALOSS, SLOWCONSUMER) 수신",
      M("RV Advisory", "RV advisory 수신", "수신 지연·유실", "advisory 종류 확인"), type_="RV"),
    A("PRC-W-4040", "LithoCellMatcher", "master", "match", "PRC_CELL_WAFER_MISMATCH",
      "Cell wafer count mismatch: lot={}, track={}, scanner={}",
      "같은 Lot 의 Track Summary wafer 수 != Scanner Result wafer 수",
      M("Track/Scanner 처리 순서 오류", "Track과 Scanner 처리 순서가 맞지 않음", "설비 처리 순서 오류", "설비 담당 확인"),
      tags=["msg_mismatch"], type_="DATA"),
    A("PRC-E-4041", "LithoCellMatcher", "master", "match", "PRC_CELL_NOT_FOUND",
      "Litho cell not found: eqp={}",
      "설비의 CELL_ID 가 없음",
      M("Cell 미정의", "설비의 Litho Cell 정보 없음", "기준정보 누락", "설비 기준정보 확인"), type_="DATA"),
    A("PRC-E-4055", "SpecJudge", "judge", "judge", None,
      "Judge value null: lot={}, wafer={}, param={}",
      "판정 대상 값이 null",
      None, tags=["unregistered"], style="literal", type_="DATA"),
    A("PRC-W-4105", "RvResultListener", "rv", "checkIdle", "PRC_NO_MESSAGE",
      "No message received: subject={}, idleMin={}, lot={}",
      "subject 별 마지막 수신 후 rv.idle.warn.min 경과 (lot 단위 기대 메시지 미수신 포함)",
      M("수신 없음", "일정 시간 RV 메시지 미수신", "송신 측 장애", "송신 측(SND) 확인"), type_="RV"),
    A("PRC-W-4201", "SpecJudge", "judge", "judge", "PRC_SPEC_OUT",
      "Spec out: lot={}, wafer={}, param={}, value={}, lsl={}, usl={}",
      "value < LSL 또는 value > USL",
      M("Spec Out", "공정 파라미터 Spec 이탈", "설비 이상", "설비 담당자 통보"), type_="DATA"),
    A("PRC-E-4202", "SpecJudge", "judge", "loadSpec", "PRC_SPEC_NOT_DEFINED",
      "Spec not defined: recipe={}, param={}",
      "TB_RECIPE_SPEC 에 판정 기준 없음",
      M("Spec 미정의", "판정 Spec 미정의", "기준정보 누락", "Spec 등록"), type_="DATA"),
    A("PRC-E-4250", "ProcessHistoryDao", "store", "insertHistory", "PRC_HIST_SAVE_FAILED",
      "Process history save failed: lot={}, job={}, cause={}",
      "처리 이력 INSERT 실패",
      M("처리 이력 저장 실패", "처리 이력 DB 저장 실패", "DB 오류", "DB 상태 확인")),
    A("PRC-W-4301", "PrcApiServer", "api", "stop", "PRC_API_STOPPING",
      "API server stopping: reason={}",
      "API 서버 종료(재기동 포함)",
      M("API 서버 종료", "UI용 API 서버 종료", "배포·재기동", "재기동 완료 확인")),

    # ============================ MON (6xxx) ============================
    A("MON-W-6001", "ThresholdChecker", "", "checkCpu", "MON_CPU_HIGH",
      "CPU usage high: server={}, cpu={}%, threshold={}%",
      "CPU 사용률이 cpu.warn.pct 를 연속 2회 샘플 초과",
      M("CPU 사용률 초과", "CPU 사용률 임계 초과", "일시적 부하", "부하 원인 프로세스 확인")),
    A("MON-W-6002", "ThresholdChecker", "", "checkSwap", "MON_SWAP_HIGH",
      "Swap usage high: server={}, swapUsed={}MB ({}% of mem), threshold={}%",
      "swap 사용량이 메모리의 swap.warn.pct 초과",
      M("메모리 사용률 초과", "메모리 사용률이 높음", "메모리 부족", "프로세스별 메모리 확인"),
      tags=["msg_mismatch"]),
    A("MON-W-6003", "ThresholdChecker", "", "checkMemory", "MON_MEM_HIGH",
      "Memory usage high: server={}, mem={}%, threshold={}%",
      "메모리 사용률 > mem.warn.pct",
      M("메모리 사용률 경고", "메모리 사용률 임계 초과", "대용량 처리", "프로세스별 메모리 확인")),
    A("MON-E-6010", "ProcessWatcher", "", "onExit", "MON_PROC_ABNORMAL_EXIT",
      "Process terminated abnormally: proc={}, exit={}, reason={}, curLot={}, curFile={}",
      "워커 프로세스 비정상 종료 (exit != 0, OOM 포함)",
      M("프로세스 비정상 종료", "워커 프로세스 비정상 종료", "OOM, 예외", "재기동 확인 후 처리 중 Lot 재처리", notify="Y")),
    A("MON-W-6011", "ProcessWatcher", "", "onRestart", "MON_PROC_RESTARTED",
      "Process restarted: proc={}, downSec={}",
      "워커 프로세스 자동 재기동",
      M("프로세스 재기동", "워커 프로세스 재기동", "비정상 종료 후 자동 재기동", "직전 종료 원인 확인")),
    A("MON-W-6012", "ProcessWatcher", "", "checkHeartbeat", "MON_PROC_HANG",
      "Process heartbeat missing: proc={}, lastBeatSec={}",
      "heartbeat 가 hang.sec 동안 없음",
      M("프로세스 응답 없음", "워커 프로세스 hang 의심", "교착, 무한 대기", "thread dump 확보 후 재기동")),
    A("MON-W-6020", "DbSessionMonitor", "", "checkLongSessions", "MON_DB_LONG_SESSION",
      "Long DB session: sid={}, client={}/{}, module={}, status={}, lastCallSec={}, sql={}",
      "(ACTIVE 이고 LAST_CALL_ET >= long.session.min*60) 또는 (INACTIVE 인데 열린 트랜잭션이 있고 LAST_CALL_ET >= long.session.min*60). 트랜잭션 없는 유휴 풀 커넥션은 정상",
      M("장기 세션", "DB 장기 세션 감지", "커밋 없는 트랜잭션, 커넥션 미반환", "DBA와 세션 확인", owner="DBA"), type_="DB"),
    A("MON-E-6021", "DbSessionMonitor", "", "checkBlocking", "MON_DB_BLOCKING",
      "Blocking session: blocker={}, client={}/{}, waiters={}, txStart={}",
      "BLOCKING_SESSION 이 있는 세션 존재",
      M("Blocking 세션", "다른 세션을 막는 세션 감지", "장기 트랜잭션 Lock", "DBA와 협의", owner="DBA", notify="Y"),
      type_="DB"),
    A("MON-W-6022", "DbSessionMonitor", "", "checkSessionCount", "MON_DB_SESSION_COUNT",
      "DB session count high: total={}, limit={}, pct={}%",
      "전체 세션 수 > 한도 × session.warn.pct",
      M("세션 수 과다", "DB 세션 수 임계 초과", "풀 설정 변경, 누수", "모듈별 세션 수 확인", owner="DBA"), type_="DB"),
    A("MON-W-6030", "ProcessWatcher", "", "checkGc", None,
      "Long GC pause: proc={}, pauseMs={}, heapUsed={}MB",
      "GC pause 가 gc.pause.warn.ms 초과",
      None, tags=["unregistered"], style="literal"),

    # ============================ UI (5xxx, C#) ============================
    A("UI-E-5001", "ApiClient", "Services", "SendAsync", None,
      "API server connection failed: host={host}, timeout={timeoutMs}ms",
      "HttpRequestException / TaskCanceledException (타임아웃)",
      M("API 서버 연결 실패", "UI가 API 서버에 연결하지 못함", "API 서버 중단", "API 서버 상태 확인"), style="literal"),
    A("UI-W-5002", "ApiClient", "Services", "SendAsync", None,
      "API response slow: path={path}, elapsed={elapsedMs}ms",
      "응답 시간 > SlowResponseMs",
      M("API 응답 지연", "API 응답 지연", "서버 부하", "조치 불필요"), style="literal"),
    A("UI-E-5003", "ReprocessService", "Services", "RequestAsync", None,
      "Reprocess request failed: lot={lotId}, status={status}",
      "재처리 요청 API 실패",
      M("재처리 요청 실패", "재처리 요청 실패", "API 오류", "다시 요청"), style="literal"),
    A("UI-W-5004", "AlarmListViewModel", "ViewModels", "RefreshAsync", None,
      "Alarm list refresh failed: {message}",
      "알람 목록 갱신 실패",
      M("알람 목록 갱신 실패", "알람 목록 조회 실패", "API 오류", "새로 고침"), style="literal"),
    A("UI-E-5010", "App", "", "OnDispatcherUnhandledException", None,
      "Unhandled exception: {type}: {message}",
      "처리되지 않은 예외",
      M("UI 예외", "처리되지 않은 UI 예외", "프로그램 오류", "로그 확인"), style="literal"),
]

# 마스터에만 있고 코드에서 삭제된 알람 (Dead)
DEAD_ALARMS = [
    ("COL-E-1004", "E", "COL", "SYS", M("FTP Passive 모드 오류", "FTP passive 모드 연결 실패", "방화벽", "FTP 모드 설정 확인",
                                       reg="2023-05-02", upd="2023-05-02")),
    ("PRS-W-2008", "W", "PRS", "DATA", M("구버전 CSV 헤더", "CSV v1 헤더 감지", "구버전 설비 SW", "설비 SW 업데이트",
                                        reg="2023-08-21", upd="2024-01-09")),
    ("PRC-W-4110", "W", "PRC", "RV", M("수신 heartbeat 없음", "구 리스너 heartbeat 미수신", "리스너 중단", "리스너 재기동",
                                       reg="2023-02-14", upd="2023-02-14")),
    ("SND-E-3050", "E", "SND", "SYS", M("JMS 브리지 오류", "레거시 JMS 브리지 전송 실패", "브리지 서버 장애", "브리지 서버 확인",
                                        reg="2022-11-30", upd="2024-06-18", use="N")),
]

# ---------------------------------------------------------------- 일반 로그 템플릿 (코드에 그대로 존재해야 함)
# key: (cls, level, template)
LOGS = {
    # COM
    "pool.status": ("DbConnectionPool", "INFO", "Pool status: active={}, idle={}, waiting={}, max={}"),
    "pool.wait": ("DbConnectionPool", "WARN", "Connection acquire waiting: waited={}ms, active={}/{}"),
    "pool.reconnect": ("DbConnectionPool", "INFO", "DB reconnected: url={}, elapsed={}ms"),
    "rv.created": ("RvTransportWrapper", "INFO", "RV transport created: service={}, network={}, daemon={}"),
    "rv.advisory": ("RvTransportWrapper", "WARN", "RV advisory: {} {}"),
    "jvm.gc": ("JvmStatsReporter", "WARN", "GC pause {}ms ({}) heapUsed={}MB/{}MB"),
    "jvm.stats": ("JvmStatsReporter", "INFO", "JVM stats: heapUsed={}MB/{}MB, threads={}, gcCount={}"),
    # COL
    "col.cycle": ("CollectScheduler", "INFO", "Collect cycle start: if={}, method={}"),
    "ftp.start": ("FtpCollector", "INFO", "FTP download start: if={}, file={}, remoteSize={}"),
    "ftp.done": ("FtpCollector", "INFO", "FTP download done: file={}, size={}, elapsed={}ms, attempt={}"),
    "ftp.error": ("FtpCollector", "WARN", "FTP error: file={}, attempt={}, reply={}"),
    "stable.ok": ("FileStabilityChecker", "INFO", "File stable: file={}, size={}, waited={}s"),
    "edi.req": ("HttpEdiCollector", "INFO", "EDI request: eqp={}, lot={}, attempt={}"),
    "edi.resp": ("HttpEdiCollector", "INFO", "EDI response: eqp={}, status={}, bytes={}, elapsed={}ms, attempt={}"),
    "edi.error": ("HttpEdiCollector", "WARN", "EDI call error: eqp={}, attempt={}, cause={}"),
    "ssh.exec": ("SshCommandExecutor", "INFO", "SSH exec: host={}, cmd={}"),
    "ssh.done": ("SshCommandExecutor", "INFO", "SSH exec done: host={}, exit={}, elapsed={}ms"),
    # PRS
    "prs.assign": ("FileAssigner", "INFO", "Assigned: file={}, size={}, proc={}"),
    "prs.start": ("ParseWorker", "INFO", "Parse start: file={}, size={}, txid={}, queueWait={}ms"),
    "prs.done": ("ParseWorker", "INFO", "Parse done: file={}, total={}, success={}, fail={}, elapsed={}ms, peakMem={}MB"),
    "prs.load": ("ParseWorker", "INFO", "Loading whole file into memory: file={}, size={}"),
    # SND
    "snd.pub": ("RvPublisher", "INFO", "Published: subject={}, seq={}, lot={}, txid={}, size={}"),
    "snd.reproc": ("ReprocessListener", "INFO", "Reprocess request: lot={}, requester={}, scope={}"),
    "snd.queue": ("ReprocessListener", "INFO", "Send queue size={}"),
    # PRC
    "prc.done": ("RvResultListener", "INFO", "Processed: subject={}, seq={}, lot={}, elapsed={}ms"),
    "prs.reject": ("ScannerResultXmlParser", "INFO", "Wafer rejected by scanner, skipped: lot={}, wafer={}, reason={}"),
    "alarm.suppressed": ("AlarmManager", "DEBUG", "Alarm suppressed (dedup): code={}, last={}s ago"),
    "prc.batch.start": ("AggregationBatch", "INFO", "Aggregation batch start: job={}, from={}, to={}"),
    "prc.batch.end": ("AggregationBatch", "INFO", "Aggregation batch end: job={}, rows={}, elapsed={}ms"),
    "prc.batch.commit": ("AggregationBatch", "INFO", "Aggregation batch commit: job={}, rows={}"),
    "prc.api.start": ("PrcApiServer", "INFO", "API server started: port={}"),
    "prc.judge.oos": ("SpecJudge", "INFO", "Judge summary: lot={}, params={}, oos={}"),
    # MON
    "mon.sample": ("ResourceMonitor", "INFO", "Resource sample: cpu={}%, mem={}%, swapUsed={}MB, load={}, busyProc={}"),
    "mon.proc": ("ProcessWatcher", "INFO", "Process event: proc={}, event={}, heapUsed={}MB, curLot={}, curFile={}"),
    "mon.sess": ("DbSessionMonitor", "INFO", "Session snapshot: total={}, active={}, inactive={}, long={}, blocking={}"),
}

# ---------------------------------------------------------------- 설정 키 (application-{module}.properties)
CONFIG_KEYS = {
    "common": {
        "db.url": "jdbc:oracle:thin:@//phtdb-scan.fab1.local:1521/PHTOPS",
        "db.user": "PHT_APP",
        "db.password": "${PHT_DB_PASSWORD}",
        "db.connect.timeout.ms": "5000",
        "db.pool.min": str(POOL_MIN),
        "db.pool.max": str(POOL_MAX),
        "db.pool.acquire.timeout.ms": "30000",
        "db.pool.reconnect.interval.ms": "10000",
        "rv.service": RV_SERVICE,
        "rv.network": RV_NETWORK,
        "rv.daemon": RV_DAEMON,
        "rv.pending.msg.limit": str(RV_PENDING_MSG_LIMIT),
        "alarm.subject.prefix": "FAB1.PHT.ALARM",
        "alarm.dedup.sec": "300",  # 같은 프로세스·같은 코드 알람은 5분 안에 다시 나면 생략
        "process.count": "16",
        "process.max.heap.mb": str(PROC_MAX_HEAP_MB),
    },
    "col": {
        "collect.retry.count": "2",
        "collect.retry.backoff.ms": "3000",
        "ftp.timeout.sec": "120",
        "ftp.large.timeout.sec": "600",
        "ftp.passive": "true",
        "file.stable.wait.sec": "30",
        "edi.timeout.sec": "10",
        "edi.endpoint.template": "http://{eqpHost}:8081/edi/v1/lots/{lotId}/params",
        "ssh.timeout.sec": "300",
        "ssh.user": "phtcol",
        "ssh.cmd.trk.event": "/opt/eqp/bin/export_evt.sh --hour {hour}",
        "local.store.path": "/data/pht/collect",
    },
    "prs": {
        "large.file.bytes": str(LARGE_FILE_BYTES),
        "parse.delay.warn.ms": "300000",
        "input.wait.min": "30",
        "assign.strategy": "ROUND_ROBIN",
        "schema.supported.scn": "4.1,4.2,4.3",  # 4.3 은 2026-12-03 추가 (S13)
    },
    "snd": {
        "rv.max.msg.bytes": "8388608",
        "rv.publish.warn.ms": "2000",
        "send.queue.warn": "5000",
        "seq.store.path": "/data/pht/snd/seq",
    },
    "prc": {
        "rv.idle.warn.min": "20",
        "prc.role": "PRIMARY",  # PHT-PRC-01=PRIMARY(수신+처리), PHT-PRC-02=STANDBY(수신 이력·seq 검사만, 배치 실행). TB_CONFIG 서버별 값
        "agg.batch.server": "PHT-PRC-02",
        "agg.batch.commit.rows": "0",  # 0 = 끝에서 한 번 커밋 (S25 결함 패턴)
        "lock.wait.timeout.sec": "60",
        "api.port": "8090",
    },
    "mon": {
        "sample.interval.sec": "60",
        "cpu.warn.pct": str(CPU_WARN_PCT),
        "cpu.warn.consecutive": "2",
        "realarm.min": "30",  # 같은 서버·같은 리소스 알람 재발생 간격
        "mem.warn.pct": str(MEM_WARN_PCT),
        "swap.warn.pct": str(SWAP_WARN_PCT_OF_MEM),
        "hang.sec": "300",
        "gc.pause.warn.ms": "5000",
        "db.session.interval.sec": "300",
        "long.session.min": str(LONG_SESSION_MIN),
        "session.warn.pct": str(SESSION_WARN_PCT),
        "db.session.limit": str(DB_SESSION_LIMIT),
    },
}


def alarm_by_code(code: str) -> dict:
    return next(a for a in ALARMS if a["code"] == code)
