package com.pht.common.db;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.lang.reflect.InvocationHandler;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.util.Properties;
import java.util.concurrent.Executors;
import java.util.concurrent.LinkedBlockingDeque;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.Condition;
import java.util.concurrent.locks.ReentrantLock;

/**
 * 프로세스당 Oracle 커넥션 풀.
 * <p>
 * - 크기: db.pool.min ~ db.pool.max (프로세스당). 서버당 약 16 프로세스이므로 DB 세션 수는
 *   (프로세스 수 × db.pool.max × 서버 수) 까지 늘어날 수 있다.
 * - 획득 대기: db.pool.acquire.timeout.ms 초과 시 COM-E-9003.
 * - 접속 실패는 ORA 오류 코드로 분류: 1017/28000/28001 → 인증(COM-F-9002), 18/20 → 세션 한도(COM-E-9004), 그 외 → COM-F-9001.
 * - getConnection() 이 돌려주는 커넥션의 close() 는 물리 종료가 아니라 풀 반환이다.
 *   (try-with-resources 사용 권장. close/release 를 하지 않으면 해당 커넥션은 풀로 돌아오지 않는다)
 * - autoCommit=false 로 생성하며, 반환 시 커밋되지 않은 작업은 rollback 한다.
 * - 1분마다 유휴 커넥션 유효성을 확인하고, 10분마다 TB_DB_POOL_HIST, 60분마다 Pool status 로그를 남긴다.
 */
public final class DbConnectionPool {

    private static final Logger log = LoggerFactory.getLogger(DbConnectionPool.class);
    private static final long WAIT_WARN_MS = 5_000L;
    private static final long STATUS_INTERVAL_SEC = 60L;
    /** TB_DB_POOL_HIST 기록 주기 (10분, 보존 14일) */
    private static final long HISTORY_EVERY_TICKS = 10L;
    /** Pool status 로그 주기 (60분) */
    private static final long LOG_EVERY_TICKS = 60L;
    private final AtomicLong statusTick = new AtomicLong();

    private static volatile DbConnectionPool instance;

    private final String url;
    private final String user;
    private final String password;
    private final int minSize;
    private final int maxSize;
    private final long acquireTimeoutMs;
    private final long connectTimeoutMs;
    private final long reconnectIntervalMs;

    private final LinkedBlockingDeque<Connection> idle = new LinkedBlockingDeque<>();
    private final ReentrantLock lock = new ReentrantLock();
    private final Condition released = lock.newCondition();
    private int total;      // 생성된 물리 커넥션 수 (lock 보호)
    private int active;     // 대여 중인 커넥션 수 (lock 보호)
    private final AtomicInteger waiting = new AtomicInteger();
    private final AtomicLong timeoutCount = new AtomicLong();

    private volatile long firstFailureAt;
    private volatile long lastFailureAt;

