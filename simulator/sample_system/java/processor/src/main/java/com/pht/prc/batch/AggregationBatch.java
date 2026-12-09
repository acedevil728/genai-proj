package com.pht.prc.batch;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import com.pht.prc.store.BatchJobHistoryDao;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;

/**
 * 집계 배치 (AGG_HOURLY / AGG_DAILY).
 * <p>
 * 대상 기간의 집계 데이터를 지우고 TB_WAFER_SUMMARY + TB_LOT_HIST(+TB_RECIPE) 에서 다시 쌓는다.
 * <ul>
 *   <li>AGG_HOURLY: 시간 단위, 설비·Recipe·파라미터별 → TB_AGG_HOURLY (기본: 직전 1시간)</li>
 *   <li>AGG_DAILY: 일 단위, 설비·Product·Layer·파라미터별 → TB_AGG_DAILY (기본: 전일, 기간 지정 재집계 가능)</li>
 * </ul>
 * 실행 서버는 agg.batch.server. 커밋 단위는 agg.batch.commit.rows (0 이면 전체 처리 후 한 번 커밋).
 */
public class AggregationBatch {

    private static final Logger log = LoggerFactory.getLogger(AggregationBatch.class);

    public static final String AGG_HOURLY = "AGG_HOURLY";
    public static final String AGG_DAILY = "AGG_DAILY";

    private static final String SQL_DEL_HOURLY = "DELETE FROM TB_AGG_HOURLY WHERE AGG_HOUR = ?";
    private static final String SQL_LOAD_HOURLY =
            "INSERT INTO TB_AGG_HOURLY (AGG_HOUR, EQP_ID, RECIPE_ID, PARAM_NAME, WAFER_CNT, SUM_VALUE, AVG_VALUE, OOS_CNT, UPD_DT) "
                    + "SELECT ?, w.EQP_ID, l.RECIPE_ID, w.PARAM_NAME, COUNT(*), SUM(w.VALUE), AVG(w.VALUE), "
                    + "       SUM(CASE WHEN w.JUDGE = 'OOS' THEN 1 ELSE 0 END), SYSTIMESTAMP "
                    + "  FROM TB_WAFER_SUMMARY w JOIN TB_LOT_HIST l ON l.LOT_ID = w.LOT_ID "
                    + " WHERE l.TRACK_OUT_DT >= ? AND l.TRACK_OUT_DT < ? "
                    + " GROUP BY w.EQP_ID, l.RECIPE_ID, w.PARAM_NAME";

    private static final String SQL_DEL_DAILY = "DELETE FROM TB_AGG_DAILY WHERE AGG_DATE = ?";
    private static final String SQL_LOAD_DAILY =
            "INSERT INTO TB_AGG_DAILY (AGG_DATE, EQP_ID, PRODUCT, LAYER, PARAM_NAME, WAFER_CNT, SUM_VALUE, AVG_VALUE, OOS_CNT, UPD_DT) "
                    + "SELECT ?, w.EQP_ID, r.PRODUCT, r.LAYER, w.PARAM_NAME, COUNT(*), SUM(w.VALUE), AVG(w.VALUE), "
                    + "       SUM(CASE WHEN w.JUDGE = 'OOS' THEN 1 ELSE 0 END), SYSTIMESTAMP "
                    + "  FROM TB_WAFER_SUMMARY w JOIN TB_LOT_HIST l ON l.LOT_ID = w.LOT_ID "
                    + "  JOIN TB_RECIPE r ON r.RECIPE_ID = l.RECIPE_ID "
                    + " WHERE l.TRACK_OUT_DT >= ? AND l.TRACK_OUT_DT < ? "
                    + " GROUP BY w.EQP_ID, r.PRODUCT, r.LAYER, w.PARAM_NAME";

    private final BatchJobHistoryDao jobHistoryDao = new BatchJobHistoryDao();

