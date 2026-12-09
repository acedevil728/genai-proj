package com.pht.common.util;

import com.pht.common.config.ConfigLoader;
import com.sun.management.GarbageCollectionNotificationInfo;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import javax.management.Notification;
import javax.management.NotificationEmitter;
import javax.management.openmbean.CompositeData;
import java.io.IOException;
import java.io.Writer;
import java.lang.management.GarbageCollectorMXBean;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryUsage;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.Properties;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * JVM 상태 보고 + heartbeat 파일 기록.
 * <p>
 * - GC pause 가 GC_LOG_THRESHOLD_MS 이상이면 WARN 로그 (GC 이벤트 알림 기반)
 * - 1분마다 heap / thread / GC 횟수 INFO 로그
 * - 10초마다 {RUN_DIR}/{PROC_ID}.hb 에 heartbeat 기록 (MON ProcessWatcher 가 읽음).
 *   현재 처리 중인 Lot·파일, heap 사용량, 마지막 GC pause 를 함께 남겨 프로세스 종료 시 추적에 쓴다.
 */
public final class JvmStatsReporter {

    private static final Logger log = LoggerFactory.getLogger(JvmStatsReporter.class);

    public static final String RUN_DIR = System.getProperty("pht.run.dir", "/data/pht/run");
    private static final long GC_LOG_THRESHOLD_MS = 1_000L;
    private static final long STATS_INTERVAL_SEC = 60L;
    private static final long HEARTBEAT_INTERVAL_SEC = 10L;
    private static final long MB = 1024L * 1024L;

    private static volatile String curLot = "";
    private static volatile String curFile = "";
    private static volatile long curFileSize;
    private static volatile long lastGcPauseMs;
    private static volatile long lastGcAt;
    private static volatile boolean started;

    private static final ScheduledExecutorService EXEC = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "jvm-stats");
        t.setDaemon(true);
        return t;
    });

    private JvmStatsReporter() {
    }

    public static synchronized void start() {
        if (started) {
            return;
        }
        started = true;
        for (GarbageCollectorMXBean gc : ManagementFactory.getGarbageCollectorMXBeans()) {
            if (gc instanceof NotificationEmitter emitter) {
                emitter.addNotificationListener(JvmStatsReporter::onGcNotification, null, null);
            }
        }
        writePidFile();
        EXEC.scheduleAtFixedRate(JvmStatsReporter::reportStats, STATS_INTERVAL_SEC, STATS_INTERVAL_SEC, TimeUnit.SECONDS);
        EXEC.scheduleAtFixedRate(JvmStatsReporter::writeHeartbeat, 0L, HEARTBEAT_INTERVAL_SEC, TimeUnit.SECONDS);
    }

    /** 워커가 파일 처리를 시작할 때 호출 (heartbeat 에 기록) */
    public static void setCurrentWork(String lotId, String fileName, long fileSize) {
        curLot = lotId == null ? "" : lotId;
        curFile = fileName == null ? "" : fileName;
        curFileSize = fileSize;
    }

    public static void clearCurrentWork() {
        setCurrentWork(null, null, 0L);
    }

    private static void onGcNotification(Notification n, Object handback) {
        if (!GarbageCollectionNotificationInfo.GARBAGE_COLLECTION_NOTIFICATION.equals(n.getType())) {
            return;
        }
        GarbageCollectionNotificationInfo info = GarbageCollectionNotificationInfo.from((CompositeData) n.getUserData());
        if (info.getGcName().contains("Concurrent")) {
            return; // 동시 수행 단계는 stop-the-world pause 가 아님
        }
        long pauseMs = info.getGcInfo().getDuration();
        lastGcPauseMs = pauseMs;
        lastGcAt = System.currentTimeMillis();
        if (pauseMs >= GC_LOG_THRESHOLD_MS) {
            MemoryUsage heap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage();
            log.warn("GC pause {}ms ({}) heapUsed={}MB/{}MB", pauseMs, info.getGcCause(), heap.getUsed() / MB, heap.getMax() / MB);
        }
    }

    private static void reportStats() {
        try {
            MemoryUsage heap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage();
            int threads = ManagementFactory.getThreadMXBean().getThreadCount();
            long gcCount = 0;
            for (GarbageCollectorMXBean gc : ManagementFactory.getGarbageCollectorMXBeans()) {
                gcCount += Math.max(0, gc.getCollectionCount());
            }
            log.info("JVM stats: heapUsed={}MB/{}MB, threads={}, gcCount={}", heap.getUsed() / MB, heap.getMax() / MB, threads, gcCount);
        } catch (RuntimeException e) {
            log.debug("JVM stats failed: {}", e.toString());
        }
    }

    private static void writeHeartbeat() {
        MemoryUsage heap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage();
        Properties p = new Properties();
        p.setProperty("ts", String.valueOf(System.currentTimeMillis()));
        p.setProperty("pid", String.valueOf(ProcessHandle.current().pid()));
        p.setProperty("heapUsedMb", String.valueOf(heap.getUsed() / MB));
        p.setProperty("heapMaxMb", String.valueOf(heap.getMax() / MB));
        p.setProperty("curLot", curLot);
        p.setProperty("curFile", curFile);
        p.setProperty("curFileSize", String.valueOf(curFileSize));
        p.setProperty("lastGcPauseMs", String.valueOf(lastGcPauseMs));
        p.setProperty("lastGcAt", String.valueOf(lastGcAt));
        Path target = Paths.get(RUN_DIR, ConfigLoader.getProcId() + ".hb");
        Path tmp = Paths.get(RUN_DIR, ConfigLoader.getProcId() + ".hb.tmp");
        try {
            Files.createDirectories(target.getParent());
            try (Writer w = Files.newBufferedWriter(tmp, StandardCharsets.UTF_8)) {
                p.store(w, null);
            }
            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException e) {
            log.debug("heartbeat write failed: {}", e.getMessage());
        }
    }

    private static void writePidFile() {
        Path pidFile = Paths.get(RUN_DIR, ConfigLoader.getProcId() + ".pid");
        try {
            Files.createDirectories(pidFile.getParent());
            Files.writeString(pidFile, String.valueOf(ProcessHandle.current().pid()), StandardCharsets.UTF_8);
        } catch (IOException e) {
            log.warn("pid file write failed: {}", e.getMessage());
        }
    }

    public static void stop() {
        EXEC.shutdownNow();
    }
}
