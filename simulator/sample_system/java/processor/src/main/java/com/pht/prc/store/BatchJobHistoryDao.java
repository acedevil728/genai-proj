package com.pht.prc.store;

import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;

/**
 * 배치 실행 이력 (TB_BATCH_JOB_HIST). STATUS: RUNNING → OK / FAIL
 */
public class BatchJobHistoryDao {

    private static final Logger log = LoggerFactory.getLogger(BatchJobHistoryDao.class);

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    /** @return JOB_SEQ (실패 시 -1) */
    public long start(String jobName) {
        try (Connection conn = pool.getConnection()) {
            long jobSeq;
            try (PreparedStatement ps = conn.prepareStatement("SELECT SEQ_BATCH_JOB_HIST.NEXTVAL FROM DUAL");
                 ResultSet rs = ps.executeQuery()) {
                rs.next();
                jobSeq = rs.getLong(1);
            }
            try (PreparedStatement ps = conn.prepareStatement(
                    "INSERT INTO TB_BATCH_JOB_HIST (JOB_SEQ, JOB_NAME, SERVER_ID, START_DT, STATUS, PROC_CNT) "
                            + "VALUES (?, ?, ?, SYSTIMESTAMP, 'RUNNING', 0)")) {
                ps.setLong(1, jobSeq);
                ps.setString(2, jobName);
                ps.setString(3, ConfigLoader.getServerId());
                ps.executeUpdate();
            }
            conn.commit();
            return jobSeq;
        } catch (SQLException e) {
            log.error("Batch history start failed: job={}, cause={}", jobName, e.getMessage());
            return -1L;
        }
    }

    public void end(long jobSeq, String status, long procCnt) {
        if (jobSeq < 0) {
            return;
        }
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(
                     "UPDATE TB_BATCH_JOB_HIST SET END_DT = SYSTIMESTAMP, STATUS = ?, PROC_CNT = ? WHERE JOB_SEQ = ?")) {
            ps.setString(1, status);
            ps.setLong(2, procCnt);
            ps.setLong(3, jobSeq);
            ps.executeUpdate();
            conn.commit();
        } catch (SQLException e) {
            log.error("Batch history end failed: jobSeq={}, cause={}", jobSeq, e.getMessage());
        }
    }
}
