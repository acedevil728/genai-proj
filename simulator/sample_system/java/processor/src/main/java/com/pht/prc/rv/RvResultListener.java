package com.pht.prc.rv;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvMessageCallback;
import com.pht.common.rv.RvTransportWrapper;
import com.pht.prc.judge.JudgeResult;
import com.pht.prc.judge.SpecJudge;
import com.pht.prc.master.LithoCellMatcher;
import com.pht.prc.master.RecipeMapper;
import com.pht.prc.master.ReticleValidator;
import com.pht.prc.store.LotResult;
import com.pht.prc.store.ProcessHistoryDao;
import com.pht.prc.store.RecvHistoryDao;
import com.pht.prc.store.StoreException;
import com.tibco.tibrv.TibrvException;
import com.tibco.tibrv.TibrvMsg;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 결과 메시지 수신 리스너 (리스너 프로세스 prc-p01 에서 동작).
 * <p>
 * PRC 서버 2대가 같은 subject 를 multicast 로 모두 받는다.
 * <ul>
 *   <li>공통(PRIMARY / STANDBY): subject 별 SEQ_NO 검사, advisory 처리, 수신 이력(TB_RV_RECV_HIST) 기록</li>
 *   <li>PRIMARY 만: 기준정보 매핑 → Spec 판정 → 저장</li>
 * </ul>
 * 역할은 prc.role (TB_CONFIG 서버별 값). PRIMARY 장애 시 STANDBY 를 PRIMARY 로 바꿔 재기동한다.
 */
public class RvResultListener implements RvMessageCallback {

    private static final Logger log = LoggerFactory.getLogger(RvResultListener.class);

    public static final List<String> SUBJECTS = List.of(
            "FAB1.PHT.TRK.SUMMARY", "FAB1.PHT.SCN.RESULT", "FAB1.PHT.TRK.EVENT", "FAB1.PHT.SCN.EVENT");

    /** 미수신 점검 대상. EVENT subject 는 시간당 1회 발행이라 제외 */
    private static final List<String> IDLE_CHECK_SUBJECTS = List.of("FAB1.PHT.TRK.SUMMARY", "FAB1.PHT.SCN.RESULT");

    private static final String SUBJECT_TRK_SUMMARY = "FAB1.PHT.TRK.SUMMARY";
    private static final String SUBJECT_SCN_RESULT = "FAB1.PHT.SCN.RESULT";

    private final String serverId = ConfigLoader.getServerId();
    private final boolean primary = "PRIMARY".equalsIgnoreCase(ConfigLoader.get("prc.role"));
    private final int idleWarnMin = ConfigLoader.getInt("rv.idle.warn.min");
    private final long startedAt = System.currentTimeMillis();

    private final Map<String, Long> lastSeq = new ConcurrentHashMap<>();
    private final Map<String, Long> lastRecvAt = new ConcurrentHashMap<>();
    private final Set<String> idleNotified = ConcurrentHashMap.newKeySet();
    /** Track Summary 는 받았고 Scanner Result 를 기다리는 Lot → Summary 수신 시각 */
    private final Map<String, Long> awaitingScannerResult = new ConcurrentHashMap<>();

    private final RecvHistoryDao recvHistoryDao = new RecvHistoryDao();
    private final ProcessHistoryDao processHistoryDao = new ProcessHistoryDao();
    private final RecipeMapper recipeMapper = new RecipeMapper();
    private final ReticleValidator reticleValidator = new ReticleValidator();
    private final LithoCellMatcher cellMatcher = new LithoCellMatcher(processHistoryDao);
    private final SpecJudge specJudge = new SpecJudge();

    /** 구독 시작. createListener 가 이 객체를 advisory 핸들러로도 등록한다 */
    public void start() throws TibrvException {
        RvTransportWrapper transport = RvTransportWrapper.getInstance();
        for (String subject : SUBJECTS) {
            transport.createListener(subject, this);
        }
        log.info("RvResultListener started: server={}, role={}, subjects={}", serverId, primary ? "PRIMARY" : "STANDBY", SUBJECTS);
    }

    /**
     * RV 수신 콜백.
     * PRIMARY 는 메시지 순서대로 처리하기 위해 콜백 스레드에서 매핑·판정·저장까지 바로 수행한다.
     */
    @Override
    public void onMsg(String subject, TibrvMsg msg) {
        long t0 = System.currentTimeMillis();
        ResultMessage m;
        try {
            m = ResultMessage.from(subject, msg);
        } catch (TibrvException | RuntimeException e) {
            log.error("Invalid message: subject={}, cause={}", subject, e.getMessage());
            return;
        }
        lastRecvAt.put(subject, t0);
        idleNotified.remove(subject);

        long seq = m.seqNo();
        boolean gap = false;
        Long last = lastSeq.get(subject);
        if (last != null && seq <= last) {
            AlarmContext ctx = AlarmContext.of(m.txId()).eqp(m.eqpId()).lot(m.lotId());
            AlarmManager.raise(AlarmCode.PRC_SEQ_DUPLICATE, ctx,
                    "Duplicate sequence received: subject={}, seq={}", subject, seq);
            if (!m.resend()) {
                recvHistoryDao.insert(subject, seq, m.lotId(), m.txId(), serverId, false);
                return; // 재전송이 아닌 중복은 처리하지 않음
            }
        } else if (last != null && seq != last + 1) {
            gap = true;
            AlarmContext ctx = AlarmContext.of(m.txId()).eqp(m.eqpId()).lot(m.lotId());
            AlarmManager.raise(AlarmCode.PRC_SEQ_GAP, ctx,
                    "RV sequence gap: subject={}, expected={}, actual={}", subject, last + 1, seq);
        }
        if (last == null || seq > last) {
            lastSeq.put(subject, seq);
        }
        recvHistoryDao.insert(subject, seq, m.lotId(), m.txId(), serverId, gap);

        if (!primary) {
            return; // STANDBY: 수신 이력·seq 검사까지만
        }

        if (SUBJECT_TRK_SUMMARY.equals(subject)) {
            awaitingScannerResult.putIfAbsent(m.lotId(), t0);
        } else if (SUBJECT_SCN_RESULT.equals(subject)) {
            awaitingScannerResult.remove(m.lotId());
        }

        process(m, t0);
        log.info("Processed: subject={}, seq={}, lot={}, elapsed={}ms", subject, seq, m.lotId(), System.currentTimeMillis() - t0);
    }

