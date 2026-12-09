package com.pht.prs.parser;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Scanner 노광 결과 (SCN_RES XML, Lot 단위).
 * <pre>
 * &lt;ScannerResult schemaVersion="4.2"&gt;
 *   &lt;Lot id product layer recipe reticle eqp startTime endTime&gt;
 *     &lt;Wafer id slot&gt; Dose, FocusOffset, Leveling, AlignResult, OverlayX, OverlayY, ShotCount, Status
 * </pre>
 */
public class ScannerResult {

    /** Wafer 1장 결과. Status = PROCESSED / REJECTED */
    public record Wafer(String waferId, int slot, Map<String, String> values, String status) {

        public boolean isRejected() {
            return "REJECTED".equals(status);
        }
    }

    private String schemaVersion;
    private String lotId;
    private String product;
    private String layer;
    private String recipeId;
    private String reticleId;
    private String eqpId;
    private String startTime;
    private String endTime;
    private final List<Wafer> wafers = new ArrayList<>();

    public static Map<String, String> newValueMap() {
        return new LinkedHashMap<>();
    }

    public String getSchemaVersion() {
        return schemaVersion;
    }

    public void setSchemaVersion(String schemaVersion) {
        this.schemaVersion = schemaVersion;
    }

    public String getLotId() {
        return lotId;
    }

    public void setLotId(String lotId) {
        this.lotId = lotId;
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

    public String getRecipeId() {
        return recipeId;
    }

    public void setRecipeId(String recipeId) {
        this.recipeId = recipeId;
    }

    public String getReticleId() {
        return reticleId;
    }

    public void setReticleId(String reticleId) {
        this.reticleId = reticleId;
    }

    public String getEqpId() {
        return eqpId;
    }

    public void setEqpId(String eqpId) {
        this.eqpId = eqpId;
    }

    public String getStartTime() {
        return startTime;
    }

    public void setStartTime(String startTime) {
        this.startTime = startTime;
    }

    public String getEndTime() {
        return endTime;
    }

    public void setEndTime(String endTime) {
        this.endTime = endTime;
    }

    public List<Wafer> getWafers() {
        return wafers;
    }
}
