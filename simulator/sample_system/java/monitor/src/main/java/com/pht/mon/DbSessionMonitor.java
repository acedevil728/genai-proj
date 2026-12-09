package com.pht.mon;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * DB 세션 모니터 (mon-db, PHT-MON-01).
 * <p>
 * db.session.interval.sec(기본 300초)마다 V$SESSION 을 조회해
 * <ul>
 *   <li>장기 세션: LAST_CALL_ET >= long.session.min 분 이면서 ACTIVE 이거나, INACTIVE 인데 트랜잭션이 열려 있는 세션 → MON-W-6020
 *       (트랜잭션 없는 유휴 풀 커넥션은 정상)</li>
 *   <li>blocking 세션: 다른 세션의 BLOCKING_SESSION 으로 잡힌 세션 → MON-E-6021</li>
 *   <li>세션 수: 접속 서버·모듈별 세션 수 합계가 db.session.limit × session.warn.pct% 초과 → MON-W-6022</li>
 * </ul>
 * 주목 세션은 TB_DB_SESSION_HIST, 서버·모듈별 세션 수는 TB_DB_SESSION_STAT 에 저장한다.
 * 세션 정리(kill)는 하지 않는다 — DBA 협의 사항.
 */
public class DbSessionMonitor {

    private static final Logger log = LoggerFactory.getLogger(DbSessionMonitor.class);

    /** 주목 세션: ACTIVE / 열린 트랜잭션 / blocked / blocker */
    private static final String SESSION_SQL =
            "SELECT s.sid, s.serial#, s.username, s.machine, s.program, s.module, s.client_identifier, "
                    + "       s.status, s.logon_time, s.last_call_et, s.sql_id, s.event, s.blocking_session, "
                    + "       t.start_time AS tx_start, SUBSTR(q.sql_text, 1, 200) AS sql_text "
                    + "  FROM v$session s "
                    + "  LEFT JOIN v$transaction t ON t.addr = s.taddr "
                    + "  LEFT JOIN v$sql q ON q.sql_id = s.sql_id AND q.child_number = s.sql_child_number "
                    + " WHERE s.type = 'USER' "
                    + "   AND s.sid <> SYS_CONTEXT('USERENV', 'SID') "
                    + "   AND (s.status = 'ACTIVE' "
                    + "        OR t.addr IS NOT NULL "
                    + "        OR s.blocking_session IS NOT NULL "
                    + "        OR s.sid IN (SELECT w.blocking_session FROM v$session w WHERE w.blocking_session IS NOT NULL))";

    /** 접속 서버(machine)·모듈별 세션 수 (백그라운드 프로세스 제외) */
    private static final String STAT_SQL =
            "SELECT s.machine, s.module, COUNT(*) AS session_cnt, "
                    + "       SUM(CASE WHEN s.status = 'ACTIVE' THEN 1 ELSE 0 END) AS active_cnt, "
                    + "       SUM(CASE WHEN s.status = 'INACTIVE' THEN 1 ELSE 0 END) AS inactive_cnt "
                    + "  FROM v$session s "
                    + " WHERE s.type = 'USER' "
                    + " GROUP BY s.machine, s.module";

    private final DbConnectionPool pool = DbConnectionPool.getInstance();
    private final ResourceHistoryDao historyDao;
    private final long longSessionSec = ConfigLoader.getLong("long.session.min", 30L) * 60L;
    private final int sessionLimit = ConfigLoader.getInt("db.session.limit", 600);
    private final int sessionWarnPct = ConfigLoader.getInt("session.warn.pct", 85);

    public DbSessionMonitor(ResourceHistoryDao historyDao) {
        this.historyDao = historyDao;
    }

    /** 점검 1회 */
    public void run() {
        Timestamp snapDt = new Timestamp(System.currentTimeMillis());
        List<DbSessionRow> rows;
        List<DbSessionStat> stats;
        try (Connection conn = pool.getConnection()) {
            rows = querySessions(conn);
            stats = queryStats(conn);
        } catch (SQLException e) {
            log.warn("DB session query failed: {}", e.getMessage());
            return;
        }
        historyDao.insertSessionSnapshot(snapDt, rows);
        historyDao.insertSessionStat(snapDt, stats);

        int total = 0;
        int active = 0;
        int inactive = 0;
        for (DbSessionStat st : stats) {
            total += st.sessionCnt();
            active += st.activeCnt();
            inactive += st.inactiveCnt();
        }
        List<DbSessionRow> longSessions = rows.stream().filter(this::isLong).toList();
        Map<Integer, List<DbSessionRow>> waitersByBlocker = groupByBlocker(rows);
        log.info("Session snapshot: total={}, active={}, inactive={}, long={}, blocking={}",
                total, active, inactive, longSessions.size(), waitersByBlocker.size());

        checkLongSessions(longSessions);
        checkBlocking(rows, waitersByBlocker);
        checkSessionCount(total);
    }

