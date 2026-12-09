package com.pht.common.rv;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.tibco.tibrv.Tibrv;
import com.tibco.tibrv.TibrvDispatcher;
import com.tibco.tibrv.TibrvException;
import com.tibco.tibrv.TibrvListener;
import com.tibco.tibrv.TibrvMsg;
import com.tibco.tibrv.TibrvQueue;
import com.tibco.tibrv.TibrvRvdTransport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * TIBCO Rendezvous 래퍼.
 * <p>
 * - rv.service / rv.network / rv.daemon 으로 rvd transport 를 만든다.
 * - RV 는 non-buffered 전송이다. send() 가 성공해도 수신 측 도달은 보장되지 않으며,
 *   수신 측 부하·daemon 연결·네트워크 문제로 메시지가 조용히 유실될 수 있다.
 * - _RV.> advisory 를 구독해 "RV advisory:" 로그로 남긴다 (별도 파일, Splunk sourcetype=pht:rv).
 * - 수신 큐는 rv.pending.msg.limit 개까지 쌓이며, 초과 시 오래된 이벤트부터 버린다.
 * - rvd 연결 끊김 advisory 를 받으면 transport 를 다시 만들고 구독을 복구한다.
 */
public class RvTransportWrapper {

    private static final Logger log = LoggerFactory.getLogger(RvTransportWrapper.class);
    private static final String ADVISORY_SUBJECT = "_RV.>";

    private static volatile RvTransportWrapper shared;

    private final String service;
    private final String network;
    private final String daemon;
    private final int pendingLimit;

    private volatile TibrvRvdTransport transport;
    private TibrvQueue queue;
    private TibrvDispatcher dispatcher;
    private TibrvListener advisoryListener;
    private volatile boolean closed;

