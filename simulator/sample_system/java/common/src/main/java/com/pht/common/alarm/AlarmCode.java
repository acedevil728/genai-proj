package com.pht.common.alarm;

/**
 * 알람 코드 상수.
 * <p>
 * 형식: {모듈}-{레벨}-{번호} (레벨 F/E/W/I). 번호 대역은 COL 1xxx, PRS 2xxx, SND 3xxx, PRC 4xxx, MON 6xxx, COM 9xxx.
 * 알람 마스터(TB_ALARM_MASTER)와 별도로 관리되므로 신규 코드 추가 시 마스터 등록 여부를 함께 확인할 것.
 * 일부 알람은 호출부에서 문자열 리터럴로 직접 발생시킨다.
 */
public final class AlarmCode {

    private AlarmCode() {
    }

    // ===== COM (9xxx) — DB 접속 · RV · 설정 =====
    /** DB 접속 실패 */
    public static final String DB_CONNECT_FAILED = "COM-F-9001";
    /** DB 인증 실패 */
    public static final String DB_AUTH_FAILED = "COM-F-9002";
    /** 커넥션 획득 타임아웃 */
    public static final String DB_POOL_TIMEOUT = "COM-E-9003";
    /** DB 세션 한도 초과 */
    public static final String DB_SESSION_LIMIT = "COM-E-9004";
    /** 설정 로드 실패 */
    public static final String CONFIG_LOAD_FAILED = "COM-E-9010";
    /** RV Transport 생성 실패 */
    public static final String RV_TRANSPORT_FAILED = "COM-E-9020";
    /** RV daemon 재연결 */
    public static final String RV_DAEMON_RECONNECT = "COM-W-9021";

    // ===== COL (1xxx) — 파일 수집 =====
    /** FTP 다운로드 재시도 */
    public static final String COL_FTP_RETRY = "COL-W-1002";
    /** FTP 수집 실패 */
    public static final String COL_FTP_FAILED = "COL-E-1003";
    /** 원천 파일 없음 */
    public static final String COL_REMOTE_NOT_FOUND = "COL-W-1005";
    /** 로컬 저장 실패 */
    public static final String COL_LOCAL_SAVE_FAILED = "COL-E-1010";
    /** 부분 다운로드 */
    public static final String COL_PARTIAL_DOWNLOAD = "COL-W-1011";
    /** 파일 전송 지연 */
    public static final String COL_FILE_NOT_STABLE = "COL-W-1020";
    /** EDI 재시도 */
    public static final String COL_EDI_RETRY = "COL-W-1102";
    /** EDI 수집 실패 */
    public static final String COL_EDI_EXHAUSTED = "COL-E-1103";
    /** EDI 응답 오류 */
    public static final String COL_EDI_BAD_RESPONSE = "COL-E-1104";
    /** SSH 명령 실패 */
    public static final String COL_SSH_FAILED = "COL-E-1201";
    /** SSH 명령 타임아웃 */
    public static final String COL_SSH_TIMEOUT = "COL-W-1202";
    /** SSH 인증 실패 */
    public static final String COL_SSH_AUTH_FAILED = "COL-E-1203";
    /** 수집 주기 지연 */
    public static final String COL_CYCLE_DELAYED = "COL-W-1301";
    /** 워커 기동 실패 */
    public static final String COL_WORKER_START_FAILED = "COL-E-1302";
    /** 수집 이력 저장 실패 */
    public static final String COL_HIST_SAVE_FAILED = "COL-E-1401";

    // ===== PRS (2xxx) — 파싱 =====
    /** CSV 필드 수 불일치 */
    public static final String PRS_FIELD_COUNT_MISMATCH = "PRS-E-2005";
    /** 숫자 형식 오류 */
    public static final String PRS_NUMBER_FORMAT = "PRS-E-2006";
    /** 빈 파일 */
    public static final String PRS_EMPTY_FILE = "PRS-W-2007";
    /** XML 파싱 오류 */
    public static final String PRS_XML_PARSE_ERROR = "PRS-E-2010";
    /** 필수 요소 누락 */
    public static final String PRS_XML_REQUIRED_MISSING = "PRS-E-2011";
    /** 레코드 길이 오류 */
    public static final String PRS_RECORD_LENGTH = "PRS-E-2020";
    /** 미정의 이벤트 */
    public static final String PRS_UNKNOWN_EVENT = "PRS-W-2021";
    /** 인터페이스 스펙 없음 */
    public static final String PRS_SPEC_NOT_FOUND = "PRS-E-2030";
    /** 대용량 파일 */
    public static final String PRS_LARGE_FILE = "PRS-W-2040";
    /** 파싱 결과 저장 실패 */
    public static final String PRS_RESULT_SAVE_FAILED = "PRS-E-2050";
    /** 입력 파일 없음 */
    public static final String PRS_INPUT_MISSING = "PRS-W-2101";
    /** 파싱 지연 */
    public static final String PRS_PARSE_DELAYED = "PRS-W-2301";
    /** 파싱 메모리 부족 */
    public static final String PRS_WORKER_OOM = "PRS-E-2302";

