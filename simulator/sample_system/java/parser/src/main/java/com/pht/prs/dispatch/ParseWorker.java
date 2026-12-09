package com.pht.prs.dispatch;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.prs.parser.CsvSummaryParser;
import com.pht.prs.parser.EventLogFixedParser;
import com.pht.prs.parser.EventRecord;
import com.pht.prs.parser.ParseException;
import com.pht.prs.parser.ParseResult;
import com.pht.prs.parser.ScannerEventXmlParser;
import com.pht.prs.parser.ScannerResult;
import com.pht.prs.parser.ScannerResultXmlParser;
import com.pht.prs.parser.TrackSummaryRecord;
import com.pht.prs.spec.InterfaceSpec;
import com.pht.prs.spec.InterfaceSpecLoader;
import com.pht.prs.store.ParseHistoryDao;
import com.pht.prs.store.ParseResultDao;
import com.pht.prs.store.ResultStoreException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryPoolMXBean;
import java.lang.management.MemoryType;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.attribute.FileTime;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.HashSet;
import java.util.Set;

/**
 * 파싱 워커 (프로세스당 1개).
 * <p>
 * 자기 inbox 디렉터리의 task 파일을 하나씩 꺼내 파싱 → 결과 저장 → 파싱 이력 기록 순으로 처리한다.
 * 파일은 {@link Files#readAllBytes(Path)} 로 전체를 메모리에 올린 뒤 파싱하고, 파싱 결과도 리스트로 들고 있다가 한 번에 저장한다.
 */
public class ParseWorker implements Runnable {

    private static final Logger log = LoggerFactory.getLogger(ParseWorker.class);

    private static final long IDLE_SLEEP_MS = 1000L;
    private static final String STATUS_ROOT = "/data/pht/run";

    private final String serverId;
    private final String procId;
    private final Path inbox;
    private final long delayWarnMs;
    private final long heapMaxMb;
    private final int inputWaitMin;

    private final InterfaceSpecLoader specLoader = new InterfaceSpecLoader();
    private final FileSizeGuard sizeGuard = new FileSizeGuard();
    private final CsvSummaryParser csvParser = new CsvSummaryParser();
    private final ScannerResultXmlParser scnResultParser = new ScannerResultXmlParser();
    private final ScannerEventXmlParser scnEventParser = new ScannerEventXmlParser();
    private final EventLogFixedParser fixedParser = new EventLogFixedParser();
    private final ParseResultDao resultDao = new ParseResultDao();
    private final ParseHistoryDao historyDao = new ParseHistoryDao();

    /** 입력 미도착 알람을 이미 낸 (IF_ID|LOT_ID) */
    private final Set<String> notifiedMissing = new HashSet<>();

    private volatile boolean running = true;

    public ParseWorker(String procId) {
        this.procId = procId;
        this.serverId = ConfigLoader.getServerId();
        this.inbox = FileAssigner.inboxOf(serverId, procId);
        this.delayWarnMs = ConfigLoader.getLong("parse.delay.warn.ms");
        this.heapMaxMb = Runtime.getRuntime().maxMemory() / (1024 * 1024);
        this.inputWaitMin = ConfigLoader.getInt("input.wait.min");
    }

    @Override
    public void run() {
        log.info("ParseWorker started: proc={}, inbox={}, heapMax={}MB", procId, inbox, heapMaxMb);
        while (running) {
            touchHeartbeat();
            ParseTask task = nextTask();
            if (task == null) {
                sleepQuietly(IDLE_SLEEP_MS);
                continue;
            }

            long queueWait = System.currentTimeMillis() - task.getAssignedAt();
            long started = System.currentTimeMillis();
            writeStatus(task);
            try {
                ParseStat stat = parseAndStore(task, queueWait);
                long elapsed = System.currentTimeMillis() - started;

                if (queueWait + elapsed > delayWarnMs) {
                    AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(stat.lotId)
                            .file(task.getFileName(), task.getFileSize());
                    AlarmManager.raise(AlarmCode.PRS_PARSE_DELAYED, ctx,
                            "Parse delayed: file={}, queueWait={}ms, elapsed={}ms", task.getFileName(), queueWait, elapsed);
                }
                log.info("Parse done: file={}, total={}, success={}, fail={}, elapsed={}ms, peakMem={}MB", task.getFileName(), stat.total, stat.success, stat.fail, elapsed, stat.peakMemMb);
            } catch (OutOfMemoryError oom) {
                // 힙 부족: 알람만 남기고 프로세스는 종료시킨다 (MON 이 재기동)
                AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(task.getLotId())
                        .file(task.getFileName(), task.getFileSize());
                AlarmManager.raise(AlarmCode.PRS_WORKER_OOM, ctx,
                        "Parse worker out of memory: file={}, size={}, heapMax={}MB", task.getFileName(), task.getFileSize(), heapMaxMb);
                throw oom;
            } catch (RuntimeException e) {
                log.error("Parse task failed: task={}, cause={}", task, e.getMessage(), e);
            } finally {
                clearStatus();
            }
        }
        log.info("ParseWorker stopped: proc={}", procId);
    }

