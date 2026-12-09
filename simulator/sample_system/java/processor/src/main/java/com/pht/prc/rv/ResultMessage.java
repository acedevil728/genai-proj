package com.pht.prc.rv;

import com.tibco.tibrv.TibrvException;
import com.tibco.tibrv.TibrvMsg;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * SND 가 발행한 결과 메시지 (TRK.SUMMARY / SCN.RESULT / *.EVENT).
 * <p>
 * PAYLOAD 는 Item 1건당 1줄: {@code ITEM_SEQ|WAFER_ID|NAME=VALUE;NAME=VALUE...}
 */
public record ResultMessage(String subject, long seqNo, String lotId, String txId, String eqpId, String ifId,
                            String dataKind, String recipeId, String product, String layer, String reticleId,
                            int partNo, int partCnt, boolean resend, List<Item> items) {

    /** Wafer(또는 이벤트) 1건 */
    public record Item(int itemSeq, String waferId, Map<String, String> values) {
    }

    public static ResultMessage from(String subject, TibrvMsg msg) throws TibrvException {
        Object payload = msg.get("PAYLOAD");
        List<Item> items = payload instanceof byte[] bytes ? decode(bytes) : new ArrayList<>();
        return new ResultMessage(subject,
                toLong(msg.get("SEQ_NO")),
                str(msg, "LOT_ID"),
                str(msg, "TXID"),
                str(msg, "EQP_ID"),
                str(msg, "IF_ID"),
                str(msg, "DATA_KIND"),
                str(msg, "RECIPE_ID"),
                str(msg, "PRODUCT"),
                str(msg, "LAYER"),
                str(msg, "RETICLE_ID"),
                (int) toLong(msg.get("PART_NO")),
                (int) toLong(msg.get("PART_CNT")),
                "Y".equals(str(msg, "RESEND_YN")),
                items);
    }

    static List<Item> decode(byte[] payload) {
        List<Item> items = new ArrayList<>();
        String text = new String(payload, StandardCharsets.UTF_8);
        for (String line : text.split("\n")) {
            if (line.isEmpty()) {
                continue;
            }
            String[] head = line.split("\\|", 3);
            if (head.length < 3) {
                continue;
            }
            Map<String, String> values = new LinkedHashMap<>();
            for (String kv : head[2].split("(?<!\\\\);")) {
                int eq = kv.indexOf('=');
                if (eq > 0) {
                    values.put(kv.substring(0, eq), kv.substring(eq + 1).replace("\\;", ";"));
                }
            }
            items.add(new Item(Integer.parseInt(head[0]), head[1], values));
        }
        return items;
    }

    public int waferCount() {
        return (int) items.stream().map(Item::waferId).filter(w -> w != null && !w.isEmpty()).distinct().count();
    }

    private static String str(TibrvMsg msg, String field) throws TibrvException {
        Object v = msg.get(field);
        return v == null ? null : v.toString();
    }

    private static long toLong(Object v) {
        if (v instanceof Number n) {
            return n.longValue();
        }
        return v == null ? 0L : Long.parseLong(v.toString());
    }
}
