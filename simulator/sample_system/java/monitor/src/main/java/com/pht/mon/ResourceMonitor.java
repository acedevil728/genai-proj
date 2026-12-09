package com.pht.mon;

import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 서버 리소스 수집 (mon-agent, 서버마다 1개).
 * <p>
 * sample.interval.sec(기본 60초)마다 /proc 에서 CPU·메모리·swap·load 를 읽어
 * 로그(sourcetype=pht:mon)와 TB_SERVER_RESOURCE_HIST 에 남기고 임계값을 점검한다.
 * busyProc 는 heartbeat 기준 파일 처리 중인 워커 수다 (ProcessWatcher).
 */
public class ResourceMonitor {

    private static final Logger log = LoggerFactory.getLogger(ResourceMonitor.class);
    private static final Path PROC_STAT = Paths.get("/proc/stat");
    private static final Path PROC_MEMINFO = Paths.get("/proc/meminfo");
    private static final Path PROC_LOADAVG = Paths.get("/proc/loadavg");

    private final String serverId = ConfigLoader.getServerId();
    private final ThresholdChecker thresholdChecker;
    private final ProcessWatcher processWatcher;
    private final ResourceHistoryDao historyDao;

    private long prevTotal;
    private long prevIdle;

    public ResourceMonitor(ThresholdChecker thresholdChecker, ProcessWatcher processWatcher, ResourceHistoryDao historyDao) {
        this.thresholdChecker = thresholdChecker;
        this.processWatcher = processWatcher;
        this.historyDao = historyDao;
    }

    /** 샘플 1회 */
    public void sample() {
        try {
            double cpu = readCpuPct();
            Map<String, Long> mem = readMemInfoKb();
            long memTotalKb = mem.getOrDefault("MemTotal", 0L);
            long memAvailKb = mem.getOrDefault("MemAvailable", 0L);
            long swapUsedKb = mem.getOrDefault("SwapTotal", 0L) - mem.getOrDefault("SwapFree", 0L);
            double memPct = memTotalKb == 0 ? 0.0 : (memTotalKb - memAvailKb) * 100.0 / memTotalKb;
            double load = readLoadAvg();
            int busy = processWatcher.busyCount();

            ResourceSample s = new ResourceSample(round1(cpu), round1(memPct), memTotalKb / 1024, swapUsedKb / 1024, load, busy);
            log.info("Resource sample: cpu={}%, mem={}%, swapUsed={}MB, load={}, busyProc={}",
                    s.cpuPct(), s.memPct(), s.swapUsedMb(), s.loadAvg(), s.busyProc());
            historyDao.insertResource(serverId, s);
            thresholdChecker.check(s);
        } catch (IOException | RuntimeException e) {
            log.warn("Resource sample failed: {}", e.toString());
        }
    }

    /** /proc/stat 첫 줄 기준 직전 샘플 대비 CPU 사용률 */
    private double readCpuPct() throws IOException {
        String line = Files.readAllLines(PROC_STAT, StandardCharsets.US_ASCII).get(0);
        String[] f = line.trim().split("\\s+");
        long total = 0;
        for (int i = 1; i < f.length; i++) {
            total += Long.parseLong(f[i]);
        }
        long idle = Long.parseLong(f[4]) + (f.length > 5 ? Long.parseLong(f[5]) : 0L); // idle + iowait
        long dTotal = total - prevTotal;
        long dIdle = idle - prevIdle;
        boolean first = prevTotal == 0;
        prevTotal = total;
        prevIdle = idle;
        if (first || dTotal <= 0) {
            return 0.0;
        }
        return (dTotal - dIdle) * 100.0 / dTotal;
    }

    private Map<String, Long> readMemInfoKb() throws IOException {
        List<String> lines = Files.readAllLines(PROC_MEMINFO, StandardCharsets.US_ASCII);
        Map<String, Long> map = new HashMap<>();
        for (String line : lines) {
            int idx = line.indexOf(':');
            if (idx < 0) {
                continue;
            }
            String[] v = line.substring(idx + 1).trim().split("\\s+");
            map.put(line.substring(0, idx), Long.parseLong(v[0]));
        }
        return map;
    }

    private double readLoadAvg() throws IOException {
        String s = Files.readString(PROC_LOADAVG, StandardCharsets.US_ASCII).trim();
        return Double.parseDouble(s.split("\\s+")[0]);
    }

    private static double round1(double v) {
        return Math.round(v * 10.0) / 10.0;
    }
}
