package com.pht.snd;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;

/**
 * RV 송신 이력 (TB_RV_SEND_HIST).
 * <p>
 * PRC 수신 이력(TB_RV_RECV_HIST)과 SUBJECT + SEQ_NO 로 대조해 유실 구간을 확인하는 용도.
 * 재전송 시 원래 SEQ_NO 를 다시 쓰기 위해 최초 송신 SEQ_NO 조회도 여기서 한다.
 */
public class SendHistoryDao {

    private static final Logger log = LoggerFactory.getLogger(SendHistoryDao.class);

    private static final String SQL_INSERT =
            "INSERT INTO TB_RV_SEND_HIST (SEND_SEQ, SUBJECT, SEQ_NO, LOT_ID, TXID, SEND_DT, MSG_SIZE, RESULT, ERR_MSG, RESEND_YN) "
                    + "VALUES (SEQ_RV_SEND_HIST.NEXTVAL, ?, ?, ?, ?, SYSTIMESTAMP, ?, ?, ?, ?)";

    /** 최초 송신(RESEND_YN='N')의 SEQ_NO, 분할 전송이면 파트 순서대로 */
    private static final String SQL_ORIGINAL_SEQ =
            "SELECT SEQ_NO FROM TB_RV_SEND_HIST "
                    + " WHERE SUBJECT = ? AND TXID = ? AND LOT_ID = ? AND RESEND_YN = 'N' "
                    + " ORDER BY SEQ_NO";

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    public void insert(String subject, long seq, String lotId, String txId, int msgSize,
                       String result, String errMsg, boolean resend) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_INSERT)) {
            ps.setString(1, subject);
            ps.setLong(2, seq);
            ps.setString(3, lotId);
            ps.setString(4, txId);
            ps.setInt(5, msgSize);
            ps.setString(6, result);
            ps.setString(7, errMsg == null ? null : errMsg.substring(0, Math.min(errMsg.length(), 1000)));
            ps.setString(8, resend ? "Y" : "N");
            ps.executeUpdate();
            conn.commit();
        } catch (SQLException e) {
            AlarmContext ctx = AlarmContext.of(txId).lot(lotId);
            AlarmManager.raise(AlarmCode.SND_HIST_SAVE_FAILED, ctx,
                    "Send history save failed: subject={}, seq={}, cause={}", subject, seq, e.getMessage());
        }
        log.trace("Send history: subject={}, seq={}, result={}, resend={}", subject, seq, result, resend);
    }

    public List<Long> findOriginalSeqs(String subject, String txId, String lotId) {
        List<Long> seqs = new ArrayList<>();
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_ORIGINAL_SEQ)) {
            ps.setString(1, subject);
            ps.setString(2, txId);
            ps.setString(3, lotId);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    seqs.add(rs.getLong(1));
                }
            }
        } catch (SQLException e) {
            log.warn("Original seq lookup failed: subject={}, txid={}, lot={}, cause={}", subject, txId, lotId, e.getMessage());
        }
        return seqs;
    }
}
