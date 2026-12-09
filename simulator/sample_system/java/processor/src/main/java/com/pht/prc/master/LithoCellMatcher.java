package com.pht.prc.master;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.prc.store.ProcessHistoryDao;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Map;

/**
 * Litho Cell 매칭 (TB_EQUIPMENT.CELL_ID).
 * <p>
 * Track 1대 + Scanner 1대가 한 Cell 이다. 설비의 Cell 을 찾고,
 * 같은 Lot 의 Track Summary 웨이퍼 수와 Scanner Result 웨이퍼 수를 비교한다
 * (두 메시지 중 나중에 들어온 쪽에서 비교).
 */
public class LithoCellMatcher {

    private static final Logger log = LoggerFactory.getLogger(LithoCellMatcher.class);

    public record EquipmentInfo(String eqpId, String eqpType, String cellId, String useYn) {
    }

    private final MasterCache<EquipmentInfo> cache = new MasterCache<>("TB_EQUIPMENT",
            "SELECT EQP_ID, EQP_TYPE, CELL_ID, USE_YN FROM TB_EQUIPMENT",
            rs -> Map.entry(rs.getString("EQP_ID"), new EquipmentInfo(rs.getString("EQP_ID"),
                    rs.getString("EQP_TYPE"), rs.getString("CELL_ID"), rs.getString("USE_YN"))));

    private final ProcessHistoryDao historyDao;

    public LithoCellMatcher(ProcessHistoryDao historyDao) {
        this.historyDao = historyDao;
    }

    /**
     * @param waferCnt 이번 메시지의 웨이퍼 수 (Scanner 는 노광된 웨이퍼만 포함)
     * @return Cell ID. 설비의 Cell 이 없으면 null
     */
    public String match(String lotId, String eqpId, int waferCnt, String txId) {
        EquipmentInfo eqp = cache.get(eqpId);
        if (eqp == null || eqp.cellId() == null) {
            AlarmContext ctx = AlarmContext.of(txId).eqp(eqpId).lot(lotId);
            AlarmManager.raise(AlarmCode.PRC_CELL_NOT_FOUND, ctx,
                    "Litho cell not found: eqp={}", eqpId);
            return null;
        }

        boolean isTrack = "TRACK".equals(eqp.eqpType());
        String partnerEqp = partnerOf(eqp);
        if (partnerEqp != null) {
            int partnerCnt = historyDao.countWafers(lotId, partnerEqp);
            if (partnerCnt > 0) {
                int trackCnt = isTrack ? waferCnt : partnerCnt;
                int scannerCnt = isTrack ? partnerCnt : waferCnt;
                if (trackCnt != scannerCnt) {
                    AlarmContext ctx = AlarmContext.of(txId).eqp(eqpId).lot(lotId);
                    AlarmManager.raise(AlarmCode.PRC_CELL_WAFER_MISMATCH, ctx,
                            "Cell wafer count mismatch: lot={}, track={}, scanner={}", lotId, trackCnt, scannerCnt);
                }
            }
        }
        log.trace("Cell matched: lot={}, eqp={}, cell={}", lotId, eqpId, eqp.cellId());
        return eqp.cellId();
    }

    /** 같은 Cell 의 상대 설비 (Track ↔ Scanner) */
    private String partnerOf(EquipmentInfo eqp) {
        for (EquipmentInfo e : cache.all().values()) {
            if (eqp.cellId().equals(e.cellId()) && !eqp.eqpId().equals(e.eqpId())
                    && !eqp.eqpType().equals(e.eqpType()) && "Y".equals(e.useYn())) {
                return e.eqpId();
            }
        }
        return null;
    }
}
