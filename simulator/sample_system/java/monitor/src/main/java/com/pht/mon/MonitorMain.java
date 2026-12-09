package com.pht.mon;

import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import com.pht.common.rv.RvTransportWrapper;
import com.pht.common.util.JvmStatsReporter;
import com.tibco.tibrv.TibrvException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * MON 기동 진입점.
 * <ul>
 *   <li>PROC_ID=mon-agent (모든 서버): 리소스 샘플링(ResourceMonitor) + 워커 프로세스 감시(ProcessWatcher)</li>
 *   <li>PROC_ID=mon-db (PHT-MON-01): DB 세션 모니터(DbSessionMonitor)</li>
 * </ul>
 */
public final class MonitorMain {

    private static final Logger log = LoggerFactory.getLogger(MonitorMain.class);
    private static final long PROCESS_SCAN_SEC = 10L;

    private MonitorMain() {
    }

    public static void main(String[] args) {
        ConfigLoader.load("mon");
        String serverId = ConfigLoader.getServerId();
        String procId = ConfigLoader.getProcId();
        JvmStatsReporter.start();
        try {
            RvTransportWrapper.getInstance().open();
        } catch (TibrvException e) {
            log.error("RV open failed, continue without alarm broadcast: {}", e.getMessage());
        }

        ResourceHistoryDao historyDao = new ResourceHistoryDao();
        ScheduledExecutorService scheduler = Executors.newScheduledThreadPool(2, r -> new Thread(r, "mon-scheduler"));

        if ("mon-db".equals(procId)) {
            DbSessionMonitor sessionMonitor = new DbSessionMonitor(historyDao);
            long interval = ConfigLoader.getLong("db.session.interval.sec", 300L);
            scheduler.scheduleWithFixedDelay(guard(sessionMonitor::run, "db-session"), 10L, interval, TimeUnit.SECONDS);
            log.info("DB session monitor started: server={}, interval={}s", serverId, interval);
        } else {
            ProcessWatcher watcher = new ProcessWatcher(historyDao);
            ResourceMonitor resourceMonitor = new ResourceMonitor(new ThresholdChecker(serverId), watcher, historyDao);
            long interval = ConfigLoader.getLong("sample.interval.sec", 60L);
            scheduler.scheduleWithFixedDelay(guard(watcher::scan, "process-scan"), 5L, PROCESS_SCAN_SEC, TimeUnit.SECONDS);
            scheduler.scheduleAtFixedRate(guard(resourceMonitor::sample, "resource-sample"), interval, interval, TimeUnit.SECONDS);
            log.info("Resource agent started: server={}, sampleInterval={}s, processScan={}s", serverId, interval, PROCESS_SCAN_SEC);
        }

        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            log.info("Monitor stopping: proc={}", procId);
            scheduler.shutdownNow();
            AlarmManager.shutdown(5_000L);
            RvTransportWrapper.getInstance().close();
            DbConnectionPool.getInstance().shutdown();
            JvmStatsReporter.stop();
        }, "mon-shutdown"));
    }

    /** 예외로 주기 작업이 멈추지 않도록 감싼다 (ScheduledExecutor 는 예외 시 이후 실행을 중단) */
    private static Runnable guard(Runnable task, String name) {
        return () -> {
            try {
                task.run();
            } catch (RuntimeException e) {
                log.error("Monitor task failed: task={}", name, e);
            }
        };
    }
}