    /**
     * 파일 1건 처리. 결과 저장과 파싱 이력 기록까지 수행한다.
     */
    private ParseStat parseAndStore(ParseTask task, long queueWait) {
        log.info("Parse start: file={}, size={}, txid={}, queueWait={}ms", task.getFileName(), task.getFileSize(), task.getTxId(), queueWait);
        long started = System.currentTimeMillis();
        resetPeak();
        ParseStat stat = new ParseStat();
        stat.lotId = task.getLotId();

        sizeGuard.check(task); // 대용량이어도 계속 처리

        InterfaceSpec spec = specLoader.load(task.getIfId(), task.getTxId());
        if (spec == null) {
            historyDao.insert(task, stat.lotId, 0, elapsedSince(started), 0, 0, 0, "FAIL", "interface spec not found");
            return stat;
        }

        String resultCode = "OK";
        String errMsg = null;
        try {
            log.info("Loading whole file into memory: file={}, size={}", task.getFileName(), task.getFileSize());
            byte[] content = Files.readAllBytes(task.getPath());

            switch (spec.getFileFormat()) {
                case "CSV" -> {
                    ParseResult<TrackSummaryRecord> r = csvParser.parse(content, task, spec);
                    stat.apply(r);
                    if (!r.getRecords().isEmpty()) {
                        resultDao.saveSummary(task.getTxId(), stat.lotId, task.getIfId(), r.getRecords());
                    }
                }
                case "XML" -> {
                    if ("RESULT".equals(spec.getDataKind())) {
                        ScannerResult r = scnResultParser.parse(content, task);
                        stat.lotId = r.getLotId();
                        stat.total = r.getWafers().size();
                        stat.success = r.getWafers().size();
                        resultDao.saveScannerResult(task.getTxId(), task.getIfId(), r);
                    } else {
                        ParseResult<EventRecord> r = scnEventParser.parse(content, task);
                        stat.apply(r);
                        resultDao.saveEvents(task.getTxId(), task.getIfId(), r.getRecords());
                    }
                }
                case "FIXED" -> {
                    ParseResult<EventRecord> r = fixedParser.parse(content, task, spec);
                    stat.apply(r);
                    resultDao.saveEvents(task.getTxId(), task.getIfId(), r.getRecords());
                }
                default -> throw new ParseException("unsupported format: " + spec.getFileFormat());
            }
            if (stat.fail > 0 && stat.success == 0) {
                resultCode = "FAIL";   // 일부 실패는 OK 로 두고 FAIL_CNT 로 구분
                errMsg = "all records failed: " + stat.fail;
            }
        } catch (ParseException e) {
            resultCode = "FAIL";
            errMsg = e.getMessage();
        } catch (IOException e) {
            resultCode = "FAIL";
            errMsg = "file read error: " + e.getMessage();
            log.error("File read failed: file={}, cause={}", task.getFilePath(), e.getMessage());
        } catch (ResultStoreException e) {
            resultCode = "FAIL";
            errMsg = e.getMessage();
        }

        stat.peakMemMb = peakHeapMb();
        historyDao.insert(task, stat.lotId, stat.peakMemMb, elapsedSince(started),
                stat.total, stat.success, stat.fail, resultCode, errMsg);
        removeTaskFile(task);
        return stat;
    }

