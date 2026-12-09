package com.pht.prc.judge;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.prc.master.MasterCache;
import com.pht.prc.rv.ResultMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 공정 파라미터 Spec 판정 (TB_RECIPE_SPEC: RECIPE_ID, PARAM_NAME, TARGET, LSL, USL).
 * <p>
 * LSL &lt;= value &lt;= USL 이면 OK, 벗어나면 OOS. Spec 은 5분 캐시.
 */
public class SpecJudge {

    private static final Logger log = LoggerFactory.getLogger(SpecJudge.class);

    public record Spec(String recipeId, String paramName, double target, double lsl, double usl) {
    }

    /** 데이터 종류별 판정 대상: 메시지 값 이름 → Spec PARAM_NAME */
    private static final Map<String, Map<String, String>> JUDGE_PARAMS = Map.of(
            "SUMMARY", linked("SPIN_RPM", "SPIN_RPM", "SOFT_BAKE_TEMP", "SOFT_BAKE_TEMP", "PEB_TEMP", "PEB_TEMP",
                    "FILM_THICK", "FILM_THICK", "FILM_UNIFORMITY", "FILM_UNIFORMITY"),
            "RESULT", linked("Dose", "DOSE", "FocusOffset", "FOCUS", "OverlayX", "OVERLAY_X", "OverlayY", "OVERLAY_Y"));

    private final MasterCache<Spec> specCache = new MasterCache<>("TB_RECIPE_SPEC",
            "SELECT RECIPE_ID, PARAM_NAME, TARGET, LSL, USL FROM TB_RECIPE_SPEC",
            rs -> Map.entry(rs.getString("RECIPE_ID") + "|" + rs.getString("PARAM_NAME"),
                    new Spec(rs.getString("RECIPE_ID"), rs.getString("PARAM_NAME"),
                            rs.getDouble("TARGET"), rs.getDouble("LSL"), rs.getDouble("USL"))));

    /**
     * Lot(메시지) 단위 판정.
     */
    public List<JudgeResult> judge(ResultMessage m, String recipeId) {
        List<JudgeResult> results = new ArrayList<>();
        Map<String, String> params = JUDGE_PARAMS.get(m.dataKind());
        if (params == null) {
            return results;
        }
        String lotId = m.lotId();
        int oos = 0;
        int judgedParams = 0;

        for (Map.Entry<String, String> p : params.entrySet()) {
            Spec spec = loadSpec(recipeId, p.getValue(), m);
            if (spec == null) {
                continue;
            }
            judgedParams++;
            for (ResultMessage.Item item : m.items()) {
                String waferId = item.waferId();
                String raw = item.values().get(p.getKey());
                if (raw == null || raw.isBlank()) {
                    AlarmContext ctx = AlarmContext.of(m.txId()).eqp(m.eqpId()).lot(lotId).wafer(waferId);
                    AlarmManager.raise("PRC-E-4055", ctx,
                            "Judge value null: lot={}, wafer={}, param={}", lotId, waferId, spec.paramName());
                    continue;
                }
                double value = Double.parseDouble(raw);
                if (value < spec.lsl() || value > spec.usl()) {
                    oos++;
                    AlarmContext ctx = AlarmContext.of(m.txId()).eqp(m.eqpId()).lot(lotId).wafer(waferId);
                    AlarmManager.raise(AlarmCode.PRC_SPEC_OUT, ctx,
                            "Spec out: lot={}, wafer={}, param={}, value={}, lsl={}, usl={}", lotId, waferId, spec.paramName(), value, spec.lsl(), spec.usl());
                    results.add(new JudgeResult(waferId, spec.paramName(), value, "OOS"));
                } else {
                    results.add(new JudgeResult(waferId, spec.paramName(), value, "OK"));
                }
            }
        }
        log.info("Judge summary: lot={}, params={}, oos={}", lotId, judgedParams, oos);
        return results;
    }

    /**
     * Spec 조회. 미정의면 알람 후 null (해당 파라미터는 판정 생략).
     */
    Spec loadSpec(String recipeId, String paramName, ResultMessage m) {
        Spec spec = specCache.get(recipeId + "|" + paramName);
        if (spec == null) {
            AlarmContext ctx = AlarmContext.of(m.txId()).eqp(m.eqpId()).lot(m.lotId());
            AlarmManager.raise(AlarmCode.PRC_SPEC_NOT_DEFINED, ctx,
                    "Spec not defined: recipe={}, param={}", recipeId, paramName);
        }
        return spec;
    }

    private static Map<String, String> linked(String... kv) {
        Map<String, String> m = new LinkedHashMap<>();
        for (int i = 0; i < kv.length; i += 2) {
            m.put(kv[i], kv[i + 1]);
        }
        return m;
    }
}
