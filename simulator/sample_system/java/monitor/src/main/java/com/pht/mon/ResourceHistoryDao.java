package com.pht.mon;

import com.pht.common.db.DaoSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.SQLException;
import java.sql.Timestamp;
import java.sql.Types;
import java.util.List;

/**
 * MON 이력 저장 DAO.
 * <ul>
 *   <li>TB_SERVER_RESOURCE_HIST — 서버 리소스 (1분 간격)</li>
 *   <li>TB_PROC_STATUS_HIST — 워커 프로세스 상태 이벤트 (START/STOP/RESTART/OOM/HANG)</li>
 *   <li>TB_DB_SESSION_HIST — 주목 세션 스냅샷 (ACTIVE / 열린 트랜잭션 / blocking, db.session.interval.sec 간격)</li>
 *   <li>TB_DB_SESSION_STAT — 접속 서버·모듈별 세션 수 (같은 주기)</li>
 * </ul>
 * 이력 저장 실패는 모니터링을 멈추지 않는다 (경고 로그만).
 */
public class ResourceHistoryDao extends DaoSupport {

    private static final Logger log = LoggerFactory.getLogger(ResourceHistoryDao.class);

    private static final String INSERT_RESOURCE =
            "INSERT INTO TB_SERVER_RESOURCE_HIST (SERVER_ID, SAMPLE_DT, CPU_PCT, MEM_PCT, SWAP_USED_MB, LOAD_AVG, BUSY_PROC_CNT) "
                    + "VALUES (?, SYSTIMESTAMP, ?, ?, ?, ?, ?)";

    private static final String INSERT_PROC_STATUS =
            "INSERT INTO TB_PROC_STATUS_HIST (SERVER_ID, PROC_ID, MODULE, EVENT, EVENT_DT, HEAP_USED_MB, CUR_LOT_ID, CUR_FILE, CUR_FILE_SIZE) "
                    + "VALUES (?, ?, ?, ?, SYSTIMESTAMP, ?, ?, ?, ?)";

    private static final String INSERT_SESSION =
            "INSERT INTO TB_DB_SESSION_HIST (SNAP_DT, SID, SERIAL_NO, DB_USER, CLIENT_SERVER, CLIENT_PROC_ID, MODULE, STATUS, "
                    + "LOGON_DT, LAST_CALL_SEC, SQL_ID, SQL_SUMMARY, WAIT_EVENT, BLOCKING_SID, TX_START_DT) "
                    + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TO_DATE(?, 'MM/DD/YY HH24:MI:SS'))";

    private static final String INSERT_SESSION_STAT =
            "INSERT INTO TB_DB_SESSION_STAT (SNAP_DT, CLIENT_SERVER, MODULE, SESSION_CNT, ACTIVE_CNT, INACTIVE_CNT) "
                    + "VALUES (?, ?, ?, ?, ?, ?)";

    public void insertResource(String serverId, ResourceSample s) {
        try {
            update(INSERT_RESOURCE, serverId, s.cpuPct(), s.memPct(), s.swapUsedMb(), s.loadAvg(), s.busyProc());
        } catch (SQLException e) {
            log.warn("Resource history insert failed: server={}, cause={}", serverId, e.getMessage());
        }
    }

    public void insertProcStatus(String serverId, String procId, String module, String event, long heapUsedMb,
                                 String curLot, String curFile, long curFileSize) {
        try {
            update(INSERT_PROC_STATUS, serverId, procId, module, event, heapUsedMb, curLot, curFile, curFileSize);
        } catch (SQLException e) {
            log.warn("Process status insert failed: proc={}, event={}, cause={}", procId, event, e.getMessage());
        }
    }

    public void insertSessionSnapshot(Timestamp snapDt, List<DbSessionRow> rows) {
        try {
            batch(INSERT_SESSION, rows, (ps, r) -> {
                ps.setTimestamp(1, snapDt);
                ps.setInt(2, r.sid());
                ps.setInt(3, r.serialNo());
                ps.setString(4, r.dbUser());
                ps.setString(5, r.clientServer());
                ps.setString(6, r.clientProcId());
                ps.setString(7, r.module());
                ps.setString(8, r.status());
                ps.setTimestamp(9, r.logonTime());
                ps.setLong(10, r.lastCallSec());
                ps.setString(11, r.sqlId());
                ps.setString(12, truncate(r.sqlSummary(), 200));
                ps.setString(13, r.waitEvent());
                if (r.blockingSid() == null) {
                    ps.setNull(14, Types.INTEGER);
                } else {
                    ps.setInt(14, r.blockingSid());
                }
                ps.setString(15, r.txStart());
            });
        } catch (SQLException e) {
            log.warn("Session snapshot insert failed: rows={}, cause={}", rows.size(), e.getMessage());
        }
    }

    public void insertSessionStat(Timestamp snapDt, List<DbSessionStat> stats) {
        try {
            batch(INSERT_SESSION_STAT, stats, (ps, st) -> {
                ps.setTimestamp(1, snapDt);
                ps.setString(2, st.clientServer());
                ps.setString(3, st.module());
                ps.setInt(4, st.sessionCnt());
                ps.setInt(5, st.activeCnt());
                ps.setInt(6, st.inactiveCnt());
            });
        } catch (SQLException e) {
            log.warn("Session stat insert failed: rows={}, cause={}", stats.size(), e.getMessage());
        }
    }
}
