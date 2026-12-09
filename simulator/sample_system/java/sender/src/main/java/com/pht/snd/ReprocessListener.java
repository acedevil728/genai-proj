package com.pht.snd;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvTransportWrapper;
import com.tibco.tibrv.TibrvException;
import com.tibco.tibrv.TibrvMsg;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.List;

/**
 * 재전송 요청 수신 (FAB1.PHT.CTRL.REPROCESS).
 * <p>
 * UI(PrcApiServer 경유) 또는 PRC 가 보낸 요청을 받아 해당 Lot 의 파싱 결과를 다시 송신 큐에 넣는다.
 * 요청 필드: LOT_ID(쉼표로 여러 Lot 가능), SCOPE(ALL/TRK/SCN), REQUESTER, REQ_DT
 */
public class ReprocessListener {

    private static final Logger log = LoggerFactory.getLogger(ReprocessListener.class);

    public static final String SUBJECT = "FAB1.PHT.CTRL.REPROCESS";

    private final SendQueue sendQueue;
    private final ParseResultReader reader;
    private final int queueWarn;

    public ReprocessListener(SendQueue sendQueue, ParseResultReader reader) {
        this.sendQueue = sendQueue;
        this.reader = reader;
        this.queueWarn = ConfigLoader.getInt("send.queue.warn");
    }

    public void subscribe() throws TibrvException {
        RvTransportWrapper.getInstance().createListener(SUBJECT, (subject, msg) -> onRequest(msg));
        log.info("Reprocess listener subscribed: subject={}", SUBJECT);
    }

    void onRequest(TibrvMsg msg) {
        String lotField;
        String scope;
        String requester;
        String txId;
        try {
            lotField = str(msg, "LOT_ID");
            scope = str(msg, "SCOPE");
            requester = str(msg, "REQUESTER");
            txId = str(msg, "TXID");
        } catch (TibrvException e) {
            log.error("Invalid reprocess request message: {}", e.getMessage());
            return;
        }
        if (scope == null || scope.isBlank()) {
            scope = "ALL";
        }
        log.info("Reprocess request: lot={}, requester={}, scope={}", lotField, requester, scope);
        if (lotField == null || lotField.isBlank()) {
            return;
        }

        // 요청된 Lot 을 모두 큐에 적재 (발행 스레드가 순서대로 처리)
        for (String lotId : lotField.split(",")) {
            lotId = lotId.trim();
            if (lotId.isEmpty()) {
                continue;
            }
            List<SendRequest> targets = reader.loadByLot(lotId, scope);
            if (targets.isEmpty()) {
                AlarmContext ctx = AlarmContext.of(txId).lot(lotId);
                AlarmManager.raise(AlarmCode.SND_REPROCESS_NOT_FOUND, ctx,
                        "Reprocess target not found: lot={}, txid={}", lotId, txId);
                continue;
            }
            for (SendRequest req : targets) {
                req.setReprocess(true);
                req.setRequester(requester);
                sendQueue.offer(req);
            }
        }

        int size = sendQueue.size();
        log.info("Send queue size={}", size);
        if (size > queueWarn) {
            AlarmContext ctx = AlarmContext.of(txId);
            AlarmManager.raise(AlarmCode.SND_QUEUE_BACKLOG, ctx,
                    "Send queue backlog: size={}, limit={}", size, queueWarn);
        }
    }

    private static String str(TibrvMsg msg, String field) throws TibrvException {
        Object v = msg.get(field);
        return v == null ? null : v.toString();
    }
}
