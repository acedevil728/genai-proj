package com.pht.common.alarm;

import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DbConnectionPool;
import com.pht.common.rv.RvTransportWrapper;
import com.tibco.tibrv.TibrvMsg;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.helpers.MessageFormatter;
import org.slf4j.spi.LocationAwareLogger;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.format.DateTimeFormatter;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/**
 * 알람 발생 진입점.
 * <p>
 * raise() 한 번에 다음 세 가지를 수행한다.
 * <ol>
 *   <li>알람 로그 한 줄 기록 (호출 클래스:라인 기준, "ALARM code=..." 형식) — 동기</li>
 *   <li>TB_ALARM_HIST INSERT — 비동기 (alarm-dispatcher 스레드)</li>
 *   <li>RV FAB1.PHT.ALARM.{MODULE} 브로드캐스트 — 비동기, 실패 시 COM-W-9030</li>
 * </ol>
 * DB·RV 장애 중에도 업무 스레드가 막히지 않도록 저장/전송은 큐에 넣고 바로 반환한다.
 * <p>
 * 같은 프로세스에서 같은 코드가 alarm.dedup.sec(기본 300초) 안에 다시 발생하면
 * 로그·DB·RV 모두 생략하고 DEBUG 로그만 남긴다. (Lot·파일이 달라도 코드 기준으로 묶인다)
 */
public final class AlarmManager {

    private static final Logger log = LoggerFactory.getLogger(AlarmManager.class);
    private static final String FQCN = AlarmManager.class.getName();
    private static final StackWalker WALKER = StackWalker.getInstance(StackWalker.Option.RETAIN_CLASS_REFERENCE);
    private static final DateTimeFormatter ID_DATE = DateTimeFormatter.ofPattern("yyyyMMdd");

    private static final String INSERT_SQL =
            "INSERT INTO TB_ALARM_HIST (ALARM_ID, ALARM_CODE, OCCUR_DT, SERVER_ID, PROC_ID, LOT_ID, EQP_ID, TXID, MESSAGE, STATUS) "
                    + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEW')";
    private static final String NEXT_ID_SQL =
            "SELECT 'ALM-' || TO_CHAR(SYSDATE, 'YYYYMMDD') || '-' || LPAD(SEQ_ALARM_ID.NEXTVAL, 6, '0') FROM DUAL";

    /** dispatcher 스레드가 지금 무엇을 하는 중인지 (중첩 알람의 재귀 저장/전송 방지) */
    private static final ThreadLocal<String> DISPATCH_PHASE = new ThreadLocal<>();
    private static final AtomicLong LOCAL_SEQ = new AtomicLong();
    /** 코드별 마지막 발생 시각 (중복 억제용, 프로세스 단위) */
    private static final Map<String, Long> LAST_RAISED = new ConcurrentHashMap<>();

    private static final ThreadPoolExecutor DISPATCHER = new ThreadPoolExecutor(1, 1, 0L, TimeUnit.MILLISECONDS,
            new LinkedBlockingQueue<>(10_000),
            r -> {
                Thread t = new Thread(r, "alarm-dispatcher");
                t.setDaemon(true);
                return t;
            },
            (r, executor) -> log.warn("Alarm dispatch queue full, alarm dropped from DB/RV (log only)"));

    private AlarmManager() {
    }

    /**
     * 알람 발생.
     *
     * @param code     알람 코드 (AlarmCode 상수 또는 "XXX-E-0000" 리터럴)
     * @param ctx      상관 키 (TXID, Lot, 설비, Wafer, 파일)
     * @param template SLF4J 형식 메시지 템플릿
     * @param args     템플릿 인자
     */
    public static void raise(String code, AlarmContext ctx, String template, Object... args) {
        if (ctx == null) {
            ctx = AlarmContext.none();
        }
        // 같은 프로세스에서 같은 코드가 alarm.dedup.sec 안에 다시 나면 생략 (알람 폭주 방지)
        long now = System.currentTimeMillis();
        long dedupMs = ConfigLoader.getLong("alarm.dedup.sec", 300L) * 1000L;
        Long last = LAST_RAISED.get(code);
        if (last != null && now - last < dedupMs) {
            log.debug("Alarm suppressed (dedup): code={}, last={}s ago", code, (now - last) / 1000L);
            return;
        }
        LAST_RAISED.put(code, now);

        String message = MessageFormatter.arrayFormat(template, args).getMessage();
        AlarmEvent event = AlarmEvent.from(code, ctx, message);

        writeAlarmLog(event);

        // dispatcher 스레드 안에서 다시 발생한 알람(DB 접속 실패, 브로드캐스트 실패 등)은 같은 경로를 다시 타지 않게 한다
        String phase = DISPATCH_PHASE.get();
        if ("PERSIST".equals(phase)) {
            event.setSkipPersist(true);
        } else if ("BROADCAST".equals(phase)) {
            event.setSkipBroadcast(true);
        }
        DISPATCHER.execute(() -> dispatch(event));
    }

