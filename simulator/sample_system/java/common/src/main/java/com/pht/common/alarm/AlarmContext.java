package com.pht.common.alarm;

import com.pht.common.config.ConfigLoader;

/**
 * 알람 발생 시점의 상관 키 묶음.
 * <p>
 * Lot ID 가 주 상관 키이고, 설비·Wafer·TXID·파일명/크기는 보조 키다.
 * 서버·프로세스 ID 는 기본적으로 현재 프로세스 값(SERVER_ID / PROC_ID)을 쓰며,
 * 모니터처럼 다른 프로세스에 대한 알람을 낼 때만 server()/proc() 로 바꾼다.
 *
 * <pre>
 * AlarmContext.of(txId).eqp(eqpId).lot(lotId).wafer(waferId).file(fileName, fileSize)
 * </pre>
 */
public final class AlarmContext {

    private final String txId;
    private String eqpId;
    private String lotId;
    private String waferId;
    private String fileName;
    private long fileSize = -1L;
    private String serverId;
    private String procId;

    private AlarmContext(String txId) {
        this.txId = txId;
        this.serverId = ConfigLoader.getServerId();
        this.procId = ConfigLoader.getProcId();
    }

    /** TXID 를 기준으로 컨텍스트 생성 (TXID 가 없는 경우 null 허용) */
    public static AlarmContext of(String txId) {
        return new AlarmContext(txId);
    }

    /** 상관 키가 없는 시스템성 알람용 */
    public static AlarmContext none() {
        return new AlarmContext(null);
    }

    public AlarmContext eqp(String eqpId) {
        this.eqpId = eqpId;
        return this;
    }

    public AlarmContext lot(String lotId) {
        this.lotId = lotId;
        return this;
    }

    public AlarmContext wafer(String waferId) {
        this.waferId = waferId;
        return this;
    }

    public AlarmContext file(String fileName, long fileSize) {
        this.fileName = fileName;
        this.fileSize = fileSize;
        return this;
    }

    /** 알람 대상 서버 (기본: 현재 서버) */
    public AlarmContext server(String serverId) {
        this.serverId = serverId;
        return this;
    }

    /** 알람 대상 프로세스 (기본: 현재 프로세스) */
    public AlarmContext proc(String procId) {
        this.procId = procId;
        return this;
    }

    public String getTxId() {
        return txId;
    }

    public String getEqpId() {
        return eqpId;
    }

    public String getLotId() {
        return lotId;
    }

    public String getWaferId() {
        return waferId;
    }

    public String getFileName() {
        return fileName;
    }

    public long getFileSize() {
        return fileSize;
    }

    public String getServerId() {
        return serverId;
    }

    public String getProcId() {
        return procId;
    }

    @Override
    public String toString() {
        return "AlarmContext[txid=" + txId + ", lot=" + lotId + ", eqp=" + eqpId + ", wafer=" + waferId
                + ", file=" + fileName + ", size=" + fileSize + ", server=" + serverId + ", proc=" + procId + "]";
    }
}
