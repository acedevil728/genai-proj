package com.pht.col;

import com.pht.col.dao.CollectHistoryDao;
import com.pht.col.edi.HttpEdiCollector;
import com.pht.col.ftp.FtpCollector;
import com.pht.col.ssh.SshEventCollector;
import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.TimeUnit;

/**
 * 인터페이스별 수집 주기 스케줄러 (워커 프로세스 1개 안에서 동작).
 * <p>
 * 주기마다 수집 작업을 작업 스레드에 넘긴다. 같은 인터페이스의 이전 주기가 아직 끝나지 않았으면
 * (대용량 파일 전송, 안정화 대기 등) 이번 주기는 건너뛰고 COL-W-1301.
 */
public class CollectScheduler {

    private static final Logger log = LoggerFactory.getLogger(CollectScheduler.class);

    /** 데이터 종류별 수집 주기 (초) */
    private static final Map<String, Long> INTERVAL_SEC = Map.of(
            "SUMMARY", 60L,
            "RESULT", 60L,
            "PARAM", 60L,
            "EVENT", 300L);

    private final ScheduledExecutorService ticker = Executors.newSingleThreadScheduledExecutor(r -> new Thread(r, "collect-ticker"));
    private final ExecutorService workers;
    private final Map<String, Long> runningSince = new ConcurrentHashMap<>();

    private final FtpCollector ftpCollector;
    private final HttpEdiCollector ediCollector;
    private final SshEventCollector sshCollector;

    public CollectScheduler(int workerThreads, CollectHistoryDao historyDao) {
        this.workers = Executors.newFixedThreadPool(Math.max(2, workerThreads), r -> new Thread(r, "collect-worker"));
        this.ftpCollector = new FtpCollector(historyDao);
        this.ediCollector = new HttpEdiCollector(historyDao);
        this.sshCollector = new SshEventCollector(historyDao);
    }

    public void start(List<InterfaceConfig> interfaces) {
        for (InterfaceConfig cfg : interfaces) {
            long interval = INTERVAL_SEC.getOrDefault(cfg.getDataKind(), 60L);
            long initialDelay = ThreadLocalRandom.current().nextLong(1, Math.max(2, interval));
            ticker.scheduleAtFixedRate(() -> runCycle(cfg), initialDelay, interval, TimeUnit.SECONDS);
            log.info("Collect scheduled: {} interval={}s", cfg, interval);
        }
    }

    /** 수집 주기 1회. 이전 주기가 진행 중이면 건너뜀 */
    void runCycle(InterfaceConfig cfg) {
        long now = System.currentTimeMillis();
        Long since = runningSince.putIfAbsent(cfg.getIfId(), now);
        if (since != null) {
            AlarmManager.raise(AlarmCode.COL_CYCLE_DELAYED, AlarmContext.none().eqp(cfg.getEqpId()),
                    "Collect cycle delayed: if={}, previousRunning={}s", cfg.getIfId(), (now - since) / 1000L);
            return;
        }
        workers.execute(() -> {
            try {
                log.info("Collect cycle start: if={}, method={}", cfg.getIfId(), cfg.getCollectMethod());
                switch (cfg.getCollectMethod()) {
                    case "FTP" -> ftpCollector.collect(cfg);
                    case "HTTP" -> ediCollector.collect(cfg);
                    case "SSH" -> sshCollector.collect(cfg);
                    default -> log.warn("Unknown collect method: if={}, method={}", cfg.getIfId(), cfg.getCollectMethod());
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            } catch (RuntimeException e) {
                log.error("Collect cycle error: if={}", cfg.getIfId(), e);
            } finally {
                runningSince.remove(cfg.getIfId());
            }
        });
    }

    public void shutdown() {
        ticker.shutdownNow();
        workers.shutdown();
        try {
            if (!workers.awaitTermination(60, TimeUnit.SECONDS)) {
                workers.shutdownNow();
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
