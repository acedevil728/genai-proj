package com.pht.prc.master;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Map;

/**
 * Reticle 기준정보 검증 (TB_RETICLE). Scanner 결과에만 적용.
 */
public class ReticleValidator {

    private static final Logger log = LoggerFactory.getLogger(ReticleValidator.class);

    public record ReticleInfo(String reticleId, String product, String layer, String status) {
    }

    private final MasterCache<ReticleInfo> cache = new MasterCache<>("TB_RETICLE",
            "SELECT RETICLE_ID, PRODUCT, LAYER, STATUS FROM TB_RETICLE",
            rs -> Map.entry(rs.getString("RETICLE_ID"), new ReticleInfo(rs.getString("RETICLE_ID"),
                    rs.getString("PRODUCT"), rs.getString("LAYER"), rs.getString("STATUS"))));

    /**
     * @return 처리 계속 가능 여부 (미등록이면 false, 비활성은 경고 후 true)
     */
    public boolean validate(String reticleId, String lotId, String txId, String eqpId) {
        ReticleInfo info = cache.get(reticleId);
        AlarmContext ctx = AlarmContext.of(txId).eqp(eqpId).lot(lotId);
        if (info == null) {
            AlarmManager.raise(AlarmCode.PRC_RETICLE_NOT_FOUND, ctx,
                    "Reticle not found: reticle={}, lot={}", reticleId, lotId);
            return false;
        }
        if (!"ACTIVE".equals(info.status())) {
            AlarmManager.raise(AlarmCode.PRC_RETICLE_INACTIVE, ctx,
                    "Reticle not active: reticle={}, status={}", reticleId, info.status());
        }
        log.trace("Reticle ok: reticle={}, lot={}", reticleId, lotId);
        return true;
    }
}
