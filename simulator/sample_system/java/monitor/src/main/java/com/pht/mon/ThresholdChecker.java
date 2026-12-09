package com.pht.mon;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.HashMap;
import java.util.Map;

/**
 * 리소스 임계값 점검.
 * <p>
 * - CPU: cpu.warn.pct 를 연속 cpu.warn.consecutive(기본 2) 회 샘플 초과해야 MON-W-6001.
 *   1회 단발성 초과는 작업이 순간적으로 몰린 정상 범위로 보고 알람을 내지 않는다.
 * - 메모리: mem.warn.pct 초과 시 MON-W-6003.
 * - swap: 사용량이 물리 메모리의 swap.warn.pct(%) 초과 시 MON-W-6002.
 * - 같은 서버·같은 항목 알람은 조건이 계속되는 동안 realarm.min(기본 30분) 안에는 다시 내지 않는다.
 *   조건이 해소되면 초기화한다.
 */
public class ThresholdChecker {

    private static final Logger log = LoggerFactory.getLogger(ThresholdChecker.class);

    private final String serverId;
    private final double cpuWarnPct = ConfigLoader.getInt("cpu.warn.pct", 80);
    private final int cpuConsecutive = ConfigLoader.getInt("cpu.warn.consecutive", 2);
    private final double memWarnPct = ConfigLoader.getInt("mem.warn.pct", 90);
    private final double swapWarnPct = ConfigLoader.getInt("swap.warn.pct", 10);
    private final long realarmMs = ConfigLoader.getLong("realarm.min", 30L) * 60_000L;

    private int cpuOverCount;
    /** 항목별 마지막 알람 시각 (key: serverId + ":" + CPU/MEM/SWAP) */
    private final Map<String, Long> lastAlarmAt = new HashMap<>();

    public ThresholdChecker(String serverId) {
        this.serverId = serverId;
    }

    public void check(ResourceSample s) {
        checkCpu(s);
        checkMemory(s);
        checkSwap(s);
    }

    void checkCpu(ResourceSample s) {
        if (s.cpuPct() <= cpuWarnPct) {
            cpuOverCount = 0;
            clear("CPU");
            return;
        }
        cpuOverCount++;
        if (cpuOverCount < cpuConsecutive) {
            log.debug("CPU over threshold (not yet consecutive): cpu={}%, count={}/{}", s.cpuPct(), cpuOverCount, cpuConsecutive);
            return;
        }
        if (canAlarm("CPU")) {
            AlarmManager.raise(AlarmCode.MON_CPU_HIGH, AlarmContext.none().server(serverId),
                    "CPU usage high: server={}, cpu={}%, threshold={}%", serverId, s.cpuPct(), (int) cpuWarnPct);
        }
    }

    void checkSwap(ResourceSample s) {
        double pct = Math.round(s.swapPctOfMem() * 10.0) / 10.0;
        if (pct <= swapWarnPct) {
            clear("SWAP");
            return;
        }
        if (canAlarm("SWAP")) {
            AlarmManager.raise(AlarmCode.MON_SWAP_HIGH, AlarmContext.none().server(serverId),
                    "Swap usage high: server={}, swapUsed={}MB ({}% of mem), threshold={}%", serverId, s.swapUsedMb(), pct, (int) swapWarnPct);
        }
    }

    void checkMemory(ResourceSample s) {
        if (s.memPct() <= memWarnPct) {
            clear("MEM");
            return;
        }
        if (canAlarm("MEM")) {
            AlarmManager.raise(AlarmCode.MON_MEM_HIGH, AlarmContext.none().server(serverId),
                    "Memory usage high: server={}, mem={}%, threshold={}%", serverId, s.memPct(), (int) memWarnPct);
        }
    }

    /** realarm.min 안에 같은 알람을 냈으면 false. true 를 반환하면 발생 시각을 기록한다 */
    private boolean canAlarm(String item) {
        String key = serverId + ":" + item;
        long now = System.currentTimeMillis();
        Long last = lastAlarmAt.get(key);
        if (last != null && now - last < realarmMs) {
            log.debug("Re-alarm suppressed: item={}, last={}s ago", key, (now - last) / 1000L);
            return false;
        }
        lastAlarmAt.put(key, now);
        return true;
    }

    private void clear(String item) {
        lastAlarmAt.remove(serverId + ":" + item);
    }
}
