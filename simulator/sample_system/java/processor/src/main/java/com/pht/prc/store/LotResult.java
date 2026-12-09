package com.pht.prc.store;

import com.pht.prc.judge.JudgeResult;

import java.util.List;

/**
 * Lot(메시지) 1건 처리 결과 → TB_LOT_HIST, TB_WAFER_SUMMARY, TB_AGG_HOURLY/DAILY 실시간 카운터.
 */
public record LotResult(String lotId, String txId, String eqpId, String eqpType, String cellId,
                        String recipeId, String reticleId, String product, String layer,
                        int waferCnt, List<JudgeResult> judged) {
}
