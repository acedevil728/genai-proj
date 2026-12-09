package com.pht.col.dao;

/**
 * 파일 수집 이력 1건 (TB_FILE_COLLECT_HIST).
 *
 * @param ifId          인터페이스 ID
 * @param lotId         Lot ID (파일명에서 알 수 있는 경우만, Summary/Event 파일은 null)
 * @param txId          수집 시 발급한 TXID (이후 PRS/SND/PRC 로 전파)
 * @param collectMethod FTP / HTTP / SSH
 * @param fileName      파일명
 * @param fileSize      파일 크기 (Byte, 실패 시 원격 크기 또는 -1)
 * @param attemptCnt    시도 횟수 (1~3)
 * @param elapsedMs     전체 소요 시간
 * @param result        SUCCESS / FAIL / SKIP
 * @param errMsg        실패 사유
 */
public record CollectHistory(String ifId, String lotId, String txId, String collectMethod, String fileName,
                             long fileSize, int attemptCnt, long elapsedMs, String result, String errMsg) {

    public static final String SUCCESS = "SUCCESS";
    public static final String FAIL = "FAIL";
    public static final String SKIP = "SKIP";

    public static CollectHistory success(String ifId, String lotId, String txId, String method, String fileName,
                                         long fileSize, int attemptCnt, long elapsedMs) {
        return new CollectHistory(ifId, lotId, txId, method, fileName, fileSize, attemptCnt, elapsedMs, SUCCESS, null);
    }

    public static CollectHistory fail(String ifId, String lotId, String txId, String method, String fileName,
                                      long fileSize, int attemptCnt, long elapsedMs, String errMsg) {
        return new CollectHistory(ifId, lotId, txId, method, fileName, fileSize, attemptCnt, elapsedMs, FAIL, errMsg);
    }
}
