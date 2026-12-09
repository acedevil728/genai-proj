package com.pht.snd;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 발행 요청 1건 = (TXID, LOT_ID) 단위 파싱 결과 묶음.
 */
public class SendRequest {

    /** Wafer(또는 이벤트) 1건 */
    public record Item(int itemSeq, String waferId, Map<String, String> values) {
    }

    private final String txId;
    private final String lotId;
    private final String eqpId;
    private final String ifId;
    private final String dataKind;
    private final List<Item> items = new ArrayList<>();
    private final long createdAt = System.currentTimeMillis();
    private boolean reprocess;
    private String requester;

    public SendRequest(String txId, String lotId, String eqpId, String ifId, String dataKind) {
        this.txId = txId;
        this.lotId = lotId;
        this.eqpId = eqpId;
        this.ifId = ifId;
        this.dataKind = dataKind;
    }

    /** ITEM_SEQ 순으로 행을 누적 */
    public void addValue(int itemSeq, String waferId, String name, String value) {
        Item last = items.isEmpty() ? null : items.get(items.size() - 1);
        if (last == null || last.itemSeq() != itemSeq) {
            last = new Item(itemSeq, waferId, new LinkedHashMap<>());
            items.add(last);
        }
        last.values().put(name, value);
    }

    /** 첫 Item 의 값 (RECIPE_ID / PRODUCT / LAYER / RETICLE_ID 등 Lot 공통 속성) */
    public String firstValue(String name) {
        return items.isEmpty() ? null : items.get(0).values().get(name);
    }

    /**
     * 발행 subject. 설비 종류(Track/Scanner)와 데이터 종류로 결정.
     */
    public String subject() {
        boolean scanner = eqpId != null && eqpId.startsWith("PHT-SCN");
        return switch (dataKind) {
            case "SUMMARY" -> "FAB1.PHT.TRK.SUMMARY";
            case "RESULT" -> "FAB1.PHT.SCN.RESULT";
            default -> scanner ? "FAB1.PHT.SCN.EVENT" : "FAB1.PHT.TRK.EVENT";
        };
    }

    public String getTxId() {
        return txId;
    }

    public String getLotId() {
        return lotId;
    }

    public String getEqpId() {
        return eqpId;
    }

    public String getIfId() {
        return ifId;
    }

    public String getDataKind() {
        return dataKind;
    }

    public List<Item> getItems() {
        return items;
    }

    public long getCreatedAt() {
        return createdAt;
    }

    public boolean isReprocess() {
        return reprocess;
    }

    public void setReprocess(boolean reprocess) {
        this.reprocess = reprocess;
    }

    public String getRequester() {
        return requester;
    }

    public void setRequester(String requester) {
        this.requester = requester;
    }

    @Override
    public String toString() {
        return "SendRequest[" + txId + ", " + lotId + ", " + dataKind + ", items=" + items.size() + "]";
    }
}
