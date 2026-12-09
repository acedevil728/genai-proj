package com.pht.prc.batch;

import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * 배치 스케줄러.
 * <p>
 * TB_CONFIG 의 batch.{JOB}.cron (MODULE='PRC', 서버별) 을 5분마다 다시 읽고, 매분 cron 과 맞는 작업을 실행한다.
 * cron 형식: "분 시 일 월 요일" (*, 숫자, 콤마, *&#47;n 지원)
 * PURGE_TMP / SPEC_SYNC 는 별도 스크립트로 실행하므로 여기서는 집계 작업만 처리한다.
 */
public class BatchScheduler {

    private static final Logger log = LoggerFactory.getLogger(BatchScheduler.class);

    private static final String SQL_JOBS =
            "SELECT CFG_KEY, CFG_VALUE FROM TB_CONFIG "
                    + " WHERE MODULE = 'PRC' AND CFG_KEY LIKE 'batch.%.cron' AND (SERVER_ID = ? OR SERVER_ID IS NULL)";

    private record Registration(String job, String cron) {
    }

    private final AggregationBatch aggregationBatch;
    private final ScheduledExecutorService ticker = Executors.newSingleThreadScheduledExecutor(r -> new Thread(r, "prc-batch-tick"));
    private final ExecutorService runner = Executors.newCachedThreadPool(r -> new Thread(r, "prc-batch-run"));
    private volatile List<Registration> registrations = new ArrayList<>();

    public BatchScheduler(AggregationBatch aggregationBatch) {
        this.aggregationBatch = aggregationBatch;
    }

    public void start() {
        ticker.scheduleAtFixedRate(this::reload, 0, 5, TimeUnit.MINUTES);
        long delay = 60_000L - System.currentTimeMillis() % 60_000L;
        ticker.scheduleAtFixedRate(this::tick, delay, 60_000L, TimeUnit.MILLISECONDS);
    }

    public void stop() {
        ticker.shutdownNow();
        runner.shutdown();
    }

    void reload() {
        List<Registration> list = new ArrayList<>();
        try (Connection conn = DbConnectionPool.getInstance().getConnection();
             PreparedStatement ps = conn.prepareStatement(SQL_JOBS)) {
            ps.setString(1, ConfigLoader.getServerId());
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    String key = rs.getString("CFG_KEY"); // batch.AGG_HOURLY.cron
                    String job = key.substring("batch.".length(), key.length() - ".cron".length());
                    list.add(new Registration(job, rs.getString("CFG_VALUE").trim()));
                }
            }
            registrations = list;
            log.debug("Batch registrations reloaded: {}", list);
        } catch (SQLException e) {
            log.warn("Batch registration reload failed, keep previous: cause={}", e.getMessage());
        }
    }

    void tick() {
        LocalDateTime now = LocalDateTime.now().truncatedTo(ChronoUnit.MINUTES);
        for (Registration reg : registrations) {
            if (!matches(reg.cron(), now)) {
                continue;
            }
            if (!AggregationBatch.AGG_HOURLY.equals(reg.job()) && !AggregationBatch.AGG_DAILY.equals(reg.job())) {
                log.debug("Job handled by external script: job={}", reg.job());
                continue;
            }
            LocalDateTime[] range = AggregationBatch.defaultRange(reg.job(), now);
            runner.submit(() -> aggregationBatch.run(reg.job(), range[0], range[1]));
        }
    }

    static boolean matches(String cron, LocalDateTime t) {
        String[] f = cron.split("\\s+");
        if (f.length != 5) {
            return false;
        }
        return field(f[0], t.getMinute()) && field(f[1], t.getHour()) && field(f[2], t.getDayOfMonth())
                && field(f[3], t.getMonthValue()) && field(f[4], t.getDayOfWeek().getValue() % 7);
    }

    private static boolean field(String expr, int value) {
        for (String part : expr.split(",")) {
            if ("*".equals(part)) {
                return true;
            }
            if (part.startsWith("*/")) {
                int step = Integer.parseInt(part.substring(2));
                if (step > 0 && value % step == 0) {
                    return true;
                }
            } else if (Integer.parseInt(part) == value) {
                return true;
            }
        }
        return false;
    }
}
