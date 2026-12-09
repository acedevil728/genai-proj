package com.pht.prc.store;

import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;

/**
 * RV 수신 이력 (TB_RV_RECV_HIST). PRIMARY / STANDBY 두 서버 모두 RECV_SERVER 별로 기록한다.
 */
public class RecvHistoryDao {

    private static final Logger log = LoggerFactory.getLogger(RecvHistoryDao.class);

    private static final String SQL_INSERT =
            "INSERT INTO TB_RV_RECV_HIST (RECV_SEQ, SUBJECT, SEQ_NO, LOT_ID, TXID, RECV_SERVER, RECV_DT, GAP_YN) "
                    + "VALUES (SEQ_RV_RECV_HIST.NEXTVAL, ?, ?, ?, ?, ?, SYSTIMESTAMP, ?)";

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    public void insert(String subject, long seqNo, String lotId, String txId, String recvServer, boolean gap) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_INSERT)) {
            ps.setString(1, subject);
            ps.setLong(2, seqNo);
            ps.setString(3, lotId);
            ps.setString(4, txId);
            ps.setString(5, recvServer);
            ps.setString(6, gap ? "Y" : "N");
            ps.executeUpdate();
            conn.commit();
        } catch (SQLException e) {
            log.error("Recv history insert failed: subject={}, seq={}, lot={}, cause={}", subject, seqNo, lotId, e.getMessage());
        }
    }
}
