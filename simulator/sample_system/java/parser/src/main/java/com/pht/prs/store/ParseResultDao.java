package com.pht.prs.store;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.db.DbConnectionPool;
import com.pht.prs.parser.EventRecord;
import com.pht.prs.parser.ScannerResult;
import com.pht.prs.parser.TrackSummaryRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.util.List;
import java.util.Map;

/**
 * 파싱 결과 저장 (TB_PARSE_RESULT).
 * <p>
 * 결과는 (TXID, LOT_ID, WAFER_ID, ITEM_SEQ, PARAM_NAME, PARAM_VALUE) 세로형으로 저장하고,
 * SND 가 TXID 단위로 읽어 RV 메시지로 발행한다.
 */
public class ParseResultDao {

    private static final Logger log = LoggerFactory.getLogger(ParseResultDao.class);

    private static final String SQL_INSERT =
            "INSERT INTO TB_PARSE_RESULT (TXID, LOT_ID, WAFER_ID, EQP_ID, IF_ID, DATA_KIND, ITEM_SEQ, PARAM_NAME, PARAM_VALUE, REG_DT) "
                    + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, SYSTIMESTAMP)";

    private static final int BATCH_SIZE = 500;

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    /**
     * Track Summary 저장 (Wafer × 측정값).
     */
    public void saveSummary(String txId, String lotId, String ifId, List<TrackSummaryRecord> records) {
        Connection conn = null;
        PreparedStatement ps = null;
        try {
            conn = pool.getConnection();
            conn.setAutoCommit(false);
            ps = conn.prepareStatement(SQL_INSERT);
            int cnt = 0;
            int itemSeq = 0;
            for (TrackSummaryRecord r : records) {
                itemSeq++;
                bind(ps, txId, r.getLotId(), r.getWaferId(), r.getEqpId(), ifId, "SUMMARY", itemSeq, "RECIPE_ID", r.getRecipeId());
                ps.addBatch();
                bind(ps, txId, r.getLotId(), r.getWaferId(), r.getEqpId(), ifId, "SUMMARY", itemSeq, "PRODUCT", r.getProduct());
                ps.addBatch();
                bind(ps, txId, r.getLotId(), r.getWaferId(), r.getEqpId(), ifId, "SUMMARY", itemSeq, "LAYER", r.getLayer());
                ps.addBatch();
                bind(ps, txId, r.getLotId(), r.getWaferId(), r.getEqpId(), ifId, "SUMMARY", itemSeq, "RESULT_CODE", r.getResultCode());
                ps.addBatch();
                for (Map.Entry<String, Double> e : r.getParams().entrySet()) {
                    String v = e.getValue() == null ? null : String.valueOf(e.getValue());
                    bind(ps, txId, r.getLotId(), r.getWaferId(), r.getEqpId(), ifId, "SUMMARY", itemSeq, e.getKey(), v);
                    ps.addBatch();
                    if (++cnt % BATCH_SIZE == 0) {
                        ps.executeBatch();
                    }
                }
            }
            ps.executeBatch();
            conn.commit();
            ps.close();
            conn.close();
            log.debug("Summary saved: txid={}, lot={}, wafers={}", txId, lotId, records.size());
        } catch (SQLException e) {
            AlarmContext ctx = AlarmContext.of(txId).lot(lotId);
            AlarmManager.raise(AlarmCode.PRS_RESULT_SAVE_FAILED, ctx,
                    "Parse result save failed: lot={}, txid={}, cause={}", lotId, txId, e.getMessage());
            throw new ResultStoreException("summary save failed: " + e.getMessage(), e);
        }
    }

    /**
     * Scanner 노광 결과 저장 (Lot 속성은 Wafer 마다 같이 저장).
     */
    public void saveScannerResult(String txId, String ifId, ScannerResult result) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_INSERT)) {
            conn.setAutoCommit(false);
            String lotId = result.getLotId();
            String eqpId = result.getEqpId();
            int itemSeq = 0;
            for (ScannerResult.Wafer w : result.getWafers()) {
                itemSeq++;
                bind(ps, txId, lotId, w.waferId(), eqpId, ifId, "RESULT", itemSeq, "RECIPE_ID", result.getRecipeId());
                ps.addBatch();
                bind(ps, txId, lotId, w.waferId(), eqpId, ifId, "RESULT", itemSeq, "RETICLE_ID", result.getReticleId());
                ps.addBatch();
                bind(ps, txId, lotId, w.waferId(), eqpId, ifId, "RESULT", itemSeq, "PRODUCT", result.getProduct());
                ps.addBatch();
                bind(ps, txId, lotId, w.waferId(), eqpId, ifId, "RESULT", itemSeq, "LAYER", result.getLayer());
                ps.addBatch();
                bind(ps, txId, lotId, w.waferId(), eqpId, ifId, "RESULT", itemSeq, "STATUS", w.status());
                ps.addBatch();
                for (Map.Entry<String, String> e : w.values().entrySet()) {
                    bind(ps, txId, lotId, w.waferId(), eqpId, ifId, "RESULT", itemSeq, e.getKey(), e.getValue());
                    ps.addBatch();
                }
            }
            ps.executeBatch();
            conn.commit();
        } catch (SQLException e) {
            log.error("Scanner result save failed: lot={}, txid={}, cause={}", result.getLotId(), txId, e.getMessage());
            throw new ResultStoreException("scanner result save failed: " + e.getMessage(), e);
        }
    }

    /**
     * 이벤트 저장 (TRK_EVT / SCN_EVT 공통).
     */
    public void saveEvents(String txId, String ifId, List<EventRecord> events) {
        if (events.isEmpty()) {
            return;
        }
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_INSERT)) {
            conn.setAutoCommit(false);
            int itemSeq = 0;
            for (EventRecord ev : events) {
                itemSeq++;
                bind(ps, txId, ev.getLotId(), ev.getWaferId(), ev.getEqpId(), ifId, "EVENT", itemSeq, "EVT_CODE", ev.getEventCode());
                ps.addBatch();
                bind(ps, txId, ev.getLotId(), ev.getWaferId(), ev.getEqpId(), ifId, "EVENT", itemSeq, "EVT_DT", ev.getEventDt());
                ps.addBatch();
                for (Map.Entry<String, String> a : ev.getAttrs().entrySet()) {
                    bind(ps, txId, ev.getLotId(), ev.getWaferId(), ev.getEqpId(), ifId, "EVENT", itemSeq, a.getKey(), a.getValue());
                    ps.addBatch();
                }
                if (itemSeq % BATCH_SIZE == 0) {
                    ps.executeBatch();
                }
            }
            ps.executeBatch();
            conn.commit();
        } catch (SQLException e) {
            log.error("Event save failed: txid={}, events={}, cause={}", txId, events.size(), e.getMessage());
            throw new ResultStoreException("event save failed: " + e.getMessage(), e);
        }
    }

    private static void bind(PreparedStatement ps, String txId, String lotId, String waferId, String eqpId, String ifId,
                             String dataKind, int itemSeq, String name, String value) throws SQLException {
        ps.setString(1, txId);
        ps.setString(2, lotId);
        ps.setString(3, waferId);
        ps.setString(4, eqpId);
        ps.setString(5, ifId);
        ps.setString(6, dataKind);
        ps.setInt(7, itemSeq);
        ps.setString(8, name);
        ps.setString(9, value);
    }
}