    private final Map<String, RvMessageCallback> subscriptions = new ConcurrentHashMap<>();
    private final Map<String, TibrvListener> listeners = new ConcurrentHashMap<>();
    private final List<RvMessageCallback> advisoryHandlers = new CopyOnWriteArrayList<>();
    private final AtomicBoolean reconnecting = new AtomicBoolean(false);
    private final ExecutorService reconnectExecutor = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "rv-reconnect");
        t.setDaemon(true);
        return t;
    });

    public RvTransportWrapper() {
        this(ConfigLoader.get("rv.service", "7500"), ConfigLoader.get("rv.network", ""),
                ConfigLoader.get("rv.daemon", "tcp:7500"));
    }

    public RvTransportWrapper(String service, String network, String daemon) {
        this.service = service;
        this.network = network;
        this.daemon = daemon;
        this.pendingLimit = ConfigLoader.getInt("rv.pending.msg.limit", 200);
    }

    /** 프로세스 공용 인스턴스 (알람 브로드캐스트, 발행/구독 공용). open() 은 기동 시 Main 에서 호출 */
    public static RvTransportWrapper getInstance() {
        RvTransportWrapper w = shared;
        if (w == null) {
            synchronized (RvTransportWrapper.class) {
                w = shared;
                if (w == null) {
                    w = new RvTransportWrapper();
                    shared = w;
                }
            }
        }
        return w;
    }

    /** transport 생성 + advisory 구독 + dispatcher 기동 */
    public synchronized void open() throws TibrvException {
        try {
            if (!Tibrv.isValid()) {
                Tibrv.open(Tibrv.IMPL_NATIVE);
            }
            TibrvRvdTransport t = new TibrvRvdTransport(service, network, daemon);
            t.setDescription(ConfigLoader.getServerId() + "/" + ConfigLoader.getProcId());
            if (queue == null) {
                queue = new TibrvQueue();
                queue.setName("pht-main");
                queue.setLimitPolicy(TibrvQueue.DISCARD_FIRST, pendingLimit, 1);
                dispatcher = new TibrvDispatcher("rv-dispatcher", queue);
            }
            transport = t;
            advisoryListener = new TibrvListener(queue, (listener, msg) -> onAdvisory(msg), t, ADVISORY_SUBJECT, null);
            closed = false;
            log.info("RV transport created: service={}, network={}, daemon={}", service, network, daemon);
        } catch (TibrvException e) {
            AlarmManager.raise(AlarmCode.RV_TRANSPORT_FAILED, AlarmContext.none(),
                    "RV transport create failed: service={}, network={}, daemon={}, cause={}", service, network, daemon, e.getMessage());
            throw e;
        }
    }

    /** 메시지 발행. 성공 반환이 수신 보장을 의미하지 않는다 (non-buffered). */
    public void send(String subject, TibrvMsg msg) throws TibrvException {
        TibrvRvdTransport t = transport;
        if (t == null) {
            throw new IllegalStateException("RV transport not open");
        }
        msg.setSendSubject(subject);
        t.send(msg);
    }

    /**
     * subject 구독. 콜백은 rv-dispatcher 스레드 1개에서 순서대로 호출된다.
     */
    public synchronized TibrvListener createListener(String subject, RvMessageCallback callback) throws TibrvException {
        subscriptions.put(subject, callback);
        if (callback != null) {
            addAdvisoryHandler(callback);
        }
        TibrvListener l = new TibrvListener(queue, (listener, msg) -> callback.onMsg(msg.getSendSubject(), msg),
                transport, subject, null);
        listeners.put(subject, l);
        log.info("RV listener created: subject={}", subject);
        return l;
    }

    /** advisory 를 별도로 받아야 하는 컴포넌트 등록 (예: 수신 측 slow consumer 알람) */
    public void addAdvisoryHandler(RvMessageCallback handler) {
        if (!advisoryHandlers.contains(handler)) {
            advisoryHandlers.add(handler);
        }
    }

    private void onAdvisory(TibrvMsg msg) {
        String name = msg.getSendSubject();
        log.warn("RV advisory: {} {}", name, msg);
        if (name != null && name.contains(".SYSTEM.RVD.DISCONNECTED")) {
            onDaemonDisconnect();
        }
        for (RvMessageCallback h : advisoryHandlers) {
            try {
                h.onAdvisory(name, msg);
            } catch (RuntimeException e) {
                log.error("advisory handler error: {}", h.getClass().getSimpleName(), e);
            }
        }
    }

    /** rvd 연결 끊김 → transport 재생성 (별도 스레드, 성공할 때까지 반복) */
    void onDaemonDisconnect() {
        if (!reconnecting.compareAndSet(false, true)) {
            return;
        }
        reconnectExecutor.execute(() -> {
            int attempt = 0;
            try {
                while (!closed) {
                    attempt++;
                    AlarmManager.raise(AlarmCode.RV_DAEMON_RECONNECT, AlarmContext.none(),
                            "RV daemon disconnected, reconnecting: daemon={}, attempt={}", daemon, attempt);
                    try {
                        reopen();
                        log.info("RV daemon reconnected: daemon={}, attempt={}, listeners={}", daemon, attempt, listeners.size());
                        return;
                    } catch (TibrvException e) {
                        log.warn("RV reconnect failed: daemon={}, attempt={}, cause={}", daemon, attempt, e.getMessage());
                        Thread.sleep(Math.min(attempt * 2_000L, 30_000L));
                    }
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            } finally {
                reconnecting.set(false);
            }
        });
    }

    private synchronized void reopen() throws TibrvException {
        listeners.values().forEach(TibrvListener::destroy);
        listeners.clear();
        if (advisoryListener != null) {
            advisoryListener.destroy();
        }
        if (transport != null) {
            transport.destroy();
            transport = null;
        }
        open();
        for (Map.Entry<String, RvMessageCallback> e : subscriptions.entrySet()) {
            createListener(e.getKey(), e.getValue());
        }
    }

    /** 수신 큐에 쌓인 이벤트 수 */
    public int getPendingCount() {
        try {
            return queue == null ? 0 : queue.getCount();
        } catch (TibrvException e) {
            return -1;
        }
    }

    public boolean isOpen() {
        return transport != null && !closed;
    }

    public synchronized void close() {
        closed = true;
        listeners.values().forEach(TibrvListener::destroy);
        listeners.clear();
        if (advisoryListener != null) {
            advisoryListener.destroy();
        }
        if (dispatcher != null) {
            dispatcher.destroy();
        }
        if (queue != null) {
            queue.destroy();
        }
        if (transport != null) {
            transport.destroy();
            transport = null;
        }
        reconnectExecutor.shutdownNow();
        log.info("RV transport closed: daemon={}", daemon);
    }
}