    /** ACTIVE 로 오래 실행 중이거나, 트랜잭션을 연 채 오래 놀고 있는 세션 */
    private boolean isLong(DbSessionRow r) {
        if (r.lastCallSec() < longSessionSec) {
            return false;
        }
        if (r.isActive()) {
            return true;
        }
        // INACTIVE + 열린 트랜잭션 = 커밋/롤백 없이 멈춘 처리 또는 반환되지 않은 커넥션
        return "INACTIVE".equals(r.status()) && r.hasOpenTx();
    }

    void checkLongSessions(List<DbSessionRow> longSessions) {
        List<DbSessionRow> sorted = new ArrayList<>(longSessions);
        sorted.sort(Comparator.comparingLong(DbSessionRow::lastCallSec).reversed());
        for (DbSessionRow r : sorted) {
            AlarmContext ctx = AlarmContext.none().server(r.clientServer()).proc(r.clientProcId());
            AlarmManager.raise(AlarmCode.MON_DB_LONG_SESSION, ctx,
                    "Long DB session: sid={}, client={}/{}, module={}, status={}, lastCallSec={}, sql={}",
                    r.sid(), r.clientServer(), r.clientProcId(), r.module(), r.status(), r.lastCallSec(),
                    r.sqlId() != null ? r.sqlId() : "-");
        }
    }

    void checkBlocking(List<DbSessionRow> rows, Map<Integer, List<DbSessionRow>> waitersByBlocker) {
        Map<Integer, DbSessionRow> bySid = new HashMap<>();
        for (DbSessionRow r : rows) {
            bySid.put(r.sid(), r);
        }
        for (Map.Entry<Integer, List<DbSessionRow>> e : waitersByBlocker.entrySet()) {
            DbSessionRow blocker = bySid.get(e.getKey());
            String server = blocker != null ? blocker.clientServer() : "?";
            String proc = blocker != null ? blocker.clientProcId() : "?";
            String txStart = blocker != null && blocker.txStart() != null ? blocker.txStart() : "-";
            AlarmManager.raise(AlarmCode.MON_DB_BLOCKING, AlarmContext.none().server(server).proc(proc),
                    "Blocking session: blocker={}, client={}/{}, waiters={}, txStart={}", e.getKey(), server, proc, e.getValue().size(), txStart);
        }
    }

    void checkSessionCount(int total) {
        int pct = (int) Math.round(total * 100.0 / sessionLimit);
        if (pct > sessionWarnPct) {
            AlarmManager.raise(AlarmCode.MON_DB_SESSION_COUNT, AlarmContext.none(),
                    "DB session count high: total={}, limit={}, pct={}%", total, sessionLimit, pct);
        }
    }

    private Map<Integer, List<DbSessionRow>> groupByBlocker(List<DbSessionRow> rows) {
        Map<Integer, List<DbSessionRow>> map = new LinkedHashMap<>();
        for (DbSessionRow r : rows) {
            if (r.isBlocked()) {
                map.computeIfAbsent(r.blockingSid(), k -> new ArrayList<>()).add(r);
            }
        }
        return map;
    }

    private List<DbSessionRow> querySessions(Connection conn) throws SQLException {
        List<DbSessionRow> list = new ArrayList<>();
        try (PreparedStatement ps = conn.prepareStatement(SESSION_SQL);
             ResultSet rs = ps.executeQuery()) {
            while (rs.next()) {
                String clientId = rs.getString("client_identifier");
                String machine = rs.getString("machine");
                String clientServer = hostOf(machine);
                String clientProc = rs.getString("program");
                if (clientId != null && clientId.contains("/")) {
                    // 커넥션 풀이 설정한 "서버/프로세스" (예: PHT-PRS-02/prs-p07)
                    clientServer = clientId.substring(0, clientId.indexOf('/'));
                    clientProc = clientId.substring(clientId.indexOf('/') + 1);
                }
                int blocking = rs.getInt("blocking_session");
                Integer blockingSid = rs.wasNull() ? null : blocking;
                list.add(new DbSessionRow(
                        rs.getInt("sid"), rs.getInt("serial#"), rs.getString("username"),
                        clientServer, clientProc, machine, rs.getString("program"), rs.getString("module"),
                        rs.getString("status"), rs.getTimestamp("logon_time"), rs.getLong("last_call_et"),
                        rs.getString("sql_id"), rs.getString("sql_text"), rs.getString("event"),
                        blockingSid, rs.getString("tx_start")));
            }
        }
        return list;
    }

    private List<DbSessionStat> queryStats(Connection conn) throws SQLException {
        List<DbSessionStat> list = new ArrayList<>();
        try (PreparedStatement ps = conn.prepareStatement(STAT_SQL);
             ResultSet rs = ps.executeQuery()) {
            while (rs.next()) {
                list.add(new DbSessionStat(hostOf(rs.getString("machine")), rs.getString("module"),
                        rs.getInt("session_cnt"), rs.getInt("active_cnt"), rs.getInt("inactive_cnt")));
            }
        }
        return list;
    }

    /** "pht-prs-02.fab1.local" → "PHT-PRS-02" */
    private static String hostOf(String machine) {
        if (machine == null) {
            return null;
        }
        int dot = machine.indexOf('.');
        return (dot > 0 ? machine.substring(0, dot) : machine).toUpperCase();
    }
}
