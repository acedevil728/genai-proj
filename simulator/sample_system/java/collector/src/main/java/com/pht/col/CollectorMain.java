package com.pht.col;

import com.pht.col.dao.CollectHistoryDao;
import com.pht.col.dao.InterfaceConfigDao;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import com.pht.common.rv.RvTransportWrapper;
import com.pht.common.util.JvmStatsReporter;
import com.tibco.tibrv.TibrvException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.SQLException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.stream.Collectors;

/**
 * COL 기동 진입점.
 * <ul>
 *   <li>인자 없음: launcher 모드 — WorkerProcessPool 로 워커 JVM process.count 개 기동</li>
 *   <li>--worker: 워커 모드 — 자기에게 분배된 인터페이스만 수집 (PROC_ID 기준)</li>
 * </ul>
 * 수집 담당: PHT-COL-01 = Track 계열, PHT-COL-02 = Scanner 계열.
 */
public final class CollectorMain {

    private static final Logger log = LoggerFactory.getLogger(CollectorMain.class);

    private static final Map<String, String> EQP_TYPE_BY_SERVER = Map.of(
            "PHT-COL-01", "TRACK",
            "PHT-COL-02", "SCANNER");

    private CollectorMain() {
    }

    public static void main(String[] args) throws Exception {
        ConfigLoader.load("col");
        boolean workerMode = args.length > 0 && "--worker".equals(args[0]);
        if (!workerMode) {
            runLauncher();
            return;
        }
        runWorker();
    }

    private static void runLauncher() throws InterruptedException {
        WorkerProcessPool pool = new WorkerProcessPool();
        Runtime.getRuntime().addShutdownHook(new Thread(pool::stopAll, "col-launcher-shutdown"));
        pool.spawnAll();
        new CountDownLatch(1).await();
    }

    private static void runWorker() throws SQLException {
        String serverId = ConfigLoader.getServerId();
        String procId = ConfigLoader.getProcId();
        JvmStatsReporter.start();
        try {
            RvTransportWrapper.getInstance().open();
        } catch (TibrvException e) {
            // RV 는 알람 브로드캐스트 용도. 실패해도 수집은 계속 (알람은 로그/DB 로 남음)
            log.error("RV open failed, continue without alarm broadcast: {}", e.getMessage());
        }

        String eqpType = EQP_TYPE_BY_SERVER.getOrDefault(serverId, "TRACK");
        int processCount = ConfigLoader.getInt("process.count", 16);
        List<InterfaceConfig> all = new InterfaceConfigDao().findByEqpType(eqpType);
        List<InterfaceConfig> mine = all.stream()
                .filter(c -> WorkerProcessPool.isAssigned(c.getIfId(), procId, processCount))
                .collect(Collectors.toList());
        log.info("Collector worker started: server={}, proc={}, eqpType={}, interfaces={}/{}",
                serverId, procId, eqpType, mine.size(), all.size());

        CollectScheduler scheduler = new CollectScheduler(mine.size(), new CollectHistoryDao());
        scheduler.start(mine);

        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            log.info("Collector worker stopping: proc={}", procId);
            scheduler.shutdown();
            AlarmManager.shutdown(5_000L);
            RvTransportWrapper.getInstance().close();
            DbConnectionPool.getInstance().shutdown();
            JvmStatsReporter.stop();
        }, "col-worker-shutdown"));
    }
}
