package com.pht.prs.parser;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 설비 이벤트 1건 (TRK_EVT 고정길이 / SCN_EVT XML 공통).
 */
public class EventRecord {

    private final String eventDt;
    private final String eqpId;
    private final String eventCode;
    private final String lotId;
    private final String waferId;
    private final Map<String, String> attrs = new LinkedHashMap<>();

    public EventRecord(String eventDt, String eqpId, String eventCode, String lotId, String waferId) {
        this.eventDt = eventDt;
        this.eqpId = eqpId;
        this.eventCode = eventCode;
        this.lotId = lotId;
        this.waferId = waferId;
    }

    public String getEventDt() {
        return eventDt;
    }

    public String getEqpId() {
        return eqpId;
    }

    public String getEventCode() {
        return eventCode;
    }

    public String getLotId() {
        return lotId;
    }

    public String getWaferId() {
        return waferId;
    }

    public Map<String, String> getAttrs() {
        return attrs;
    }

    public void putAttr(String name, String value) {
        attrs.put(name, value);
    }
}
