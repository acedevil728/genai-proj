package com.pht.prc.api;

import com.pht.common.db.DbConnectionPool;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * UI REST API 조회/저장 (TB_ALARM_HIST, TB_LOT_HIST, TB_PROCESS_HIST, TB_RV_RECV_HIST).
 * 결과는 snake_case 키의 Map 으로 돌려준다.
 */
public class ApiQueryDao {

    private static final String SQL_ALARMS =
            "SELECT ALARM_ID, ALARM_CODE, OCCUR_DT, SERVER_ID, PROC_ID, LOT_ID, EQP_ID, TXID, MESSAGE, STATUS "
                    + "  FROM TB_ALARM_HIST WHERE OCCUR_DT >= ? ORDER BY OCCUR_DT DESC FETCH FIRST ? ROWS ONLY";

    private static final String SQL_LOT =
            "SELECT LOT_ID, EQP_ID, CELL_ID, RECIPE_ID, RETICLE_ID, WAFER_CNT, TRACK_IN_DT, TRACK_OUT_DT "
                    + "  FROM TB_LOT_HIST WHERE LOT_ID = ?";

    private static final String SQL_LOT_PROCESS =
            "SELECT JOB_NAME, SERVER_ID, PROC_ID, START_DT, END_DT, RESULT, ERR_MSG "
                    + "  FROM TB_PROCESS_HIST WHERE LOT_ID = ? ORDER BY START_DT DESC FETCH FIRST 50 ROWS ONLY";

    private static final String SQL_LOT_RECV =
            "SELECT SUBJECT, SEQ_NO, RECV_SERVER, RECV_DT, GAP_YN "
                    + "  FROM TB_RV_RECV_HIST WHERE LOT_ID = ? ORDER BY RECV_DT DESC FETCH FIRST 50 ROWS ONLY";

    private static final String SQL_NEXT_ALARM_ID =
            "SELECT 'ALM-' || TO_CHAR(SYSDATE, 'YYYYMMDD') || '-' || LPAD(SEQ_ALARM_ID.NEXTVAL, 6, '0') FROM DUAL";

    private static final String SQL_INS_ALARM =
            "INSERT INTO TB_ALARM_HIST (ALARM_ID, ALARM_CODE, OCCUR_DT, SERVER_ID, PROC_ID, LOT_ID, EQP_ID, TXID, MESSAGE, STATUS) "
                    + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEW')";

    private final DbConnectionPool pool = DbConnectionPool.getInstance();

    public List<Map<String, Object>> findAlarms(Timestamp from, int limit) throws SQLException {
        List<Map<String, Object>> list = new ArrayList<>();
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_ALARMS)) {
            ps.setTimestamp(1, from);
            ps.setInt(2, limit);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    String code = rs.getString("ALARM_CODE");
                    String[] parts = code == null ? new String[0] : code.split("-");
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("alarm_id", rs.getString("ALARM_ID"));
                    m.put("alarm_code", code);
                    m.put("level", parts.length > 1 ? parts[1] : null);
                    m.put("module", parts.length > 0 ? parts[0] : null);
                    m.put("server", rs.getString("SERVER_ID"));
                    m.put("process", rs.getString("PROC_ID"));
                    m.put("occur_time", rs.getTimestamp("OCCUR_DT"));
                    m.put("lot_id", rs.getString("LOT_ID"));
                    m.put("eqp_id", rs.getString("EQP_ID"));
                    m.put("wafer_id", null); // 이력 테이블에 Wafer 컬럼 없음 (메시지 본문 참고)
                    m.put("txid", rs.getString("TXID"));
                    m.put("message", rs.getString("MESSAGE"));
                    m.put("status", rs.getString("STATUS"));
                    list.add(m);
                }
            }
        }
        return list;
    }

    public Map<String, Object> findLotStatus(String lotId) throws SQLException {
        Map<String, Object> result = new LinkedHashMap<>();
        try (Connection conn = pool.getConnection()) {
            try (PreparedStatement ps = conn.prepareStatement(SQL_LOT)) {
                ps.setString(1, lotId);
                try (ResultSet rs = ps.executeQuery()) {
                    if (!rs.next()) {
                        return null;
                    }
                    result.put("lot_id", rs.getString("LOT_ID"));
                    result.put("eqp_id", rs.getString("EQP_ID"));
                    result.put("cell_id", rs.getString("CELL_ID"));
                    result.put("recipe_id", rs.getString("RECIPE_ID"));
                    result.put("reticle_id", rs.getString("RETICLE_ID"));
                    result.put("wafer_cnt", rs.getInt("WAFER_CNT"));
                    result.put("track_in_dt", rs.getTimestamp("TRACK_IN_DT"));
                    result.put("track_out_dt", rs.getTimestamp("TRACK_OUT_DT"));
                }
            }
            List<Map<String, Object>> process = new ArrayList<>();
            try (PreparedStatement ps = conn.prepareStatement(SQL_LOT_PROCESS)) {
                ps.setString(1, lotId);
                try (ResultSet rs = ps.executeQuery()) {
                    while (rs.next()) {
                        Map<String, Object> m = new LinkedHashMap<>();
                        m.put("job", rs.getString("JOB_NAME"));
                        m.put("server", rs.getString("SERVER_ID"));
                        m.put("process", rs.getString("PROC_ID"));
                        m.put("start_dt", rs.getTimestamp("START_DT"));
                        m.put("end_dt", rs.getTimestamp("END_DT"));
                        m.put("result", rs.getString("RESULT"));
                        m.put("err_msg", rs.getString("ERR_MSG"));
                        process.add(m);
                    }
                }
            }
            result.put("process", process);
            List<Map<String, Object>> recv = new ArrayList<>();
            try (PreparedStatement ps = conn.prepareStatement(SQL_LOT_RECV)) {
                ps.setString(1, lotId);
                try (ResultSet rs = ps.executeQuery()) {
                    while (rs.next()) {
                        Map<String, Object> m = new LinkedHashMap<>();
                        m.put("subject", rs.getString("SUBJECT"));
                        m.put("seq_no", rs.getLong("SEQ_NO"));
                        m.put("recv_server", rs.getString("RECV_SERVER"));
                        m.put("recv_dt", rs.getTimestamp("RECV_DT"));
                        m.put("gap_yn", rs.getString("GAP_YN"));
                        recv.add(m);
                    }
                }
            }
            result.put("recv", recv);
        }
        return result;
    }

    /** UI 에서 전달된 알람 저장 (server = UI 호스트) */
    public String insertUiAlarm(String code, Timestamp occurDt, String host, String process, String lotId,
                                String eqpId, String txId, String message) throws SQLException {
        try (Connection conn = pool.getConnection()) {
            String alarmId;
            try (PreparedStatement ps = conn.prepareStatement(SQL_NEXT_ALARM_ID);
                 ResultSet rs = ps.executeQuery()) {
                rs.next();
                alarmId = rs.getString(1);
            }
            try (PreparedStatement ps = conn.prepareStatement(SQL_INS_ALARM)) {
                ps.setString(1, alarmId);
                ps.setString(2, code);
                ps.setTimestamp(3, occurDt);
                ps.setString(4, host);
                ps.setString(5, process);
                ps.setString(6, lotId);
                ps.setString(7, eqpId);
                ps.setString(8, txId);
                ps.setString(9, message == null ? null : message.substring(0, Math.min(message.length(), 1000)));
                ps.executeUpdate();
            }
            conn.commit();
            return alarmId;
        }
    }
}
