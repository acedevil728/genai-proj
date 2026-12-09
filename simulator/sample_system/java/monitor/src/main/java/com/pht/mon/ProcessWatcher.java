package com.pht.mon;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.util.JvmStatsReporter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.RandomAccessFile;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

/**
 * 워커 프로세스 감시 (mon-agent, 서버마다 1개).
 * <p>
 * {RUN_DIR} 의 pid / heartbeat(.hb) / exit 파일을 주기적으로 읽어
 * <ul>
 *   <li>프로세스 종료 감지 → exit code, OOM 여부(hs_err 파일, 로그의 java.lang.OutOfMemoryError), 처리 중이던 Lot·파일 기록</li>
 *   <li>비정상 종료 시 MON-E-6010 후 자동 재기동 → 기동 확인 시 MON-W-6011
 *       (배포 등 계획 재기동은 STOP/START 이력만 남기고 알람 없음)</li>
 *   <li>heartbeat 가 hang.sec 동안 갱신되지 않으면 MON-W-6012</li>
 *   <li>마지막 GC pause 가 gc.pause.warn.ms 이상이면 MON-W-6030</li>
 * </ul>
 * 처리 중이던 Lot 은 재기동 후 자동 재처리되지 않는다 (운영자 재처리 필요).
 */
public class ProcessWatcher {

    private static final Logger log = LoggerFactory.getLogger(ProcessWatcher.class);
    private static final String RESTART_CMD = "/opt/pht/bin/pht-worker.sh";
    private static final int OOM_EXIT_CODE = 3; // -XX:+ExitOnOutOfMemoryError
    private static final int SIGTERM_EXIT_CODE = 143; // pht-worker.sh stop (배포·계획 재기동)
    private static final int LOG_TAIL_BYTES = 64 * 1024;

    private final String serverId = ConfigLoader.getServerId();
    private final Path runDir = Paths.get(JvmStatsReporter.RUN_DIR);
    private final Path logDir = Paths.get(System.getenv().getOrDefault("PHT_LOG_DIR", "/data/pht/logs"));
    private final long hangSec = ConfigLoader.getLong("hang.sec", 300L);
    private final long gcWarnMs = ConfigLoader.getLong("gc.pause.warn.ms", 5_000L);
    private final ResourceHistoryDao historyDao;
    private final Map<String, Watched> procs = new ConcurrentHashMap<>();

    /** 감시 대상 프로세스 상태 */
    private static final class Watched {
        final String procId;
        long pid;
        Heartbeat lastBeat;
        boolean down;
        long downAt;
        boolean hangAlarmed;
        boolean autoRestart;
        long lastGcSeenAt;

        Watched(String procId) {
            this.procId = procId;
        }
    }

    /** heartbeat 파일 내용 (JvmStatsReporter 가 10초마다 기록) */
    record Heartbeat(long ts, long heapUsedMb, String curLot, String curFile, long curFileSize, long lastGcPauseMs, long lastGcAt) {
    }

    public ProcessWatcher(ResourceHistoryDao historyDao) {
        this.historyDao = historyDao;
    }