    // ===== SND (3xxx) — RV 발행 =====
    /** RV 발행 실패 */
    public static final String SND_PUBLISH_FAILED = "SND-E-3001";
    /** 메시지 크기 초과 */
    public static final String SND_MSG_TOO_LARGE = "SND-W-3002";
    /** 시퀀스 저장 실패 */
    public static final String SND_SEQ_STORE_FAILED = "SND-E-3010";
    /** 필수 필드 누락 */
    public static final String SND_REQUIRED_FIELD = "SND-E-3020";
    /** 송신 큐 적체 */
    public static final String SND_QUEUE_BACKLOG = "SND-W-3105";
    /** 재전송 대상 없음 */
    public static final String SND_REPROCESS_NOT_FOUND = "SND-E-3106";
    /** 송신 이력 저장 실패 */
    public static final String SND_HIST_SAVE_FAILED = "SND-E-3201";

    // ===== PRC (4xxx) — 수신 · 기준정보 · 판정 =====
    /** Recipe 미존재 */
    public static final String PRC_RECIPE_NOT_FOUND = "PRC-E-4010";
    /** Reticle 미존재 */
    public static final String PRC_RETICLE_NOT_FOUND = "PRC-E-4012";
    /** Reticle 비활성 */
    public static final String PRC_RETICLE_INACTIVE = "PRC-W-4013";
    /** 집계 배치 실패 */
    public static final String PRC_BATCH_FAILED = "PRC-E-4020";
    /** Lock timeout */
    public static final String PRC_LOCK_TIMEOUT = "PRC-E-4021";
    /** RV 시퀀스 누락 */
    public static final String PRC_SEQ_GAP = "PRC-E-4030";
    /** RV 중복 수신 */
    public static final String PRC_SEQ_DUPLICATE = "PRC-W-4031";
    /** RV Advisory */
    public static final String PRC_RV_ADVISORY = "PRC-W-4032";
    /** Track/Scanner 처리 순서 오류 */
    public static final String PRC_CELL_WAFER_MISMATCH = "PRC-W-4040";
    /** Cell 미정의 */
    public static final String PRC_CELL_NOT_FOUND = "PRC-E-4041";
    /** 수신 없음 */
    public static final String PRC_NO_MESSAGE = "PRC-W-4105";
    /** Spec Out */
    public static final String PRC_SPEC_OUT = "PRC-W-4201";
    /** Spec 미정의 */
    public static final String PRC_SPEC_NOT_DEFINED = "PRC-E-4202";
    /** 처리 이력 저장 실패 */
    public static final String PRC_HIST_SAVE_FAILED = "PRC-E-4250";
    /** API 서버 종료 */
    public static final String PRC_API_STOPPING = "PRC-W-4301";

    // ===== MON (6xxx) — 리소스 · 프로세스 · DB 세션 =====
    /** CPU 사용률 초과 */
    public static final String MON_CPU_HIGH = "MON-W-6001";
    /** 메모리 사용률 초과 */
    public static final String MON_SWAP_HIGH = "MON-W-6002";
    /** 메모리 사용률 경고 */
    public static final String MON_MEM_HIGH = "MON-W-6003";
    /** 프로세스 비정상 종료 */
    public static final String MON_PROC_ABNORMAL_EXIT = "MON-E-6010";
    /** 프로세스 재기동 */
    public static final String MON_PROC_RESTARTED = "MON-W-6011";
    /** 프로세스 응답 없음 */
    public static final String MON_PROC_HANG = "MON-W-6012";
    /** 장기 세션 */
    public static final String MON_DB_LONG_SESSION = "MON-W-6020";
    /** Blocking 세션 */
    public static final String MON_DB_BLOCKING = "MON-E-6021";
    /** 세션 수 과다 */
    public static final String MON_DB_SESSION_COUNT = "MON-W-6022";
}
