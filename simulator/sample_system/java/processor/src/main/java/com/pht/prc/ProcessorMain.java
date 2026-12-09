package com.pht.prc;

import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvTransportWrapper;
import com.pht.prc.api.PrcApiServer;
import com.pht.prc.batch.AggregationBatch;
import com.pht.prc.batch.BatchScheduler;
import com.pht.prc.rv.RvResultListener;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * PRC 프로세스 진입점.
 * <p>
 * 서버 역할은 prc.role (PHT-PRC-01 = PRIMARY, PHT-PRC-02 = STANDBY, TB_CONFIG 서버별 값).
 * 리스너 프로세스(prc-p01)가 RV 수신(RvResultListener), 미수신 점검 타이머, 배치 스케줄러를 맡고,
 * PRIMARY 의 리스너 프로세스는 UI 용 REST API(PrcApiServer)도 띄운다.
 * <pre>
 * 일반 기동 : java -jar pht-processor.jar
 * 수동 배치 : java -jar pht-processor.jar batch AGG_DAILY --from 2026-04-01 --to 2026-04-07   (run_batch.sh)
 * </pre>
 */
public final class ProcessorMain {

    private static final Logger log = LoggerFactory.getLogger(ProcessorMain.class);

    private static final String LISTENER_PROC = "prc-p01";
    private static final long IDLE_CHECK_INTERVAL_SEC = 60;

    private ProcessorMain() {
    }

    public static void main(String[] args) throws Exception {
        ConfigLoader.load("prc");
        String serverId = ConfigLoader.getServerId();
        String procId = ConfigLoader.getProcId();

        if (args.length > 0 && "batch".equals(args[0])) {
            runBatchOnce(args);
            return;
        }

        log.info("Processor starting: server={}, proc={}, role={}", serverId, procId, ConfigLoader.get("prc.role"));
        if (!LISTENER_PROC.equals(procId)) {
            log.info("Standby process, listener is {}: proc={}", LISTENER_PROC, procId);
            Thread.currentThread().join();
            return;
        }

        RvTransportWrapper.getInstance().open();

        RvResultListener listener = new RvResultListener();
        listener.start();

        ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor(r -> new Thread(r, "prc-idle-check"));
        timer.scheduleAtFixedRate(() -> {
            try {
                listener.checkIdle();
            } catch (RuntimeException e) {
                log.error("Idle check error: {}", e.getMessage(), e);
            }
        }, IDLE_CHECK_INTERVAL_SEC, IDLE_CHECK_INTERVAL_SEC, TimeUnit.SECONDS);

        BatchScheduler batchScheduler = new BatchScheduler(new AggregationBatch());
        batchScheduler.start();

        PrcApiServer apiServer = null;
        if (listener.isPrimary()) {
            apiServer = new PrcApiServer();
            apiServer.start();
        }

        final PrcApiServer api = apiServer;
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            log.info("Processor shutting down: proc={}", procId);
            if (api != null) {
                api.stop("shutdown");
            }
            batchScheduler.stop();
            timer.shutdownNow();
            RvTransportWrapper.getInstance().close();
        }, "prc-shutdown"));

        log.info("Processor started: server={}, proc={}, primary={}", serverId, procId, listener.isPrimary());
        Thread.currentThread().join();
    }

    /**
     * 수동 배치 실행 (재집계). 기간은 --from ~ --to (to 포함).
     * AGG_DAILY: yyyy-MM-dd, AGG_HOURLY: "yyyy-MM-dd HH"
     */
    private static void runBatchOnce(String[] args) {
        String job = args.length > 1 ? args[1] : AggregationBatch.AGG_DAILY;
        String fromArg = null;
        String toArg = null;
        for (int i = 2; i < args.length - 1; i++) {
            if ("--from".equals(args[i])) {
                fromArg = args[i + 1];
            } else if ("--to".equals(args[i])) {
                toArg = args[i + 1];
            }
        }

        LocalDateTime[] range = AggregationBatch.defaultRange(job, LocalDateTime.now());
        if (fromArg != null && toArg != null) {
            if (AggregationBatch.AGG_DAILY.equals(job)) {
                range[0] = LocalDate.parse(fromArg).atStartOfDay();
                range[1] = LocalDate.parse(toArg).plusDays(1).atStartOfDay();
            } else {
                DateTimeFormatter hourFmt = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm");
                range[0] = LocalDateTime.parse(fromArg + ":00", hourFmt);
                range[1] = LocalDateTime.parse(toArg + ":00", hourFmt).plusHours(1);
            }
        }
        log.info("Manual batch requested: job={}, from={}, to={}", job, range[0], range[1]);
        new AggregationBatch().run(job, range[0], range[1]);
    }
}
