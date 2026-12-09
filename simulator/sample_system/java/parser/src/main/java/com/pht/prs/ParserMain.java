package com.pht.prs;

import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvTransportWrapper;
import com.pht.common.util.TxContext;
import com.pht.prs.dispatch.FileAssigner;
import com.pht.prs.dispatch.ParseTask;
import com.pht.prs.dispatch.ParseWorker;
import com.pht.prs.store.ParseHistoryDao;
import com.tibco.tibrv.TibrvException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * PRS 프로세스 진입점.
 * <p>
 * 서버당 process.count(16)개 프로세스(prs-p01 ~ prs-p16)가 뜬다.
 * 모든 프로세스는 ParseWorker 를 돌리고, PHT-PRS-01 의 prs-p01 은 추가로 두 서버 전체의
 * 분배(FileAssigner)와 입력 미도착 점검을 맡는다.
 * <pre>
 * SERVER_ID=PHT-PRS-01 PROC_ID=prs-p01 java -Xmx12g -jar pht-parser.jar
 * </pre>
 */
public final class ParserMain {

    private static final Logger log = LoggerFactory.getLogger(ParserMain.class);

    /** 분배기 위치 (서버 1곳, 프로세스 1곳) */
    private static final String DISPATCH_SERVER = "PHT-PRS-01";
    private static final String DISPATCH_PROC = "prs-p01";

    private static final long DISPATCH_INTERVAL_SEC = 5;
    private static final long INPUT_CHECK_INTERVAL_MIN = 5;

    private ParserMain() {
    }

    public static void main(String[] args) {
        ConfigLoader.load("prs");
        String serverId = ConfigLoader.getServerId();
        String procId = ConfigLoader.getProcId();
        log.info("Parser starting: server={}, proc={}, heapMax={}MB", serverId, procId,
                Runtime.getRuntime().maxMemory() / (1024 * 1024));

        try {
            // 알람 브로드캐스트용 (실패해도 알람 DB 저장·파싱은 계속)
            RvTransportWrapper.getInstance().open();
        } catch (TibrvException e) {
            log.error("RV open failed, alarms will be stored to DB only: {}", e.getMessage());
        }

        ParseWorker worker = new ParseWorker(procId);

        if (DISPATCH_SERVER.equals(serverId) && DISPATCH_PROC.equals(procId)) {
            startDispatcher(serverId, worker);
        }

        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            log.info("Parser shutting down: proc={}", procId);
            worker.stop();
        }, "prs-shutdown"));

        // 워커는 메인 스레드에서 실행 (OutOfMemoryError 발생 시 프로세스 종료 → MON 이 재기동)
        try {
            worker.run();
        } catch (OutOfMemoryError oom) {
            log.error("Fatal error, process exit: {}", oom.toString());
            Runtime.getRuntime().halt(3);
        }
    }

    private static void startDispatcher(String serverId, ParseWorker worker) {
        FileAssigner assigner = new FileAssigner();
        ParseHistoryDao historyDao = new ParseHistoryDao();
        int inputWaitMin = ConfigLoader.getInt("input.wait.min");

        ScheduledExecutorService ses = Executors.newScheduledThreadPool(2, r -> {
            Thread t = new Thread(r, "prs-dispatch");
            t.setDaemon(true);
            return t;
        });

        long[] lastSeq = {historyDao.lastCollectSeq()};
        ses.scheduleWithFixedDelay(() -> {
            try {
                List<ParseTask> tasks = historyDao.findNewCollects(lastSeq[0]);
                for (ParseTask task : tasks) {
                    if (task.getTxId() == null) {
                        task.setTxId(TxContext.newTxId());
                    }
                    if (assigner.assign(task) == null) {
                        break; // 다음 주기에 같은 COLLECT_SEQ 부터 재시도
                    }
                    lastSeq[0] = task.getCollectSeq();
                }
            } catch (RuntimeException e) {
                log.error("Dispatch cycle error: {}", e.getMessage(), e);
            }
        }, 10, DISPATCH_INTERVAL_SEC, TimeUnit.SECONDS);

        ses.scheduleWithFixedDelay(() -> {
            try {
                for (ParseHistoryDao.PendingInput p : historyDao.findPendingInputs(inputWaitMin)) {
                    worker.awaitInput(p.ifId(), p.lotId(), p.trackOutDt());
                }
            } catch (RuntimeException e) {
                log.error("Input check error: {}", e.getMessage(), e);
            }
        }, 1, INPUT_CHECK_INTERVAL_MIN, TimeUnit.MINUTES);

        log.info("Dispatcher started: server={}, targets={}", serverId, FileAssigner.PRS_SERVERS);
    }
}
