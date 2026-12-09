package com.pht.col.dao;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DaoSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.SQLException;
import java.util.Collections;
import java.util.List;

/**
 * 파일 수집 이력 DAO (TB_FILE_COLLECT_HIST).
 * <p>
 * 이력 저장 실패는 수집 자체를 실패로 보지 않는다 (알람만 남기고 계속).
 */
public class CollectHistoryDao extends DaoSupport {

    private static final Logger log = LoggerFactory.getLogger(CollectHistoryDao.class);

    private static final String INSERT_SQL =
            "INSERT INTO TB_FILE_COLLECT_HIST (COLLECT_SEQ, IF_ID, LOT_ID, TXID, COLLECT_METHOD, FILE_NAME, FILE_SIZE, "
                    + "ATTEMPT_CNT, ELAPSED_MS, SERVER_ID, PROC_ID, COLLECT_DT, RESULT, ERR_MSG) "
                    + "VALUES (SEQ_FILE_COLLECT.NEXTVAL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, SYSTIMESTAMP, ?, ?)";

    private static final String EXISTS_SQL =
            "SELECT COUNT(*) FROM TB_FILE_COLLECT_HIST WHERE IF_ID = ? AND FILE_NAME = ? AND RESULT = 'SUCCESS'";

    /** 최근 1시간 Track-out 된 Lot 중 아직 EDI 수집 성공 이력이 없는 Lot */
    private static final String PENDING_EDI_LOTS_SQL =
            "SELECT L.LOT_ID FROM TB_LOT_HIST L "
                    + " WHERE L.EQP_ID = ? AND L.TRACK_OUT_DT >= SYSDATE - 1/24 "
                    + "   AND NOT EXISTS (SELECT 1 FROM TB_FILE_COLLECT_HIST H "
                    + "                    WHERE H.IF_ID = ? AND H.LOT_ID = L.LOT_ID AND H.RESULT = 'SUCCESS') "
                    + " ORDER BY L.TRACK_OUT_DT";

    public void insert(CollectHistory h) {
        try {
            update(INSERT_SQL, h.ifId(), h.lotId(), h.txId(), h.collectMethod(), h.fileName(), h.fileSize(),
                    h.attemptCnt(), h.elapsedMs(), ConfigLoader.getServerId(), ConfigLoader.getProcId(),
                    h.result(), truncate(h.errMsg(), 1000));
        } catch (SQLException e) {
            AlarmManager.raise(AlarmCode.COL_HIST_SAVE_FAILED, AlarmContext.of(h.txId()).lot(h.lotId()).file(h.fileName(), h.fileSize()),
                    "Collect history save failed: if={}, file={}, cause={}", h.ifId(), h.fileName(), e.getMessage());
        }
    }

    /** 이미 수집 성공한 파일인지 (중복 수집 방지) */
    public boolean isCollected(String ifId, String fileName) {
        try {
            Integer cnt = queryOne(EXISTS_SQL, rs -> rs.getInt(1), ifId, fileName);
            return cnt != null && cnt > 0;
        } catch (SQLException e) {
            // 조회 실패 시 중복 수집 쪽으로 둔다 (PRS 에서 TXID 단위로 처리)
            log.warn("Collect history lookup failed: if={}, file={}, cause={}", ifId, fileName, e.getMessage());
            return false;
        }
    }

    public List<String> findPendingEdiLots(String ifId, String eqpId) {
        try {
            return queryList(PENDING_EDI_LOTS_SQL, rs -> rs.getString(1), eqpId, ifId);
        } catch (SQLException e) {
            log.warn("Pending EDI lot lookup failed: if={}, eqp={}, cause={}", ifId, eqpId, e.getMessage());
            return Collections.emptyList();
        }
    }
}