    /** 감시 주기 1회 */
    public void scan() {
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(runDir, "*.pid")) {
            for (Path pidFile : ds) {
                String procId = pidFile.getFileName().toString().replace(".pid", "");
                if (procId.startsWith("mon-")) {
                    continue;
                }
                watch(procId, Long.parseLong(Files.readString(pidFile).trim()));
            }
        } catch (IOException | NumberFormatException e) {
            log.warn("Process scan failed: dir={}, cause={}", runDir, e.toString());
        }
    }

    private void watch(String procId, long pid) {
        Watched w = procs.computeIfAbsent(procId, Watched::new);
        boolean alive = ProcessHandle.of(pid).map(ProcessHandle::isAlive).orElse(false);
        if (alive) {
            if (w.down) {
                onRestart(w, pid);
            } else if (w.pid != 0 && w.pid != pid) {
                // 감시 주기 사이에 종료·기동이 끝난 경우 (배포 스크립트의 stop/start)
                recordEvent(w, "STOP", 0L, "", "", 0L);
                recordEvent(w, "START", 0L, "", "", 0L);
                w.lastBeat = null;
            }
            w.pid = pid;
            Heartbeat hb = readHeartbeat(procId);
            if (hb != null) {
                w.lastBeat = hb;
                checkHeartbeat(w);
                checkGc(w);
            }
        } else if (!w.down) {
            w.pid = pid;
            onExit(w);
        }
    }

    /**
     * 프로세스 종료 처리.
     * exit 0 / 143(SIGTERM) 은 배포·계획 재기동으로 보고 STOP 이력만 남긴다 (재기동은 배포 스크립트가 수행).
     * 그 외(OOM exit 3, kill -9 등 exit code 미상 포함)는 비정상 종료 → MON-E-6010 + 자동 재기동.
     */
    void onExit(Watched w) {
        w.down = true;
        w.downAt = System.currentTimeMillis();
        int exit = readExitCode(w.procId);
        boolean oom = exit == OOM_EXIT_CODE || hasHsErr(w) || logContainsOom(w.procId);
        String reason = oom ? "java.lang.OutOfMemoryError" : (exit < 0 ? "killed or unknown" : "exit " + exit);
        Heartbeat hb = w.lastBeat;
        String curLot = hb == null ? "" : hb.curLot();
        String curFile = hb == null ? "" : hb.curFile();
        long curFileSize = hb == null ? 0L : hb.curFileSize();
        long heap = hb == null ? 0L : hb.heapUsedMb();
        String event = oom ? "OOM" : "STOP";

        recordEvent(w, event, heap, curLot, curFile, curFileSize);

        boolean planned = exit == 0 || exit == SIGTERM_EXIT_CODE;
        if (!planned) {
            w.autoRestart = true;
            AlarmContext ctx = AlarmContext.none().proc(w.procId).lot(emptyToNull(curLot)).file(emptyToNull(curFile), curFileSize);
            AlarmManager.raise(AlarmCode.MON_PROC_ABNORMAL_EXIT, ctx,
                    "Process terminated abnormally: proc={}, exit={}, reason={}, curLot={}, curFile={}", w.procId, exit, reason, curLot, curFile);
            restart(w);
        }
    }

    private void restart(Watched w) {
        try {
            Process p = new ProcessBuilder(RESTART_CMD, "start", moduleOf(w.procId).toLowerCase(), w.procId)
                    .redirectErrorStream(true)
                    .redirectOutput(ProcessBuilder.Redirect.appendTo(logDir.resolve("mon-restart.out").toFile()))
                    .start();
            if (!p.waitFor(60, TimeUnit.SECONDS)) {
                p.destroy();
                log.warn("Restart command timeout: proc={}", w.procId);
            }
        } catch (IOException e) {
            log.error("Restart command failed: proc={}, cause={}", w.procId, e.getMessage());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    /** 기동 확인 (새 pid 가 살아 있음). 자동 재기동이면 RESTART + MON-W-6011, 계획 기동이면 START 이력만 */
    void onRestart(Watched w, long newPid) {
        long downSec = (System.currentTimeMillis() - w.downAt) / 1000L;
        boolean auto = w.autoRestart;
        w.down = false;
        w.autoRestart = false;
        w.hangAlarmed = false;
        w.lastBeat = null;
        if (!auto) {
            recordEvent(w, "START", 0L, "", "", 0L);
            return;
        }
        recordEvent(w, "RESTART", 0L, "", "", 0L);
        AlarmManager.raise(AlarmCode.MON_PROC_RESTARTED, AlarmContext.none().proc(w.procId),
                "Process restarted: proc={}, downSec={}", w.procId, downSec);
        log.debug("restarted: proc={}, oldPid={}, newPid={}", w.procId, w.pid, newPid);
    }

    void checkHeartbeat(Watched w) {
        long lastBeatSec = (System.currentTimeMillis() - w.lastBeat.ts()) / 1000L;
        if (lastBeatSec < hangSec) {
            w.hangAlarmed = false;
            return;
        }
        if (!w.hangAlarmed) {
            w.hangAlarmed = true;
            Heartbeat hb = w.lastBeat;
            recordEvent(w, "HANG", hb.heapUsedMb(), hb.curLot(), hb.curFile(), hb.curFileSize());
            AlarmManager.raise(AlarmCode.MON_PROC_HANG, AlarmContext.none().proc(w.procId).lot(emptyToNull(hb.curLot())),
                    "Process heartbeat missing: proc={}, lastBeatSec={}", w.procId, lastBeatSec);
        }
    }

    void checkGc(Watched w) {
        Heartbeat hb = w.lastBeat;
        if (hb.lastGcAt() <= w.lastGcSeenAt) {
            return;
        }
        w.lastGcSeenAt = hb.lastGcAt();
        if (hb.lastGcPauseMs() >= gcWarnMs) {
            AlarmManager.raise("MON-W-6030", AlarmContext.none().proc(w.procId).lot(emptyToNull(hb.curLot())),
                    "Long GC pause: proc={}, pauseMs={}, heapUsed={}MB", w.procId, hb.lastGcPauseMs(), hb.heapUsedMb());
        }
    }

    /** 프로세스 상태 이벤트 로그 + TB_PROC_STATUS_HIST 기록 */
    private void recordEvent(Watched w, String event, long heapUsedMb, String curLot, String curFile, long curFileSize) {
        log.info("Process event: proc={}, event={}, heapUsed={}MB, curLot={}, curFile={}", w.procId, event, heapUsedMb, curLot, curFile);
        historyDao.insertProcStatus(serverId, w.procId, moduleOf(w.procId), event, heapUsedMb,
                emptyToNull(curLot), emptyToNull(curFile), curFileSize);
    }

    /** 파일 처리 중인 워커 수 (heartbeat 의 curFile 기준) */
    public int busyCount() {
        int n = 0;
        for (Watched w : procs.values()) {
            if (!w.down && w.lastBeat != null && !w.lastBeat.curFile().isEmpty()) {
                n++;
            }
        }
        return n;
    }

    // ------------------------------------------------------------------ 파일 읽기

    private Heartbeat readHeartbeat(String procId) {
        Path hbFile = runDir.resolve(procId + ".hb");
        if (!Files.exists(hbFile)) {
            return null;
        }
        Properties p = new Properties();
        try (Reader r = Files.newBufferedReader(hbFile, StandardCharsets.UTF_8)) {
            p.load(r);
            return new Heartbeat(
                    Long.parseLong(p.getProperty("ts", "0")),
                    Long.parseLong(p.getProperty("heapUsedMb", "0")),
                    p.getProperty("curLot", ""),
                    p.getProperty("curFile", ""),
                    Long.parseLong(p.getProperty("curFileSize", "0")),
                    Long.parseLong(p.getProperty("lastGcPauseMs", "0")),
                    Long.parseLong(p.getProperty("lastGcAt", "0")));
        } catch (IOException | NumberFormatException e) {
            log.debug("heartbeat read failed: proc={}, cause={}", procId, e.toString());
            return null;
        }
    }

    /** launcher(WorkerProcessPool) 또는 pht-worker.sh 가 남긴 exit code. 없으면 -1 */
    private int readExitCode(String procId) {
        Path exitFile = runDir.resolve(procId + ".exit");
        try {
            if (Files.exists(exitFile) && Files.getLastModifiedTime(exitFile).toMillis() >= System.currentTimeMillis() - 120_000L) {
                Properties p = new Properties();
                try (Reader r = Files.newBufferedReader(exitFile, StandardCharsets.UTF_8)) {
                    p.load(r);
                }
                return Integer.parseInt(p.getProperty("exitCode", "-1").trim());
            }
        } catch (IOException | NumberFormatException e) {
            log.debug("exit file read failed: proc={}, cause={}", procId, e.toString());
        }
        return -1;
    }

    private boolean hasHsErr(Watched w) {
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(logDir, "hs_err_" + w.procId + "_" + w.pid + ".log")) {
            return ds.iterator().hasNext();
        } catch (IOException e) {
            return false;
        }
    }

    /** 프로세스 로그(.log, 표준출력 .out) 끝부분에 OutOfMemoryError 가 있는지 */
    private boolean logContainsOom(String procId) {
        for (String name : new String[]{procId + ".log", procId + ".out"}) {
            Path f = logDir.resolve(name);
            if (!Files.exists(f)) {
                continue;
            }
            try (RandomAccessFile raf = new RandomAccessFile(f.toFile(), "r")) {
                long start = Math.max(0, raf.length() - LOG_TAIL_BYTES);
                byte[] buf = new byte[(int) (raf.length() - start)];
                raf.seek(start);
                raf.readFully(buf);
                if (new String(buf, StandardCharsets.UTF_8).contains("java.lang.OutOfMemoryError")) {
                    return true;
                }
            } catch (IOException e) {
                log.debug("log tail read failed: file={}, cause={}", f, e.getMessage());
            }
        }
        return false;
    }

    private static String moduleOf(String procId) {
        int idx = procId.indexOf('-');
        return (idx > 0 ? procId.substring(0, idx) : procId).toUpperCase();
    }

    private static String emptyToNull(String s) {
        return s == null || s.isEmpty() ? null : s;
    }
}
