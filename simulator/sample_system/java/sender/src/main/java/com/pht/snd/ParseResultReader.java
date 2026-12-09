package com.pht.snd;

import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * PRS 가 저장한 파싱 결과(TB_PARSE_RESULT) 조회.
 * <p>
 * 신규 발행 대상: 파싱 이력이 OK 이고 아직 송신 이력(TB_RV_SEND_HIST)이 없는 TXID.
 * 재전송 대상: Lot ID 로 조회 (scope = ALL / TRK / SCN).
 */
public class ParseResultReader {

    private static final Logger log = LoggerFactory.getLogger(ParseResultReader.class);

    private static final String SQL_UNSENT_TX =
            "SELECT p.TXID FROM TB_PARSE_HIST p "
                    + " WHERE p.RESULT = 'OK' AND p.PARSE_DT > SYSDATE - 1 "
                    + "   AND NOT EXISTS (SELECT 1 FROM TB_RV_SEND_HIST s WHERE s.TXID = p.TXID) "
                    + " ORDER BY p.PARSE_SEQ FETCH FIRST ? ROWS ONLY";

    private static final String SQL_BY_TX =
            "SELECT TXID, LOT_ID, WAFER_ID, EQP_ID, IF_ID, DATA_KIND, ITEM_SEQ, PARAM_NAME, PARAM_VALUE "
                    + "  FROM TB_PARSE_RESULT WHERE TXID = ? ORDER BY LOT_ID, ITEM_SEQ";

    private static final String SQL_BY_LOT =
            "SELECT TXID, LOT_ID, WAFER_ID, EQP_ID, IF_ID, DATA_KIND, ITEM_SEQ, PARAM_NAME, PARAM_VALUE "
                    + "  FROM TB_PARSE_RESULT WHERE LOT_ID = ? AND EQP_ID LIKE ? ORDER BY TXID, ITEM_SEQ";

    /** Lot 과 무관한 설비 이벤트(IDLE, PM 등)는 LOT_ID 를 '-' 로 발행 */
    private static final String NO_LOT = "-";

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    public List<String> findUnsentTxIds(int limit) {
        List<String> list = new ArrayList<>();
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_UNSENT_TX)) {
            ps.setInt(1, limit);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    list.add(rs.getString(1));
                }
            }
        } catch (SQLException e) {
            log.error("Unsent query failed: cause={}", e.getMessage());
        }
        return list;
    }

    /** TXID 1건의 결과를 Lot 별 SendRequest 로 묶는다 */
    public List<SendRequest> loadByTxId(String txId) {
        return query(SQL_BY_TX, txId, null);
    }

    /**
     * @param scope ALL / TRK / SCN
     */
    public List<SendRequest> loadByLot(String lotId, String scope) {
        String eqpLike = switch (scope == null ? "ALL" : scope) {
            case "TRK" -> "PHT-TRK%";
            case "SCN" -> "PHT-SCN%";
            default -> "%";
        };
        return query(SQL_BY_LOT, lotId, eqpLike);
    }

    private List<SendRequest> query(String sql, String key, String eqpLike) {
        Map<String, SendRequest> grouped = new LinkedHashMap<>();
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {
            ps.setString(1, key);
            if (eqpLike != null) {
                ps.setString(2, eqpLike);
            }
            ps.setFetchSize(1000);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    String txId = rs.getString("TXID");
                    String lotId = rs.getString("LOT_ID");
                    if (lotId == null || lotId.isBlank()) {
                        lotId = "EVENT".equals(rs.getString("DATA_KIND")) ? NO_LOT : lotId;
                    }
                    String groupKey = txId + "|" + lotId;
                    SendRequest req = grouped.get(groupKey);
                    if (req == null) {
                        req = new SendRequest(txId, lotId, rs.getString("EQP_ID"), rs.getString("IF_ID"),
                                rs.getString("DATA_KIND"));
                        grouped.put(groupKey, req);
                    }
                    req.addValue(rs.getInt("ITEM_SEQ"), rs.getString("WAFER_ID"),
                            rs.getString("PARAM_NAME"), rs.getString("PARAM_VALUE"));
                }
            }
        } catch (SQLException e) {
            log.error("Parse result query failed: key={}, cause={}", key, e.getMessage());
        }
        return new ArrayList<>(grouped.values());
    }
}
