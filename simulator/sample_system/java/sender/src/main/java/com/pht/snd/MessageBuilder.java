package com.pht.snd;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.tibco.tibrv.TibrvException;
import com.tibco.tibrv.TibrvMsg;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;

/**
 * 파싱 결과 → RV 메시지 변환.
 * <pre>
 * LOT_ID, TXID, EQP_ID, IF_ID, DATA_KIND, RECIPE_ID, PRODUCT, LAYER, RETICLE_ID,
 * PART_NO, PART_CNT, ITEM_CNT, RESEND_YN, PAYLOAD(opaque)
 * </pre>
 * PAYLOAD 는 Item(Wafer/이벤트) 1건당 1줄: {@code ITEM_SEQ|WAFER_ID|NAME=VALUE;NAME=VALUE...}
 * SEQ_NO / SEND_DT 는 발행 직전에 RvPublisher 가 넣는다.
 * 메시지 크기가 rv.max.msg.bytes 를 넘으면 Item 단위로 나눠 여러 메시지(PART_NO/PART_CNT)로 만든다.
 */
public class MessageBuilder {

    private static final Logger log = LoggerFactory.getLogger(MessageBuilder.class);

    private static final List<String> LOT_ATTRS = List.of("RECIPE_ID", "PRODUCT", "LAYER", "RETICLE_ID");

    private final int maxBytes;

    public MessageBuilder() {
        this.maxBytes = ConfigLoader.getInt("rv.max.msg.bytes");
    }

    /**
     * @return 발행할 메시지 목록. 필수 필드 누락 시 빈 목록
     */
    public List<TibrvMsg> build(SendRequest req) throws TibrvException {
        String txId = req.getTxId();
        String missing = null;
        if (isBlank(req.getLotId())) {
            missing = "LOT_ID";
        } else if (isBlank(txId)) {
            missing = "TXID";
        }
        if (missing != null) {
            AlarmContext ctx = AlarmContext.of(txId).eqp(req.getEqpId()).lot(req.getLotId());
            AlarmManager.raise(AlarmCode.SND_REQUIRED_FIELD, ctx,
                    "Required field missing: field={}, txid={}", missing, txId);
            return Collections.emptyList();
        }

        List<SendRequest.Item> items = req.getItems();
        TibrvMsg whole = newMessage(req, items, 1, 1);
        int size = whole.getByteSize();
        if (size <= maxBytes) {
            return List.of(whole);
        }

        AlarmContext ctx = AlarmContext.of(txId).eqp(req.getEqpId()).lot(req.getLotId());
        AlarmManager.raise(AlarmCode.SND_MSG_TOO_LARGE, ctx,
                "Message size exceeded, splitting: lot={}, size={}, limit={}", req.getLotId(), size, maxBytes);

        // 여유분 10% 를 두고 분할 개수 계산
        int partCnt = (int) Math.ceil(size / (maxBytes * 0.9));
        int perPart = Math.max(1, (int) Math.ceil(items.size() / (double) partCnt));
        partCnt = (int) Math.ceil(items.size() / (double) perPart);

        List<TibrvMsg> parts = new ArrayList<>(partCnt);
        for (int p = 0; p < partCnt; p++) {
            int from = p * perPart;
            int to = Math.min(items.size(), from + perPart);
            parts.add(newMessage(req, items.subList(from, to), p + 1, partCnt));
        }
        log.debug("Message split: lot={}, parts={}, perPart={}", req.getLotId(), partCnt, perPart);
        return parts;
    }

    private TibrvMsg newMessage(SendRequest req, List<SendRequest.Item> items, int partNo, int partCnt)
            throws TibrvException {
        TibrvMsg msg = new TibrvMsg();
        msg.add("LOT_ID", req.getLotId());
        msg.add("TXID", req.getTxId());
        msg.add("EQP_ID", nvl(req.getEqpId()));
        msg.add("IF_ID", nvl(req.getIfId()));
        msg.add("DATA_KIND", req.getDataKind());
        for (String attr : LOT_ATTRS) {
            String v = req.firstValue(attr);
            if (v != null) {
                msg.add(attr, v);
            }
        }
        msg.add("PART_NO", partNo);
        msg.add("PART_CNT", partCnt);
        msg.add("ITEM_CNT", items.size());
        msg.add("RESEND_YN", req.isReprocess() ? "Y" : "N");
        msg.add("PAYLOAD", encodePayload(items));
        return msg;
    }

    /** Item 목록을 PAYLOAD 바이트로 직렬화 */
    static byte[] encodePayload(List<SendRequest.Item> items) {
        StringBuilder sb = new StringBuilder(items.size() * 256);
        for (SendRequest.Item item : items) {
            sb.append(item.itemSeq()).append('|').append(nvl(item.waferId())).append('|');
            boolean first = true;
            for (Map.Entry<String, String> e : item.values().entrySet()) {
                if (LOT_ATTRS.contains(e.getKey())) {
                    continue;
                }
                if (!first) {
                    sb.append(';');
                }
                sb.append(e.getKey()).append('=').append(escape(nvl(e.getValue())));
                first = false;
            }
            sb.append('\n');
        }
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static String escape(String v) {
        return v.replace(";", "\\;").replace("\n", " ");
    }

    private static boolean isBlank(String s) {
        return s == null || s.isBlank();
    }

    private static String nvl(String s) {
        return s == null ? "" : s;
    }
}