    /** 기본 처리 범위: AGG_HOURLY = 직전 1시간, AGG_DAILY = 전일 */
    public static LocalDateTime[] defaultRange(String job, LocalDateTime now) {
        if (AGG_DAILY.equals(job)) {
            LocalDateTime today = now.truncatedTo(ChronoUnit.DAYS);
            return new LocalDateTime[]{today.minusDays(1), today};
        }
        LocalDateTime hour = now.truncatedTo(ChronoUnit.HOURS);
        return new LocalDateTime[]{hour.minusHours(1), hour};
    }

    /**
     * 배치 실행.
     *
     * @param from 시작(포함)
     * @param to   종료(미포함)
     */
    public void run(String job, LocalDateTime from, LocalDateTime to) {
        String batchServer = ConfigLoader.get("agg.batch.server");
        if (!ConfigLoader.getServerId().equals(batchServer)) {
            log.debug("Aggregation batch skipped, not batch server: job={}, batchServer={}", job, batchServer);
            return;
        }

        long t0 = System.currentTimeMillis();
        log.info("Aggregation batch start: job={}, from={}, to={}", job, from, to);
        long jobSeq = jobHistoryDao.start(job);
        int commitRows = ConfigLoader.getInt("agg.batch.commit.rows");

        boolean daily = AGG_DAILY.equals(job);
        ChronoUnit unit = daily ? ChronoUnit.DAYS : ChronoUnit.HOURS;
        long rows = 0;
        long uncommitted = 0;
        Connection conn = null;
        try {
            conn = DbConnectionPool.getInstance().getConnection();
            conn.setAutoCommit(false);

            for (LocalDateTime t = from; t.isBefore(to); t = t.plus(1, unit)) {
                Timestamp key = Timestamp.valueOf(t);
                Timestamp end = Timestamp.valueOf(t.plus(1, unit));
                try (PreparedStatement del = conn.prepareStatement(daily ? SQL_DEL_DAILY : SQL_DEL_HOURLY);
                     PreparedStatement ins = conn.prepareStatement(daily ? SQL_LOAD_DAILY : SQL_LOAD_HOURLY)) {
                    del.setTimestamp(1, key);
                    int deleted = del.executeUpdate();
                    ins.setTimestamp(1, key);
                    ins.setTimestamp(2, key);
                    ins.setTimestamp(3, end);
                    int inserted = ins.executeUpdate();
                    rows += inserted;
                    uncommitted += inserted;
                    log.debug("Aggregated: job={}, period={}, deleted={}, inserted={}", job, t, deleted, inserted);
                }
                if (commitRows > 0 && uncommitted >= commitRows) {
                    commit(conn, job, rows);
                    uncommitted = 0;
                }
            }
            commit(conn, job, rows);

            jobHistoryDao.end(jobSeq, "OK", rows);
            log.info("Aggregation batch end: job={}, rows={}, elapsed={}ms", job, rows, System.currentTimeMillis() - t0);
        } catch (Exception e) {
            rollbackQuietly(conn);
            AlarmContext ctx = AlarmContext.of(null);
            AlarmManager.raise(AlarmCode.PRC_BATCH_FAILED, ctx,
                    "Aggregation batch failed: job={}, cause={}", job, e.getMessage());
            jobHistoryDao.end(jobSeq, "FAIL", rows);
        } finally {
            closeQuietly(conn);
        }
    }

    private void commit(Connection conn, String job, long rows) throws SQLException {
        conn.commit();
        log.info("Aggregation batch commit: job={}, rows={}", job, rows);
    }

    private static void rollbackQuietly(Connection conn) {
        if (conn == null) {
            return;
        }
        try {
            conn.rollback();
        } catch (SQLException e) {
            log.warn("Rollback failed: {}", e.getMessage());
        }
    }

    private static void closeQuietly(Connection conn) {
        if (conn == null) {
            return;
        }
        try {
            conn.close();
        } catch (SQLException e) {
            log.warn("Connection close failed: {}", e.getMessage());
        }
    }
}