    private static void writeAlarmLog(AlarmEvent e) {
        StringBuilder sb = new StringBuilder(256);
        sb.append("ALARM code=").append(e.getAlarmCode());
        append(sb, "lot", e.getLotId());
        append(sb, "eqp", e.getEqpId());
        append(sb, "wafer", e.getWaferId());
        append(sb, "txid", e.getTxId());
        append(sb, "file", e.getFileName());
        if (e.getFileSize() >= 0) {
            sb.append(" size=").append(e.getFileSize());
        }
        sb.append(" msg=\"").append(e.getMessage()).append('"');

        int level = switch (e.getLevel()) {
            case "F", "E" -> LocationAwareLogger.ERROR_INT;
            case "W" -> LocationAwareLogger.WARN_INT;
            default -> LocationAwareLogger.INFO_INT;
        };
        // 호출한 클래스 이름·라인으로 찍히도록 caller 의 logger 에 FQCN 을 넘긴다
        Class<?> caller = WALKER.walk(s -> s.map(StackWalker.StackFrame::getDeclaringClass)
                .filter(c -> c != AlarmManager.class)
                .findFirst()
                .orElse(AlarmManager.class));
        Logger target = LoggerFactory.getLogger(caller);
        if (target instanceof LocationAwareLogger lal) {
            lal.log(null, FQCN, level, sb.toString(), null, null);
        } else {
            target.error(sb.toString());
        }
    }

    private static void append(StringBuilder sb, String key, String value) {
        if (value != null && !value.isEmpty()) {
            sb.append(' ').append(key).append('=').append(value);
        }
    }

    private static void dispatch(AlarmEvent event) {
        try {
            if (!event.isSkipPersist()) {
                DISPATCH_PHASE.set("PERSIST");
                persist(event);
            }
            if (event.getAlarmId() == null) {
                event.setAlarmId(localAlarmId(event));
            }
            if (!event.isSkipBroadcast()) {
                DISPATCH_PHASE.set("BROADCAST");
                broadcast(event);
            }
        } catch (RuntimeException e) {
            log.error("Alarm dispatch error: {}", event, e);
        } finally {
            DISPATCH_PHASE.remove();
        }
    }

    /** TB_ALARM_HIST 저장. 실패해도 알람 로그는 이미 남았으므로 경고만 남긴다. */
    private static void persist(AlarmEvent e) {
        try (Connection conn = DbConnectionPool.getInstance().getConnection()) {
            try (PreparedStatement idPs = conn.prepareStatement(NEXT_ID_SQL);
                 ResultSet rs = idPs.executeQuery()) {
                if (rs.next()) {
                    e.setAlarmId(rs.getString(1));
                }
            }
            try (PreparedStatement ps = conn.prepareStatement(INSERT_SQL)) {
                ps.setString(1, e.getAlarmId());
                ps.setString(2, e.getAlarmCode());
                ps.setTimestamp(3, Timestamp.from(e.getOccurTime().toInstant()));
                ps.setString(4, e.getServerId());
                ps.setString(5, e.getProcId());
                ps.setString(6, e.getLotId());
                ps.setString(7, e.getEqpId());
                ps.setString(8, e.getTxId());
                ps.setString(9, truncate(e.getMessage(), 1000));
                ps.executeUpdate();
            }
            conn.commit();
        } catch (SQLException | RuntimeException ex) {
            log.warn("Alarm history insert failed: code={}, cause={}", e.getAlarmCode(), ex.getMessage());
        }
    }

    /** RV 브로드캐스트. UI·알람 수집기가 FAB1.PHT.ALARM.> 를 구독한다. */
    private static void broadcast(AlarmEvent e) {
        String subject = ConfigLoader.get("alarm.subject.prefix", "FAB1.PHT.ALARM") + "." + e.getModule();
        try {
            TibrvMsg msg = new TibrvMsg();
            msg.update("ALARM_ID", e.getAlarmId());
            msg.update("ALARM_CODE", e.getAlarmCode());
            msg.update("LEVEL", e.getLevel());
            msg.update("MODULE", e.getModule());
            msg.update("SERVER", e.getServerId());
            msg.update("PROCESS", e.getProcId());
            msg.update("OCCUR_TIME", e.occurTimeText());
            msg.update("LOT_ID", nvl(e.getLotId()));
            msg.update("EQP_ID", nvl(e.getEqpId()));
            msg.update("WAFER_ID", nvl(e.getWaferId()));
            msg.update("TXID", nvl(e.getTxId()));
            msg.update("MESSAGE", e.getMessage());
            RvTransportWrapper.getInstance().send(subject, msg);
        } catch (Exception ex) {
            AlarmManager.raise("COM-W-9030", AlarmContext.of(e.getTxId()).lot(e.getLotId()).eqp(e.getEqpId()),
                    "Alarm broadcast failed: code={}, subject={}, cause={}", e.getAlarmCode(), subject, ex.getMessage());
        }
    }

    /** DB 저장 실패 시 사용하는 로컬 알람 ID (서버/프로세스 내 유일) */
    private static String localAlarmId(AlarmEvent e) {
        return "ALM-" + e.getOccurTime().format(ID_DATE) + "-L" + e.getProcId() + "-" + LOCAL_SEQ.incrementAndGet();
    }

    private static String nvl(String s) {
        return s == null ? "" : s;
    }

    private static String truncate(String s, int max) {
        return s == null || s.length() <= max ? s : s.substring(0, max);
    }

    /** 종료 시 남은 알람을 최대 timeoutMs 동안 처리한다. */
    public static void shutdown(long timeoutMs) {
        DISPATCHER.shutdown();
        try {
            if (!DISPATCHER.awaitTermination(timeoutMs, TimeUnit.MILLISECONDS)) {
                log.warn("Alarm dispatcher not drained: remaining={}", DISPATCHER.getQueue().size());
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
