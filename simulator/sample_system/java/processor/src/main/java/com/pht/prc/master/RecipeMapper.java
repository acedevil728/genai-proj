package com.pht.prc.master;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Map;

/**
 * Recipe 기준정보 매핑 (TB_RECIPE).
 * <p>
 * 메시지의 RECIPE_ID 로 기준정보를 찾는다. 없거나 USE_YN='N' 이면 처리 불가.
 * Recipe ID 규칙: PH-{PRODUCT}-{LAYER}-{NN}
 */
public class RecipeMapper {

    private static final Logger log = LoggerFactory.getLogger(RecipeMapper.class);

    public record RecipeInfo(String recipeId, String eqpType, String product, String layer, String step, String useYn) {
    }

    private final MasterCache<RecipeInfo> cache = new MasterCache<>("TB_RECIPE",
            "SELECT RECIPE_ID, EQP_TYPE, PRODUCT, LAYER, STEP, USE_YN FROM TB_RECIPE",
            rs -> Map.entry(rs.getString("RECIPE_ID"), new RecipeInfo(rs.getString("RECIPE_ID"),
                    rs.getString("EQP_TYPE"), rs.getString("PRODUCT"), rs.getString("LAYER"),
                    rs.getString("STEP"), rs.getString("USE_YN"))));

    /**
     * @return Recipe 정보. 미등록·미사용이면 null
     */
    public RecipeInfo resolve(String recipeId, String product, String layer, String lotId, String txId) {
        RecipeInfo info = cache.get(recipeId);
        if (info == null || !"Y".equals(info.useYn())) {
            AlarmContext ctx = AlarmContext.of(txId).lot(lotId);
            AlarmManager.raise(AlarmCode.PRC_RECIPE_NOT_FOUND, ctx,
                    "Recipe not found: recipe={}, product={}, layer={}", recipeId, product, layer);
            return null;
        }
        if (product != null && !product.equals(info.product())) {
            log.warn("Recipe product differs: recipe={}, msgProduct={}, master={}", recipeId, product, info.product());
        }
        return info;
    }
}
