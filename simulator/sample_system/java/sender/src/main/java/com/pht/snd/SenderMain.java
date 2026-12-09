package com.pht.snd;

import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvTransportWrapper;
import com.tibco.tibrv.TibrvException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * SND 프로세스 진입점.
 * <p>
 * subject 별 SEQ_NO 순서를 지키기 위해 RV 발행은 발행 프로세스(snd-p01) 한 곳에서만 한다.
 * 나머지 프로세스는 대기 상태로 떠 있다가 p01 장애 시 운영자가 PUBLISH_PROC 을 바꿔 재기동한다.
 * <pre>
 * SERVER_ID=PHT-SND-01 PROC_ID=snd-p01 java -jar pht-sender.jar
 * </pre>
 */
public final class SenderMain {

    private static final Logger log = LoggerFactory.getLogger(SenderMain.class);

    private static final String PUBLISH_PROC = "snd-p01";
    private static final long POLL_INTERVAL_SEC = 3;
    private static final int POLL_LIMIT = 200;

    private SenderMain() {
    }

    public static void main(String[] args) throws InterruptedException, TibrvException {
        ConfigLoader.load("snd");
        String procId = ConfigLoader.getProcId();
        log.info("Sender starting: server={}, proc={}", ConfigLoader.getServerId(), procId);

        if (!PUBLISH_PROC.equals(procId)) {
            log.info("Standby process, publisher is {}: proc={}", PUBLISH_PROC, procId);
            Thread.currentThread().join();
            return;
        }

        RvTransportWrapper.getInstance().open(); // 발행 프로세스는 RV 없이 기동하지 않음

        SendHistoryDao historyDao = new SendHistoryDao();
        RvPublisher publisher = new RvPublisher(new SequenceGenerator(), new MessageBuilder(), historyDao);
        SendQueue sendQueue = new SendQueue(publisher);
        ParseResultReader reader = new ParseResultReader();
        ReprocessListener reprocessListener = new ReprocessListener(sendQueue, reader);

        sendQueue.start();
        reprocessListener.subscribe();

        // 신규 파싱 결과 폴링 → 송신 큐 적재
        Set<String> inFlight = new HashSet<>();
        ScheduledExecutorService ses = Executors.newSingleThreadScheduledExecutor(r -> new Thread(r, "snd-poll"));
        ses.scheduleWithFixedDelay(() -> {
            try {
                for (String txId : reader.findUnsentTxIds(POLL_LIMIT)) {
                    if (!inFlight.add(txId)) {
                        continue; // 이미 큐에 넣었고 송신 이력이 아직 없는 TXID
                    }
                    for (SendRequest req : reader.loadByTxId(txId)) {
                        sendQueue.offer(req);
                    }
                }
                if (inFlight.size() > 50_000) {
                    inFlight.clear();
                }
            } catch (RuntimeException e) {
                log.error("Poll cycle error: {}", e.getMessage(), e);
            }
        }, 5, POLL_INTERVAL_SEC, TimeUnit.SECONDS);

        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            log.info("Sender shutting down: queue={}", sendQueue.size());
            ses.shutdownNow();
            sendQueue.stop();
        }, "snd-shutdown"));

        log.info("Sender started: proc={}", procId);
        Thread.currentThread().join();
    }
}