    /**
     * Lot 진행 이력은 있는데 기대한 파일(TRK_SUM / SCN_RES)이 input.wait.min 안에 파싱되지 않은 경우 경고.
     * 분배 프로세스(p01)에서 5분마다 호출한다.
     */
    public void awaitInput(String ifId, String lotId, LocalDateTime trackOutDt) {
        long waitedMin = Duration.between(trackOutDt, LocalDateTime.now()).toMinutes();
        if (waitedMin < inputWaitMin) {
            return;
        }
        String key = ifId + "|" + lotId;
        if (notifiedMissing.contains(key) || historyDao.exists(ifId, lotId)) {
            return;
        }
        notifiedMissing.add(key);
        AlarmContext ctx = AlarmContext.of(null).lot(lotId);
        AlarmManager.raise(AlarmCode.PRS_INPUT_MISSING, ctx,
                "Input file not arrived: if={}, lot={}, waitedMin={}", ifId, lotId, waitedMin);
        if (notifiedMissing.size() > 10_000) {
            notifiedMissing.clear();
        }
    }

    public void stop() {
        running = false;
    }

    // ------------------------------------------------------------------ inbox / 상태 파일

    private ParseTask nextTask() {
        if (!Files.isDirectory(inbox)) {
            return null;
        }
        Path oldest = null;
        FileTime oldestTime = null;
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(inbox, "*.task")) {
            for (Path p : ds) {
                FileTime t = Files.getLastModifiedTime(p);
                if (oldestTime == null || t.compareTo(oldestTime) < 0) {
                    oldest = p;
                    oldestTime = t;
                }
            }
            return oldest == null ? null : ParseTask.read(oldest);
        } catch (IOException e) {
            log.warn("Inbox scan failed: inbox={}, cause={}", inbox, e.getMessage());
            return null;
        }
    }

    private void removeTaskFile(ParseTask task) {
        try {
            Files.deleteIfExists(inbox.resolve(task.getTxId() + ".task"));
        } catch (IOException e) {
            log.warn("Task file delete failed: txid={}, cause={}", task.getTxId(), e.getMessage());
        }
    }

    private void touchHeartbeat() {
        try {
            Path hb = FileAssigner.heartbeatOf(serverId, procId);
            Files.createDirectories(hb.getParent());
            Files.writeString(hb, String.valueOf(System.currentTimeMillis()), StandardCharsets.US_ASCII);
        } catch (IOException e) {
            log.debug("Heartbeat write failed: {}", e.getMessage());
        }
    }

    /** MON ProcessWatcher 가 비정상 종료 시 처리 중 Lot·파일을 기록할 수 있도록 상태 파일을 남긴다 */
    private void writeStatus(ParseTask task) {
        String body = "curLot=" + (task.getLotId() == null ? "" : task.getLotId()) + "\n"
                + "curFile=" + task.getFileName() + "\n"
                + "curFileSize=" + task.getFileSize() + "\n"
                + "txid=" + task.getTxId() + "\n";
        try {
            Files.createDirectories(Paths.get(STATUS_ROOT));
            Files.writeString(Paths.get(STATUS_ROOT, procId + ".status"), body, StandardCharsets.UTF_8);
        } catch (IOException e) {
            log.debug("Status write failed: {}", e.getMessage());
        }
    }

    private void clearStatus() {
        try {
            Files.deleteIfExists(Paths.get(STATUS_ROOT, procId + ".status"));
        } catch (IOException e) {
            log.debug("Status clear failed: {}", e.getMessage());
        }
    }

    // ------------------------------------------------------------------ 메모리 측정

    private static void resetPeak() {
        for (MemoryPoolMXBean pool : ManagementFactory.getMemoryPoolMXBeans()) {
            if (pool.getType() == MemoryType.HEAP) {
                pool.resetPeakUsage();
            }
        }
    }

    private static long peakHeapMb() {
        long sum = 0;
        for (MemoryPoolMXBean pool : ManagementFactory.getMemoryPoolMXBeans()) {
            if (pool.getType() == MemoryType.HEAP && pool.getPeakUsage() != null) {
                sum += pool.getPeakUsage().getUsed();
            }
        }
        return sum / (1024 * 1024);
    }

    private static long elapsedSince(long started) {
        return System.currentTimeMillis() - started;
    }

    private static void sleepQuietly(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    /** 파일 1건 처리 통계 */
    private static final class ParseStat {
        String lotId;
        int total;
        int success;
        int fail;
        long peakMemMb;

        void apply(ParseResult<?> r) {
            total = r.getTotalCnt();
            success = r.getSuccessCnt();
            fail = r.getFailCnt();
            if (lotId == null) {
                lotId = r.getFirstLotId();
            }
        }
    }
}
