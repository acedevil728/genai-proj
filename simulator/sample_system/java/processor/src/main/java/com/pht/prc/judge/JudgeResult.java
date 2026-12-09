package com.pht.prc.judge;

/**
 * Wafer × 파라미터 판정 결과 (TB_WAFER_SUMMARY 1행).
 *
 * @param judge OK / OOS
 */
public record JudgeResult(String waferId, String paramName, double value, String judge) {

    public boolean isOos() {
        return "OOS".equals(judge);
    }
}
