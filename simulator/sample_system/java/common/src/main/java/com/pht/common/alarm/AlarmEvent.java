package com.pht.common.alarm;

import java.time.OffsetDateTime;
import java.time.format.DateTimeFormatter;

/**
 * 알람 이벤트 DTO.
 * <p>
 * TB_ALARM_HIST 저장과 RV(FAB1.PHT.ALARM.{MODULE}) 브로드캐스트에 같은 내용을 사용한다.
 * 필드 구성은 알람 이벤트 양식(alarm_id, alarm_code, level, module, server, process, occur_time,
 * lot_id, eqp_id, wafer_id, txid, message)을 따른다.
 */
public class AlarmEvent {

    public static final DateTimeFormatter OCCUR_TIME_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSSXXX");

    private String alarmId;
    private String alarmCode;
    private String level;
    private String module;
    private String serverId;
    private String procId;
    private OffsetDateTime occurTime;
    private String lotId;
    private String eqpId;
    private String waferId;
    private String txId;
    private String fileName;
    private long fileSize = -1L;
    private String message;

    /** 저장/브로드캐스트 재귀 방지용 내부 플래그 (DB 장애 중 발생한 알람 등) */
    private transient boolean skipPersist;
    private transient boolean skipBroadcast;

    public static AlarmEvent from(String code, AlarmContext ctx, String message) {
        AlarmEvent e = new AlarmEvent();
        String[] parts = code.split("-");
        e.alarmCode = code;
        e.module = parts.length > 0 ? parts[0] : "UNK";
        e.level = parts.length > 1 ? parts[1] : "E";
        e.serverId = ctx.getServerId();
        e.procId = ctx.getProcId();
        e.occurTime = OffsetDateTime.now();
        e.lotId = ctx.getLotId();
        e.eqpId = ctx.getEqpId();
        e.waferId = ctx.getWaferId();
        e.txId = ctx.getTxId();
        e.fileName = ctx.getFileName();
        e.fileSize = ctx.getFileSize();
        e.message = message;
        return e;
    }

    public String getAlarmId() { return alarmId; }
    public void setAlarmId(String alarmId) { this.alarmId = alarmId; }
    public String getAlarmCode() { return alarmCode; }
    public String getLevel() { return level; }
    public String getModule() { return module; }
    public String getServerId() { return serverId; }
    public String getProcId() { return procId; }
    public OffsetDateTime getOccurTime() { return occurTime; }
    public String getLotId() { return lotId; }
    public String getEqpId() { return eqpId; }
    public String getWaferId() { return waferId; }
    public String getTxId() { return txId; }
    public String getFileName() { return fileName; }
    public long getFileSize() { return fileSize; }
    public String getMessage() { return message; }

    boolean isSkipPersist() { return skipPersist; }
    void setSkipPersist(boolean skipPersist) { this.skipPersist = skipPersist; }
    boolean isSkipBroadcast() { return skipBroadcast; }
    void setSkipBroadcast(boolean skipBroadcast) { this.skipBroadcast = skipBroadcast; }

    public String occurTimeText() {
        return occurTime.format(OCCUR_TIME_FMT);
    }

    @Override
    public String toString() {
        return "AlarmEvent[" + alarmId + " " + alarmCode + " " + serverId + "/" + procId
                + " lot=" + lotId + " txid=" + txId + " msg=" + message + "]";
    }
}
