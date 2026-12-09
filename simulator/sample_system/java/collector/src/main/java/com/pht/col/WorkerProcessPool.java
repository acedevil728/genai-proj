package com.pht.col;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.util.JvmStatsReporter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 수집 워커 프로세스 풀 (launcher 프로세스에서 동작).
 * <p>
 * 서버당 process.count(기본 16) 개의 워커 JVM 을 띄우고, 인터페이스는 IF_ID 해시로 워커에 고정 분배한다.
 * 파일 크기·처리량은 분배에 반영하지 않으므로 대용량 인터페이스가 같은 워커에 몰릴 수 있다.
 * <p>
 * 워커 종료 시 exit code 를 {RUN_DIR}/{PROC_ID}.exit 에 남긴다. 비정상 종료 감지·재기동은 MON(ProcessWatcher) 담당.
 */
public class WorkerProcessPool {

    private static final Logger log = LoggerFactory.getLogger(WorkerProcessPool.class);

    private final int processCount = ConfigLoader.getInt("process.count", 16);
    private final int maxHeapMb = ConfigLoader.getInt("process.max.heap.mb", 12_288);
    private final String logDir = System.getenv().getOrDefault("PHT_LOG_DIR", "/data/pht/logs");
    private final Map<String, Process> processes = new ConcurrentHashMap<>();

    public static String procId(int index) {
        return String.format("col-p%02d", index);
    }

    /** 인터페이스 → 워커 번호(1..processCount). IF_ID 해시 기준 고정 분배 */
    public static int assignIndex(String ifId, int processCount) {
        return Math.floorMod(ifId.hashCode(), processCount) + 1;
    }

    public static boolean isAssigned(String ifId, String procId, int processCount) {
        return procId(assignIndex(ifId, processCount)).equals(procId);
    }

    public void spawnAll() {
        int started = 0;
        for (int i = 1; i <= processCount; i++) {
            if (spawn(i)) {
                started++;
            }
        }
        log.info("Worker processes started: {}/{}", started, processCount);
    }

    /** 워커 JVM 1개 기동 */
    public boolean spawn(int index) {
        String procId = procId(index);
        List<String> cmd = new ArrayList<>();
        cmd.add(Paths.get(System.getProperty("java.home"), "bin", "java").toString());
        cmd.add("-Xms1g");
        cmd.add("-Xmx" + maxHeapMb + "m");
        cmd.add("-XX:+UseG1GC");
        cmd.add("-XX:+ExitOnOutOfMemoryError");
        cmd.add("-XX:ErrorFile=" + logDir + "/hs_err_" + procId + "_%p.log");
        cmd.add("-Dpht.run.dir=" + JvmStatsReporter.RUN_DIR);
        cmd.add("-cp");
        cmd.add(System.getProperty("java.class.path"));
        cmd.add(CollectorMain.class.getName());
        cmd.add("--worker");

        ProcessBuilder pb = new ProcessBuilder(cmd);
        pb.environment().put("SERVER_ID", ConfigLoader.getServerId());
        pb.environment().put("PROC_ID", procId);
        pb.redirectErrorStream(true);
        pb.redirectOutput(ProcessBuilder.Redirect.appendTo(new File(logDir, procId + ".out")));
        try {
            Process p = pb.start();
            processes.put(procId, p);
            p.onExit().thenAccept(ph -> onWorkerExit(procId, ph.exitValue()));
            log.info("Worker spawned: proc={}, pid={}, heap={}MB", procId, p.pid(), maxHeapMb);
            return true;
        } catch (IOException e) {
            AlarmManager.raise(AlarmCode.COL_WORKER_START_FAILED, AlarmContext.none().proc(procId),
                    "Worker process start failed: proc={}, cause={}", procId, e.getMessage());
            return false;
        }
    }

    private void onWorkerExit(String procId, int exitCode) {
        processes.remove(procId);
        Path exitFile = Paths.get(JvmStatsReporter.RUN_DIR, procId + ".exit");
        try {
            Files.writeString(exitFile, "exitCode=" + exitCode + "\nexitAt=" + System.currentTimeMillis() + "\n",
                    StandardCharsets.UTF_8);
        } catch (IOException e) {
            log.warn("exit file write failed: proc={}, cause={}", procId, e.getMessage());
        }
        log.warn("Worker exited: proc={}, exit={}", procId, exitCode);
    }

    public int aliveCount() {
        return (int) processes.values().stream().filter(Process::isAlive).count();
    }

    public int getProcessCount() {
        return processCount;
    }

    public void stopAll() {
        processes.values().forEach(Process::destroy);
    }
}
