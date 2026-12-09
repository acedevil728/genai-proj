package com.pht.prs.dispatch;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 수집 파일을 파싱 워커 프로세스에 분배한다 (PHT-PRS-01 prs-p01 의 분배 스레드에서만 동작).
 * <p>
 * 분배 방식은 assign.strategy (현재 ROUND_ROBIN 만 지원).
 * 1) 중앙 카운터로 PHT-PRS-01 / PHT-PRS-02 를 번갈아 고르고
 * 2) 고른 서버 안에서 서버별 카운터로 prs-p01 ~ prs-p16 을 순서대로 돌린다.
 * 워커 생존 여부는 공유 디렉터리의 heartbeat 파일 갱신 시각으로 판단한다.
 * 할당 결과는 워커 inbox 디렉터리({INBOX_ROOT}/{server}/{proc})에 task 파일로 남긴다.
 */
public class FileAssigner {

    private static final Logger log = LoggerFactory.getLogger(FileAssigner.class);

    /** PRS 서버 공유 디렉터리 (NFS) */
    public static final String INBOX_ROOT = "/data/pht/parse/inbox";
    public static final String HEARTBEAT_ROOT = "/data/pht/parse/hb";
    public static final List<String> PRS_SERVERS = List.of("PHT-PRS-01", "PHT-PRS-02");
    private static final long HEARTBEAT_ALIVE_MS = 60_000L;

    private final List<String> workerProcIds = new ArrayList<>();
    private final AtomicInteger serverCursor = new AtomicInteger();
    private final Map<String, AtomicInteger> procCursor = new LinkedHashMap<>();
    private final String strategy;

    public FileAssigner() {
        int procCount = ConfigLoader.getInt("process.count");
        for (int i = 1; i <= procCount; i++) {
            workerProcIds.add(String.format("prs-p%02d", i));
        }
        for (String server : PRS_SERVERS) {
            procCursor.put(server, new AtomicInteger());
        }
        String s = ConfigLoader.get("assign.strategy");
        if (!"ROUND_ROBIN".equalsIgnoreCase(s)) {
            log.warn("Unsupported assign.strategy={}, fallback to ROUND_ROBIN", s);
        }
        this.strategy = "ROUND_ROBIN";
        log.info("FileAssigner initialized: strategy={}, servers={}, workersPerServer={}",
                strategy, PRS_SERVERS, workerProcIds.size());
    }

    /**
     * 파일 1건을 워커에 할당한다.
     *
     * @return 할당된 "서버/프로세스". 할당 실패 시 null
     */
    public String assign(ParseTask task) {
        Map<String, List<String>> alive = aliveWorkers();
        int aliveCnt = alive.values().stream().mapToInt(List::size).sum();
        if (aliveCnt == 0) {
            // TODO 전용 코드 분리 필요 (현재 결과 저장 실패 코드와 같이 사용)
            AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(task.getLotId())
                    .file(task.getFileName(), task.getFileSize());
            AlarmManager.raise(AlarmCode.PRS_RESULT_SAVE_FAILED, ctx,
                    "Assign failed, no available worker: file={}, alive={}", task.getFileName(), aliveCnt);
            return null;
        }

        // 라운드로빈: 서버를 번갈아 고르고, 서버 안에서는 워커를 순서대로 선택
        // TODO 파일 크기 기반 분배 검토 (현재는 크기와 무관하게 순서대로 배정)
        String serverId = null;
        for (int tryCnt = 0; tryCnt < PRS_SERVERS.size(); tryCnt++) {
            String candidate = PRS_SERVERS.get(Math.floorMod(serverCursor.getAndIncrement(), PRS_SERVERS.size()));
            if (!alive.get(candidate).isEmpty()) {
                serverId = candidate;
                break;
            }
        }
        List<String> procs = alive.get(serverId);
        String procId = procs.get(Math.floorMod(procCursor.get(serverId).getAndIncrement(), procs.size()));
        String target = serverId + "/" + procId;

        task.setProcId(procId);
        task.setAssignedAt(System.currentTimeMillis());
        try {
            Path inbox = inboxOf(serverId, procId);
            Files.createDirectories(inbox);
            task.write(inbox.resolve(task.getTxId() + ".task"));
        } catch (IOException e) {
            log.error("Task file write failed: target={}, task={}, cause={}", target, task, e.getMessage());
            return null;
        }

        log.info("Assigned: file={}, size={}, proc={}", task.getFileName(), task.getFileSize(), target);
        return target;
    }

    public static Path inboxOf(String serverId, String procId) {
        return Paths.get(INBOX_ROOT, serverId, procId);
    }

    public static Path heartbeatOf(String serverId, String procId) {
        return Paths.get(HEARTBEAT_ROOT, serverId, procId);
    }

    /** 서버별로 heartbeat 파일이 최근 60초 안에 갱신된 워커 목록 */
    Map<String, List<String>> aliveWorkers() {
        Map<String, List<String>> result = new LinkedHashMap<>();
        long now = System.currentTimeMillis();
        for (String serverId : PRS_SERVERS) {
            List<String> alive = new ArrayList<>();
            for (String procId : workerProcIds) {
                Path hb = heartbeatOf(serverId, procId);
                try {
                    if (Files.exists(hb)) {
                        FileTime t = Files.getLastModifiedTime(hb);
                        if (now - t.toMillis() <= HEARTBEAT_ALIVE_MS) {
                            alive.add(procId);
                        }
                    }
                } catch (IOException e) {
                    log.debug("Heartbeat read failed: {}/{}, cause={}", serverId, procId, e.getMessage());
                }
            }
            result.put(serverId, alive);
        }
        return result;
    }
}
