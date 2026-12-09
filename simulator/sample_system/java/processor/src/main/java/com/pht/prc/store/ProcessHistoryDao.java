package com.pht.prc.store;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import com.pht.prc.judge.JudgeResult;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 처리 결과 저장.
 * <ul>
 *   <li>TB_LOT_HIST: Lot 의 Cell / Recipe / Reticle / 웨이퍼 수 갱신</li>
 *   <li>TB_WAFER_SUMMARY: Wafer × 파라미터 판정값 (같은 Lot·설비는 지우고 다시 저장 — 재전송 대비)</li>
 *   <li>TB_AGG_HOURLY / TB_AGG_DAILY: 현재 시간·일자 실시간 카운터 (행 Lock 후 누적)</li>
 *   <li>TB_PROCESS_HIST: 처리 이력</li>
 * </ul>
 */
public class ProcessHistoryDao {

    private static final Logger log = LoggerFactory.getLogger(ProcessHistoryDao.class);

    private static final String SQL_MERGE_LOT =
            "MERGE INTO TB_LOT_HIST l USING (SELECT ? LOT_ID FROM DUAL) s ON (l.LOT_ID = s.LOT_ID) "
                    + "WHEN MATCHED THEN UPDATE SET l.CELL_ID = NVL(?, l.CELL_ID), l.RECIPE_ID = NVL(?, l.RECIPE_ID), "
                    + "     l.RETICLE_ID = NVL(?, l.RETICLE_ID), l.WAFER_CNT = GREATEST(NVL(l.WAFER_CNT, 0), ?) "
                    + "WHEN NOT MATCHED THEN INSERT (LOT_ID, EQP_ID, CELL_ID, RECIPE_ID, RETICLE_ID, WAFER_CNT) "
                    + "     VALUES (?, ?, ?, ?, ?, ?)";

    private static final String SQL_DEL_WAFER =
            "DELETE FROM TB_WAFER_SUMMARY WHERE LOT_ID = ? AND EQP_ID = ?";
    private static final String SQL_INS_WAFER =
            "INSERT INTO TB_WAFER_SUMMARY (LOT_ID, WAFER_ID, EQP_ID, PARAM_NAME, VALUE, JUDGE) VALUES (?, ?, ?, ?, ?, ?)";

