package com.pht.prs.parser;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Track Summary CSV 1행 (Wafer 단위).
 * <p>
 * 키 필드는 멤버로, 공정 측정값(SPIN_RPM ~ FILM_UNIFORMITY)은 필드명 → 값 맵으로 보관한다.
 */
public class TrackSummaryRecord {

    private String lotId;
    private String waferId;
    private int slotNo;
    private String eqpId;
    private String recipeId;
    private String product;
    private String layer;
    private String stepId;
    private String coatStartDt;
    private String coatEndDt;
    private String resultCode;
    private final Map<String, Double> params = new LinkedHashMap<>();

    public String getLotId() {
        return lotId;
    }

    public void setLotId(String lotId) {
        this.lotId = lotId;
    }

    public String getWaferId() {
        return waferId;
    }

    public void setWaferId(String waferId) {
        this.waferId = waferId;
    }

    public int getSlotNo() {
        return slotNo;
    }

    public void setSlotNo(int slotNo) {
        this.slotNo = slotNo;
    }

    public String getEqpId() {
        return eqpId;
    }

    public void setEqpId(String eqpId) {
        this.eqpId = eqpId;
    }

    public String getRecipeId() {
        return recipeId;
    }

    public void setRecipeId(String recipeId) {
        this.recipeId = recipeId;
    }

    public String getProduct() {
        return product;
    }

    public void setProduct(String product) {
        this.product = product;
    }

    public String getLayer() {
        return layer;
    }

    public void setLayer(String layer) {
        this.layer = layer;
    }

    public String getStepId() {
        return stepId;
    }

    public void setStepId(String stepId) {
        this.stepId = stepId;
    }

    public String getCoatStartDt() {
        return coatStartDt;
    }

    public void setCoatStartDt(String coatStartDt) {
        this.coatStartDt = coatStartDt;
    }

    public String getCoatEndDt() {
        return coatEndDt;
    }

    public void setCoatEndDt(String coatEndDt) {
        this.coatEndDt = coatEndDt;
    }

    public String getResultCode() {
        return resultCode;
    }

    public void setResultCode(String resultCode) {
        this.resultCode = resultCode;
    }

    public Map<String, Double> getParams() {
        return params;
    }

    public void putParam(String name, Double value) {
        params.put(name, value);
    }
}
