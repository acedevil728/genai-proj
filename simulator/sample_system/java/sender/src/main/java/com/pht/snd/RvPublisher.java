package com.pht.snd;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvTransportWrapper;
import com.tibco.tibrv.TibrvMsg;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Collections;
import java.util.List;

/**
 * 파싱 결과를 RV 로 발행한다.
 * <p>
 * 메시지마다 subject 별 SEQ_NO 를 붙이고 (재전송이면 원래 SEQ_NO 재사용, RESEND_YN=Y) LOT_ID·TXID 를 함께 넣어 수신 측이 유실·중복을 검사할 수 있게 한다.
 * 발행 결과는 TB_RV_SEND_HIST 에 남긴다.
 * <p>
 * 주의: RV 는 non-buffered(신뢰 전송 미보장) 방식이다. send() 가 예외 없이 끝나도 메시지를 로컬 rvd 에 넘긴 것까지만
 * 보장되며, 수신 측 도달은 보장되지 않는다. 수신 측 큐 적체·네트워크 문제로 유실되면 송신 이력은 OK 로 남는다.
 */
public class RvPublisher {

    private static final Logger log = LoggerFactory.getLogger(RvPublisher.class);

    private static final DateTimeFormatter DT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss.SSS");

    private final RvTransportWrapper transport = RvTransportWrapper.getInstance();
    private final SequenceGenerator sequenceGenerator;
    private final MessageBuilder messageBuilder;
    private final SendHistoryDao historyDao;
    private final long publishWarnMs;

    public RvPublisher(SequenceGenerator sequenceGenerator, MessageBuilder messageBuilder, SendHistoryDao historyDao) {
        this.sequenceGenerator = sequenceGenerator;
        this.messageBuilder = messageBuilder;
        this.historyDao = historyDao;
        this.publishWarnMs = ConfigLoader.getLong("rv.publish.warn.ms");
    }

    /**
     * @return 모든 파트 발행 성공 여부
     */
    public boolean publish(SendRequest req) {
        String subject = req.subject();
        String lotId = req.getLotId();
        String txId = req.getTxId();

        List<TibrvMsg> parts;
        try {
            parts = messageBuilder.build(req);
        } catch (Exception e) {
            log.error("Message build failed: lot={}, txid={}, cause={}", lotId, txId, e.getMessage(), e);
            return false;
        }
        if (parts.isEmpty()) {
            return false;
        }

        // 재전송은 최초 송신 때의 SEQ_NO 를 그대로 사용 (수신 측에서는 중복 수신으로 보임)
        boolean resend = req.isReprocess();
        List<Long> originalSeqs = resend
                ? historyDao.findOriginalSeqs(subject, txId, lotId) : Collections.emptyList();

        for (int i = 0; i < parts.size(); i++) {
            TibrvMsg msg = parts.get(i);
            long seq = i < originalSeqs.size() ? originalSeqs.get(i) : sequenceGenerator.next(subject);
            int size = 0;
            try {
                msg.add("SEQ_NO", seq);
                msg.add("SEND_DT", LocalDateTime.now().format(DT));
                size = msg.getByteSize();

                long t0 = System.currentTimeMillis();
                transport.send(subject, msg);
                long elapsed = System.currentTimeMillis() - t0;

                if (elapsed > publishWarnMs) {
                    AlarmContext ctx = AlarmContext.of(txId).eqp(req.getEqpId()).lot(lotId);
                    AlarmManager.raise("SND-W-3003", ctx,
                            "Publish latency high: subject={}, elapsed={}ms", subject, elapsed);
                }
                log.info("Published: subject={}, seq={}, lot={}, txid={}, size={}", subject, seq, lotId, txId, size);
                historyDao.insert(subject, seq, lotId, txId, size, "OK", null, resend);
            } catch (Exception e) {
                AlarmContext ctx = AlarmContext.of(txId).eqp(req.getEqpId()).lot(lotId);
                AlarmManager.raise(AlarmCode.SND_PUBLISH_FAILED, ctx,
                        "RV publish failed: subject={}, seq={}, lot={}, cause={}", subject, seq, lotId, e.getMessage());
                historyDao.insert(subject, seq, lotId, txId, size, "FAIL", e.getMessage(), resend);
                return false;
            }
        }
        return true;
    }
}