    private final ScheduledExecutorService statusExecutor = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "db-pool-status");
        t.setDaemon(true);
        return t;
    });

    private DbConnectionPool() {
        this.url = ConfigLoader.get("db.url");
        this.user = ConfigLoader.get("db.user");
        this.password = ConfigLoader.get("db.password");
        this.minSize = ConfigLoader.getInt("db.pool.min", 2);
        this.maxSize = ConfigLoader.getInt("db.pool.max", 4);
        this.acquireTimeoutMs = ConfigLoader.getLong("db.pool.acquire.timeout.ms", 30_000L);
        this.connectTimeoutMs = ConfigLoader.getLong("db.connect.timeout.ms", 5_000L);
        this.reconnectIntervalMs = ConfigLoader.getLong("db.pool.reconnect.interval.ms", 10_000L);
        statusExecutor.scheduleWithFixedDelay(this::reportStatus, STATUS_INTERVAL_SEC, STATUS_INTERVAL_SEC, TimeUnit.SECONDS);
    }

    public static DbConnectionPool getInstance() {
        DbConnectionPool p = instance;
        if (p == null) {
            synchronized (DbConnectionPool.class) {
                p = instance;
                if (p == null) {
                    p = new DbConnectionPool();
                    instance = p;
                }
            }
        }
        return p;
    }

    /**
     * 커넥션 대여. 유휴 커넥션 → 신규 생성(max 이내) → 반환 대기 순.
     * 대기가 acquireTimeoutMs 를 넘으면 COM-E-9003 후 SQLException.
     */
    public Connection getConnection() throws SQLException {
        long start = System.currentTimeMillis();
        boolean warned = false;
        waiting.incrementAndGet();
        lock.lock();
        try {
            while (true) {
                Connection raw = idle.pollFirst();
                if (raw != null) {
                    if (raw.isClosed()) {
                        total--;
                        continue;
                    }
                    active++;
                    return wrap(raw);
                }
                if (total < maxSize) {
                    total++;
                    Connection created = null;
                    lock.unlock();
                    try {
                        created = createConnection();
                    } finally {
                        lock.lock();
                        if (created == null) {
                            total--;
                        }
                    }
                    active++;
                    return wrap(created);
                }

                long waited = System.currentTimeMillis() - start;
                if (waited >= acquireTimeoutMs) {
                    timeoutCount.incrementAndGet();
                    AlarmManager.raise(AlarmCode.DB_POOL_TIMEOUT, AlarmContext.none(),
                            "Connection pool exhausted: active={}, max={}, waited={}ms", active, maxSize, waited);
                    throw new SQLException("Connection pool exhausted (active=" + active + ", max=" + maxSize + ")", "08001");
                }
                if (!warned && waited >= WAIT_WARN_MS) {
                    log.warn("Connection acquire waiting: waited={}ms, active={}/{}", waited, active, maxSize);
                    warned = true;
                }
                released.await(Math.min(1_000L, acquireTimeoutMs - waited), TimeUnit.MILLISECONDS);
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new SQLException("interrupted while waiting for connection", e);
        } finally {
            waiting.decrementAndGet();
            lock.unlock();
        }
    }

    /** 물리 커넥션 생성. 실패 시 ORA 코드로 분류해 알람 */
    private Connection createConnection() throws SQLException {
        long now = System.currentTimeMillis();
        if (lastFailureAt > 0 && now - lastFailureAt < reconnectIntervalMs) {
            // 직전 접속 실패 후 재접속 간격이 지나지 않았으면 DB 에 다시 붙지 않는다
            throw new SQLException("DB reconnect backoff: lastFailure=" + (now - lastFailureAt) + "ms ago", "08001");
        }
        Properties props = new Properties();
        props.setProperty("user", user);
        props.setProperty("password", password);
        props.setProperty("oracle.net.CONNECT_TIMEOUT", String.valueOf(connectTimeoutMs));
        Connection conn;
        try {
            conn = DriverManager.getConnection(url, props);
            conn.setAutoCommit(false);
        } catch (SQLException e) {
            lastFailureAt = System.currentTimeMillis();
            if (firstFailureAt == 0) {
                firstFailureAt = lastFailureAt;
            }
            int code = e.getErrorCode();
            if (code == 1017 || code == 28000 || code == 28001) {
                // 1017 invalid username/password, 28000 account locked, 28001 password expired
                AlarmManager.raise(AlarmCode.DB_AUTH_FAILED, AlarmContext.none(),
                        "DB authentication failed: user={}, code={}, msg={}", user, oraCode(code), firstLine(e.getMessage()));
            } else if (code == 18 || code == 20) {
                // 18 maximum number of sessions exceeded, 20 maximum number of processes exceeded
                AlarmManager.raise(AlarmCode.DB_SESSION_LIMIT, AlarmContext.none(),
                        "DB session limit exceeded: code={}, msg={}", oraCode(code), firstLine(e.getMessage()));
            } else {
                AlarmManager.raise(AlarmCode.DB_CONNECT_FAILED, AlarmContext.none(),
                        "DB connect failed: url={}, cause={}", url, firstLine(e.getMessage()));
            }
            throw e;
        }

        try {
            // V$SESSION.CLIENT_IDENTIFIER / MODULE 로 어느 서버·프로세스의 세션인지 식별 (DbSessionMonitor)
            conn.setClientInfo("OCSID.CLIENTID", ConfigLoader.getServerId() + "/" + ConfigLoader.getProcId());
            conn.setClientInfo("OCSID.MODULE", "PHT-" + ConfigLoader.getModule().toUpperCase());
        } catch (SQLException e) {
            log.debug("setClientInfo failed: {}", e.getMessage());
        }
        if (firstFailureAt > 0) {
            log.info("DB reconnected: url={}, elapsed={}ms", url, System.currentTimeMillis() - firstFailureAt);
            firstFailureAt = 0;
            lastFailureAt = 0;
        }
        return conn;
    }

    /** 커넥션 반환. 풀 커넥션의 close() 도 이 메서드를 호출한다. */
    public void release(Connection conn) {
        if (conn == null) {
            return;
        }
        Connection raw = conn;
        if (Proxy.isProxyClass(conn.getClass()) && Proxy.getInvocationHandler(conn) instanceof PooledHandler h) {
            if (h.closed) {
                return;
            }
            h.closed = true;
            raw = h.raw;
        }
        boolean reusable;
        try {
            if (!raw.getAutoCommit()) {
                raw.rollback();
            }
            reusable = !raw.isClosed();
        } catch (SQLException e) {
            log.warn("Broken connection discarded: {}", e.getMessage());
            closeQuietly(raw);
            reusable = false;
        }
        lock.lock();
        try {
            active--;
            if (reusable) {
                idle.offerFirst(raw);
            } else {
                total--;
            }
            released.signal();
        } finally {
            lock.unlock();
        }
    }

    private Connection wrap(Connection raw) {
        return (Connection) Proxy.newProxyInstance(Connection.class.getClassLoader(),
                new Class<?>[]{Connection.class}, new PooledHandler(raw));
    }

    private final class PooledHandler implements InvocationHandler {
        private final Connection raw;
        private volatile boolean closed;

        PooledHandler(Connection raw) {
            this.raw = raw;
        }

        @Override
        public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
            switch (method.getName()) {
                case "close":
                    release((Connection) proxy);
                    return null;
                case "isClosed":
                    return closed || raw.isClosed();
                default:
                    if (closed) {
                        throw new SQLException("Connection already returned to pool");
                    }
                    try {
                        return method.invoke(raw, args);
                    } catch (InvocationTargetException e) {
                        throw e.getCause();
                    }
            }
        }
    }

    // ------------------------------------------------------------------ 상태 기록

    private void reportStatus() {
        try {
            validateIdle();
            int act;
            int idl;
            lock.lock();
            try {
                act = active;
                idl = idle.size();
            } finally {
                lock.unlock();
            }
            long tick = statusTick.incrementAndGet();
            if (tick % HISTORY_EVERY_TICKS == 0) {
                recordHistory(act, idl);
            }
            if (tick % LOG_EVERY_TICKS == 0) {
                log.info("Pool status: active={}, idle={}, waiting={}, max={}", act, idl, waiting.get(), maxSize);
            }
        } catch (RuntimeException e) {
            log.warn("Pool status report failed: {}", e.toString());
        }
    }

    /** 유휴 커넥션 유효성 확인 (끊긴 커넥션 정리, DB 쪽 idle 세션 갱신) */
    private void validateIdle() {
        int n = idle.size();
        for (int i = 0; i < n; i++) {
            Connection raw = idle.pollLast();
            if (raw == null) {
                break;
            }
            boolean valid;
            try {
                valid = raw.isValid(2);
            } catch (SQLException e) {
                valid = false;
            }
            if (valid) {
                idle.offerFirst(raw);
            } else {
                closeQuietly(raw);
                lock.lock();
                try {
                    total--;
                } finally {
                    lock.unlock();
                }
            }
        }
    }

    /** TB_DB_POOL_HIST 기록. 대여 가능한 유휴 커넥션이 있을 때만 (풀이 바쁠 때 기록 때문에 대기하지 않음) */
    private void recordHistory(int act, int idl) {
        Connection raw = idle.pollFirst();
        if (raw == null) {
            log.debug("Pool history skipped: no idle connection");
            return;
        }
        String sql = "INSERT INTO TB_DB_POOL_HIST (SERVER_ID, PROC_ID, SAMPLE_DT, ACTIVE_CNT, IDLE_CNT, MAX_SIZE, WAIT_CNT, TIMEOUT_CNT) "
                + "VALUES (?, ?, SYSTIMESTAMP, ?, ?, ?, ?, ?)";
        try (PreparedStatement ps = raw.prepareStatement(sql)) {
            ps.setString(1, ConfigLoader.getServerId());
            ps.setString(2, ConfigLoader.getProcId());
            ps.setInt(3, act);
            ps.setInt(4, idl);
            ps.setInt(5, maxSize);
            ps.setInt(6, waiting.get());
            ps.setLong(7, timeoutCount.getAndSet(0));
            ps.executeUpdate();
            raw.commit();
        } catch (SQLException e) {
            log.debug("Pool history insert failed: {}", e.getMessage());
        } finally {
            idle.offerFirst(raw);
        }
    }

    public int getActiveCount() {
        return active;
    }

    public int getIdleCount() {
        return idle.size();
    }

    public int getWaitingCount() {
        return waiting.get();
    }

    public int getMaxSize() {
        return maxSize;
    }

    public int getMinSize() {
        return minSize;
    }

    public void shutdown() {
        statusExecutor.shutdownNow();
        Connection c;
        while ((c = idle.pollFirst()) != null) {
            closeQuietly(c);
        }
    }

    private static void closeQuietly(Connection c) {
        try {
            c.close();
        } catch (SQLException ignore) {
            // ignore
        }
    }

    private static String oraCode(int code) {
        return String.format("ORA-%05d", code);
    }

    private static String firstLine(String msg) {
        if (msg == null) {
            return "";
        }
        int idx = msg.indexOf('\n');
        return idx < 0 ? msg.trim() : msg.substring(0, idx).trim();
    }
}