    private static final String SQL_LOCK_HOURLY =
            "SELECT WAFER_CNT, SUM_VALUE, OOS_CNT FROM TB_AGG_HOURLY "
                    + " WHERE AGG_HOUR = ? AND EQP_ID = ? AND RECIPE_ID = ? AND PARAM_NAME = ? FOR UPDATE WAIT ";
    private static final String SQL_UPD_HOURLY =
            "UPDATE TB_AGG_HOURLY SET WAFER_CNT = WAFER_CNT + ?, SUM_VALUE = SUM_VALUE + ?, "
                    + " AVG_VALUE = (SUM_VALUE + ?) / (WAFER_CNT + ?), OOS_CNT = OOS_CNT + ?, UPD_DT = SYSTIMESTAMP "
                    + " WHERE AGG_HOUR = ? AND EQP_ID = ? AND RECIPE_ID = ? AND PARAM_NAME = ?";
    private static final String SQL_INS_HOURLY =
            "INSERT INTO TB_AGG_HOURLY (WAFER_CNT, SUM_VALUE, AVG_VALUE, OOS_CNT, AGG_HOUR, EQP_ID, RECIPE_ID, PARAM_NAME, UPD_DT) "
                    + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, SYSTIMESTAMP)";

    private static final String SQL_LOCK_DAILY =
            "SELECT WAFER_CNT, SUM_VALUE, OOS_CNT FROM TB_AGG_DAILY "
                    + " WHERE AGG_DATE = ? AND EQP_ID = ? AND PRODUCT = ? AND LAYER = ? AND PARAM_NAME = ? FOR UPDATE WAIT ";
    private static final String SQL_UPD_DAILY =
            "UPDATE TB_AGG_DAILY SET WAFER_CNT = WAFER_CNT + ?, SUM_VALUE = SUM_VALUE + ?, "
                    + " AVG_VALUE = (SUM_VALUE + ?) / (WAFER_CNT + ?), OOS_CNT = OOS_CNT + ?, UPD_DT = SYSTIMESTAMP "
                    + " WHERE AGG_DATE = ? AND EQP_ID = ? AND PRODUCT = ? AND LAYER = ? AND PARAM_NAME = ?";
    private static final String SQL_INS_DAILY =
            "INSERT INTO TB_AGG_DAILY (WAFER_CNT, SUM_VALUE, AVG_VALUE, OOS_CNT, AGG_DATE, EQP_ID, PRODUCT, LAYER, PARAM_NAME, UPD_DT) "
                    + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, SYSTIMESTAMP)";

    private static final String SQL_INS_HIST =
            "INSERT INTO TB_PROCESS_HIST (PROC_SEQ, LOT_ID, TXID, JOB_NAME, SERVER_ID, PROC_ID, START_DT, END_DT, RESULT, ERR_MSG) "
                    + "VALUES (SEQ_PROCESS_HIST.NEXTVAL, ?, ?, ?, ?, ?, ?, SYSTIMESTAMP, ?, ?)";

    private static final String SQL_COUNT_WAFER =
            "SELECT COUNT(DISTINCT WAFER_ID) FROM TB_WAFER_SUMMARY WHERE LOT_ID = ? AND EQP_ID = ?";

    /** 파라미터별 누적값 */
    private static final class ParamStat {
        int cnt;
        double sum;
        int oos;
    }

    private final DbConnectionPool pool = DbConnectionPool.getInstance();
    private final int lockWaitSec = ConfigLoader.getInt("lock.wait.timeout.sec");

    public void saveResult(LotResult r) {
        String lockTable = "TB_LOT_HIST";
        long lockStart = System.currentTimeMillis();
        try (Connection conn = pool.getConnection()) {
            conn.setAutoCommit(false);
            try {
                mergeLot(conn, r);
                replaceWaferSummary(conn, r);

                Map<String, ParamStat> stats = aggregate(r);
                LocalDateTime now = LocalDateTime.now();
                Timestamp aggHour = Timestamp.valueOf(now.truncatedTo(ChronoUnit.HOURS));
                Timestamp aggDate = Timestamp.valueOf(now.truncatedTo(ChronoUnit.DAYS));

                for (Map.Entry<String, ParamStat> e : stats.entrySet()) {
                    String param = e.getKey();
                    ParamStat st = e.getValue();

                    lockTable = "TB_AGG_HOURLY";
                    lockStart = System.currentTimeMillis();
                    addCounter(conn, SQL_LOCK_HOURLY + lockWaitSec, SQL_UPD_HOURLY, SQL_INS_HOURLY, st,
                            aggHour, r.eqpId(), r.recipeId(), param);

                    lockTable = "TB_AGG_DAILY";
                    lockStart = System.currentTimeMillis();
                    addCounter(conn, SQL_LOCK_DAILY + lockWaitSec, SQL_UPD_DAILY, SQL_INS_DAILY, st,
                            aggDate, r.eqpId(), r.product(), r.layer(), param);
                }
                conn.commit();
            } catch (SQLException e) {
                rollbackQuietly(conn);
                throw e;
            }
        } catch (SQLException e) {
            int code = e.getErrorCode();
            if (code == 30006 || code == 54) {
                // ORA-30006: WAIT 시간 초과 / ORA-00054: NOWAIT 자원 사용 중
                long waited = System.currentTimeMillis() - lockStart;
                AlarmContext ctx = AlarmContext.of(r.txId()).eqp(r.eqpId()).lot(r.lotId());
                AlarmManager.raise(AlarmCode.PRC_LOCK_TIMEOUT, ctx,
                        "Lock timeout: table={}, lot={}, waited={}ms, code={}", lockTable, r.lotId(), waited, String.format("ORA-%05d", code));
                throw new StoreException("lock timeout on " + lockTable, e, true);
            }
            log.error("Save result failed: lot={}, txid={}, code={}, cause={}", r.lotId(), r.txId(), code, e.getMessage());
            throw new StoreException("save result failed: " + e.getMessage(), e, false);
        }
    }

    private void mergeLot(Connection conn, LotResult r) throws SQLException {
        try (PreparedStatement ps = conn.prepareStatement(SQL_MERGE_LOT)) {
            ps.setString(1, r.lotId());
            ps.setString(2, r.cellId());
            ps.setString(3, r.recipeId());
            ps.setString(4, r.reticleId());
            ps.setInt(5, r.waferCnt());
            ps.setString(6, r.lotId());
            ps.setString(7, r.eqpId());
            ps.setString(8, r.cellId());
            ps.setString(9, r.recipeId());
            ps.setString(10, r.reticleId());
            ps.setInt(11, r.waferCnt());
            ps.executeUpdate();
        }
    }

    private void replaceWaferSummary(Connection conn, LotResult r) throws SQLException {
        try (PreparedStatement del = conn.prepareStatement(SQL_DEL_WAFER)) {
            del.setString(1, r.lotId());
            del.setString(2, r.eqpId());
            del.executeUpdate();
        }
        try (PreparedStatement ps = conn.prepareStatement(SQL_INS_WAFER)) {
            for (JudgeResult j : r.judged()) {
                ps.setString(1, r.lotId());
                ps.setString(2, j.waferId());
                ps.setString(3, r.eqpId());
                ps.setString(4, j.paramName());
                ps.setDouble(5, j.value());
                ps.setString(6, j.judge());
                ps.addBatch();
            }
            ps.executeBatch();
        }
    }

    private static Map<String, ParamStat> aggregate(LotResult r) {
        Map<String, ParamStat> stats = new LinkedHashMap<>();
        for (JudgeResult j : r.judged()) {
            ParamStat st = stats.computeIfAbsent(j.paramName(), k -> new ParamStat());
            st.cnt++;
            st.sum += j.value();
            if (j.isOos()) {
                st.oos++;
            }
        }
        return stats;
    }

    /**
     * 카운터 행을 FOR UPDATE WAIT 로 잠근 뒤 누적. 행이 없으면 INSERT.
     *
     * @param keys 키 컬럼 값 (집계 시각, 설비, ...)
     */
    private void addCounter(Connection conn, String lockSql, String updSql, String insSql, ParamStat st,
                            Object... keys) throws SQLException {
        boolean exists;
        try (PreparedStatement ps = conn.prepareStatement(lockSql)) {
            bindKeys(ps, 1, keys);
            try (ResultSet rs = ps.executeQuery()) {
                exists = rs.next();
            }
        }
        if (exists) {
            try (PreparedStatement ps = conn.prepareStatement(updSql)) {
                ps.setInt(1, st.cnt);
                ps.setDouble(2, st.sum);
                ps.setDouble(3, st.sum);
                ps.setInt(4, st.cnt);
                ps.setInt(5, st.oos);
                bindKeys(ps, 6, keys);
                ps.executeUpdate();
            }
        } else {
            try (PreparedStatement ps = conn.prepareStatement(insSql)) {
                ps.setInt(1, st.cnt);
                ps.setDouble(2, st.sum);
                ps.setDouble(3, st.cnt == 0 ? 0 : st.sum / st.cnt);
                ps.setInt(4, st.oos);
                bindKeys(ps, 5, keys);
                ps.executeUpdate();
            }
        }
    }

    private static void bindKeys(PreparedStatement ps, int start, Object... keys) throws SQLException {
        for (int i = 0; i < keys.length; i++) {
            ps.setObject(start + i, keys[i]);
        }
    }

    /**
     * 처리 이력 기록. RESULT = OK / FAIL
     */
    public void insertHistory(String lotId, String txId, String jobName, long startMs, String result, String errMsg) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_INS_HIST)) {
            ps.setString(1, lotId);
            ps.setString(2, txId);
            ps.setString(3, jobName);
            ps.setString(4, ConfigLoader.getServerId());
            ps.setString(5, ConfigLoader.getProcId());
            ps.setTimestamp(6, new Timestamp(startMs));
            ps.setString(7, result);
            ps.setString(8, errMsg == null ? null : errMsg.substring(0, Math.min(errMsg.length(), 1000)));
            ps.executeUpdate();
            conn.commit();
        } catch (SQLException e) {
            AlarmContext ctx = AlarmContext.of(txId).lot(lotId);
            AlarmManager.raise(AlarmCode.PRC_HIST_SAVE_FAILED, ctx,
                    "Process history save failed: lot={}, job={}, cause={}", lotId, jobName, e.getMessage());
        }
    }

    /** Lot 의 설비별 웨이퍼 수 (Cell 웨이퍼 수 비교용) */
    public int countWafers(String lotId, String eqpId) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_COUNT_WAFER)) {
            ps.setString(1, lotId);
            ps.setString(2, eqpId);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next() ? rs.getInt(1) : 0;
            }
        } catch (SQLException e) {
            log.warn("Wafer count query failed: lot={}, eqp={}, cause={}", lotId, eqpId, e.getMessage());
            return 0;
        }
    }

    private static void rollbackQuietly(Connection conn) {
        try {
            conn.rollback();
        } catch (SQLException e) {
            log.warn("Rollback failed: {}", e.getMessage());
        }
    }
}
