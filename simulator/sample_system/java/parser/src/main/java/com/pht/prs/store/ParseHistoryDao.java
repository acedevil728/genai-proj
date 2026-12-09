package com.pht.prs.store;

import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import com.pht.prs.dispatch.ParseTask;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

/**
 * 파싱 이력(TB_PARSE_HIST) 기록 및 분배 대상 수집 파일 조회.
 */
public class ParseHistoryDao {

    private static final Logger log = LoggerFactory.getLogger(ParseHistoryDao.class);

    /** COL 수집 파일 저장 경로 (NFS 공유) */
    private static final String COLLECT_ROOT = "/data/pht/collect";

    private static final String SQL_INSERT =
            "INSERT INTO TB_PARSE_HIST (PARSE_SEQ, COLLECT_SEQ, LOT_ID, TXID, IF_ID, SERVER_ID, PROC_ID, FILE_SIZE, "
                    + " PEAK_MEM_MB, ELAPSED_MS, TOTAL_CNT, SUCCESS_CNT, FAIL_CNT, RESULT, ERR_MSG, PARSE_DT) "
                    + "VALUES (SEQ_PARSE_HIST.NEXTVAL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, SYSTIMESTAMP)";

    private static final String SQL_EXISTS =
            "SELECT 1 FROM TB_PARSE_HIST WHERE IF_ID = ? AND LOT_ID = ? AND RESULT = 'OK' AND ROWNUM = 1";

    /** 수집 성공 후 아직 분배하지 않은 파일 (분배기는 PHT-PRS-01 한 곳) */
    private static final String SQL_NEW_COLLECTS =
            "SELECT c.COLLECT_SEQ, c.IF_ID, i.EQP_ID, c.LOT_ID, c.TXID, c.FILE_NAME, c.FILE_SIZE "
                    + "  FROM TB_FILE_COLLECT_HIST c JOIN TB_INTERFACE i ON i.IF_ID = c.IF_ID "
                    + " WHERE c.COLLECT_SEQ > ? AND c.RESULT = 'OK' "
                    + " ORDER BY c.COLLECT_SEQ FETCH FIRST 500 ROWS ONLY";

    /** Track-out 후 input.wait.min 이 지났는데 파싱 이력이 없는 Lot × 인터페이스 */
    private static final String SQL_PENDING_INPUT =
            "SELECT l.LOT_ID, i.IF_ID, l.TRACK_OUT_DT "
                    + "  FROM TB_LOT_HIST l "
                    + "  JOIN TB_EQUIPMENT e ON e.CELL_ID = l.CELL_ID "
                    + "  JOIN TB_INTERFACE i ON i.EQP_ID = e.EQP_ID AND i.DATA_KIND IN ('SUMMARY', 'RESULT') "
                    + " WHERE l.TRACK_OUT_DT BETWEEN SYSDATE - 2/24 AND SYSDATE - ?/1440 "
                    + "   AND NOT EXISTS (SELECT 1 FROM TB_PARSE_HIST p WHERE p.LOT_ID = l.LOT_ID AND p.IF_ID = i.IF_ID)";

    public record PendingInput(String lotId, String ifId, LocalDateTime trackOutDt) {
    }

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    public void insert(ParseTask task, String lotId, long peakMemMb, long elapsedMs,
                       int total, int success, int fail, String result, String errMsg) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_INSERT)) {
            ps.setLong(1, task.getCollectSeq());
            ps.setString(2, lotId);
            ps.setString(3, task.getTxId());
            ps.setString(4, task.getIfId());
            ps.setString(5, ConfigLoader.getServerId());
            ps.setString(6, ConfigLoader.getProcId());
            ps.setLong(7, task.getFileSize());
            ps.setLong(8, peakMemMb);
            ps.setLong(9, elapsedMs);
            ps.setInt(10, total);
            ps.setInt(11, success);
            ps.setInt(12, fail);
            ps.setString(13, result);
            ps.setString(14, errMsg == null ? null : truncate(errMsg, 1000));
            ps.executeUpdate();
            conn.commit();
        } catch (SQLException e) {
            // 이력 저장 실패는 파싱 결과에 영향 주지 않음
            log.error("Parse history insert failed: txid={}, file={}, cause={}", task.getTxId(), task.getFileName(), e.getMessage());
        }
    }

    public boolean exists(String ifId, String lotId) {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_EXISTS)) {
            ps.setString(1, ifId);
            ps.setString(2, lotId);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next();
            }
        } catch (SQLException e) {
            log.warn("Parse history lookup failed: if={}, lot={}, cause={}", ifId, lotId, e.getMessage());
            return true; // 조회 실패 시 미도착으로 오판하지 않도록
        }
    }

    public List<ParseTask> findNewCollects(long afterSeq) {
        List<ParseTask> list = new ArrayList<>();
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_NEW_COLLECTS)) {
            ps.setLong(1, afterSeq);
            ps.setFetchSize(200);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    ParseTask t = new ParseTask();
                    t.setCollectSeq(rs.getLong("COLLECT_SEQ"));
                    t.setIfId(rs.getString("IF_ID"));
                    t.setEqpId(rs.getString("EQP_ID"));
                    t.setLotId(rs.getString("LOT_ID"));
                    t.setTxId(rs.getString("TXID"));
                    t.setFileName(rs.getString("FILE_NAME"));
                    t.setFileSize(rs.getLong("FILE_SIZE"));
                    t.setFilePath(COLLECT_ROOT + "/" + t.getIfId() + "/" + t.getFileName());
                    list.add(t);
                }
            }
        } catch (SQLException e) {
            log.error("Collect history query failed: afterSeq={}, cause={}", afterSeq, e.getMessage());
        }
        return list;
    }

    /** 재기동 시 분배 재개 위치 (마지막으로 파싱된 COLLECT_SEQ) */
    public long lastCollectSeq() {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(
                     "SELECT NVL(MAX(COLLECT_SEQ), 0) FROM TB_PARSE_HIST WHERE PARSE_DT > SYSDATE - 1")) {
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next() ? rs.getLong(1) : 0L;
            }
        } catch (SQLException e) {
            log.error("Last collect seq query failed: cause={}", e.getMessage());
            return 0L;
        }
    }

    public List<PendingInput> findPendingInputs(int waitMin) {
        List<PendingInput> list = new ArrayList<>();
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_PENDING_INPUT)) {
            ps.setInt(1, waitMin);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    list.add(new PendingInput(rs.getString("LOT_ID"), rs.getString("IF_ID"),
                            rs.getTimestamp("TRACK_OUT_DT").toLocalDateTime()));
                }
            }
        } catch (SQLException e) {
            log.error("Pending input query failed: cause={}", e.getMessage());
        }
        return list;
    }

    private static String truncate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max);
    }
}