    /**
     * 매핑 → 판정 → 저장 (PRIMARY).
     */
    private void process(ResultMessage m, long startMs) {
        String lotId = m.lotId();
        String job = m.dataKind();
        try {
            if ("EVENT".equals(m.dataKind())) {
                processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "OK", null);
                return;
            }

            RecipeMapper.RecipeInfo recipe = recipeMapper.resolve(m.recipeId(), m.product(), m.layer(), lotId, m.txId());
            if (recipe == null) {
                processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "FAIL", "recipe not found: " + m.recipeId());
                return;
            }

            int waferCnt = m.waferCount();
            String cellId = cellMatcher.match(lotId, m.eqpId(), waferCnt, m.txId());
            if (cellId == null) {
                processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "FAIL", "cell not found: " + m.eqpId());
                return;
            }

            if ("RESULT".equals(m.dataKind())
                    && !reticleValidator.validate(m.reticleId(), lotId, m.txId(), m.eqpId())) {
                processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "FAIL", "reticle not found: " + m.reticleId());
                return;
            }

            List<JudgeResult> judged = specJudge.judge(m, recipe.recipeId());
            String eqpType = "RESULT".equals(m.dataKind()) ? "SCANNER" : "TRACK";
            processHistoryDao.saveResult(new LotResult(lotId, m.txId(), m.eqpId(), eqpType, cellId,
                    recipe.recipeId(), m.reticleId(), recipe.product(), recipe.layer(), waferCnt, judged));
            processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "OK", null);
        } catch (StoreException e) {
            processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "FAIL", e.getMessage());
        } catch (RuntimeException e) {
            log.error("Process failed: lot={}, txid={}, cause={}", lotId, m.txId(), e.getMessage(), e);
            processHistoryDao.insertHistory(lotId, m.txId(), job, startMs, "FAIL", e.toString());
        }
    }

    /**
     * RV advisory 콜백 (_RV.>). 유실·지연 관련 advisory 만 알람.
     */
    @Override
    public void onAdvisory(String name, TibrvMsg msg) {
        if (name != null && (name.contains("DATALOSS") || name.contains("SLOWCONSUMER"))) {
            AlarmContext ctx = AlarmContext.of(null);
            AlarmManager.raise(AlarmCode.PRC_RV_ADVISORY, ctx,
                    "RV advisory received: name={}, detail={}", name, String.valueOf(msg));
        } else {
            log.debug("RV advisory ignored: {}", name);
        }
    }

    /**
     * 미수신 점검 (1분 주기 타이머).
     * <ul>
     *   <li>subject 단위: TRK.SUMMARY / SCN.RESULT 가 rv.idle.warn.min 동안 한 건도 없으면 경고 (두 서버 공통)</li>
     *   <li>Lot 단위: Track Summary 수신 후 rv.idle.warn.min 안에 Scanner Result 가 없으면 경고 (PRIMARY)</li>
     * </ul>
     */
    public void checkIdle() {
        long now = System.currentTimeMillis();
        List<Object[]> idle = new ArrayList<>(); // subject, idleMin, lot

        for (String subject : IDLE_CHECK_SUBJECTS) {
            long last = lastRecvAt.getOrDefault(subject, startedAt);
            long idleMin = (now - last) / 60_000L;
            if (idleMin >= idleWarnMin && idleNotified.add(subject)) {
                idle.add(new Object[]{subject, idleMin, null});
            }
        }

        if (primary) {
            Iterator<Map.Entry<String, Long>> it = awaitingScannerResult.entrySet().iterator();
            while (it.hasNext()) {
                Map.Entry<String, Long> e = it.next();
                long idleMin = (now - e.getValue()) / 60_000L;
                if (idleMin >= idleWarnMin) {
                    idle.add(new Object[]{SUBJECT_SCN_RESULT, idleMin, e.getKey()});
                    it.remove();
                }
            }
        }

        for (Object[] c : idle) {
            String lotId = (String) c[2];
            AlarmContext ctx = AlarmContext.of(null).lot(lotId);
            AlarmManager.raise(AlarmCode.PRC_NO_MESSAGE, ctx,
                    "No message received: subject={}, idleMin={}, lot={}", c[0], c[1], lotId == null ? "-" : lotId);
        }
    }

    public boolean isPrimary() {
        return primary;
    }
}
