package com.pht.col.edi;

import com.pht.col.InterfaceConfig;
import com.pht.col.RetryPolicy;
import com.pht.col.dao.CollectHistory;
import com.pht.col.dao.CollectHistoryDao;
import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.util.TxContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.Duration;

/**
 * 설비 EDI(HTTP) 수집 — Track 설비 Lot 단위 파라미터 JSON.
 * <p>
 * 설비 EDI 서비스는 응답이 불안정해 타임아웃·연결 거부·5xx 가 자주 난다. 보통 2~3회 안에 정상 응답하므로
 * 최초 1회 + RETRY_CNT 회 재시도하며, 재시도마다 COL-W-1102, 모두 실패하면 COL-E-1103.
 * 4xx 는 재시도하지 않는다 (Lot 미존재 등).
 */
public class HttpEdiCollector {

    private static final Logger log = LoggerFactory.getLogger(HttpEdiCollector.class);
    private static final int BODY_PREVIEW = 200;

    private final CollectHistoryDao historyDao;
    private final String endpointTemplate = ConfigLoader.get("edi.endpoint.template",
            "http://{eqpHost}:8081/edi/v1/lots/{lotId}/params");
    private final Path storeRoot = Paths.get(ConfigLoader.get("local.store.path", "/data/pht/collect"));
    private final HttpClient client = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(5))
            .build();

    public HttpEdiCollector(CollectHistoryDao historyDao) {
        this.historyDao = historyDao;
    }

    /** Track-out 후 아직 EDI 수집이 안 된 Lot 들을 순서대로 요청 */
    public void collect(InterfaceConfig cfg) throws InterruptedException {
        for (String lotId : historyDao.findPendingEdiLots(cfg.getIfId(), cfg.getEqpId())) {
            String txId = TxContext.newTxId();
            String fileName = cfg.getFilePattern().replace("{lot}", lotId);
            long start = System.currentTimeMillis();
            int[] attempts = new int[1];
            String body = request(cfg, lotId, txId, attempts);
            long elapsed = System.currentTimeMillis() - start;
            if (body == null) {
                historyDao.insert(CollectHistory.fail(cfg.getIfId(), lotId, txId, "HTTP", fileName, -1L, attempts[0], elapsed,
                        "EDI request failed"));
                continue;
            }
            Path target = storeRoot.resolve(cfg.getIfId()).resolve(fileName);
            try {
                Files.createDirectories(target.getParent());
                Files.writeString(target, body, StandardCharsets.UTF_8);
                historyDao.insert(CollectHistory.success(cfg.getIfId(), lotId, txId, "HTTP", fileName,
                        Files.size(target), attempts[0], elapsed));
            } catch (IOException e) {
                log.error("EDI result write failed: path={}, cause={}", target, e.getMessage());
                historyDao.insert(CollectHistory.fail(cfg.getIfId(), lotId, txId, "HTTP", fileName, body.length(), attempts[0],
                        elapsed, e.getMessage()));
            }
        }
    }

    /**
     * EDI 호출. 정상 응답 본문을 반환하고, 재시도 소진·응답 오류 시 null.
     *
     * @param attemptsOut [0] 에 실제 시도 횟수를 담는다
     */
    public String request(InterfaceConfig cfg, String lotId, String txId, int[] attemptsOut) throws InterruptedException {
        String eqp = cfg.getEqpId();
        RetryPolicy policy = RetryPolicy.of(cfg);
        AlarmContext ctx = AlarmContext.of(txId).eqp(eqp).lot(lotId);
        URI uri = URI.create(endpointTemplate.replace("{eqpHost}", cfg.getEndpoint()).replace("{lotId}", lotId));
        HttpRequest req = HttpRequest.newBuilder(uri)
                .timeout(Duration.ofSeconds(cfg.getTimeoutSec()))
                .header("Accept", "application/json")
                .GET()
                .build();
        String lastCause = null;

        for (int attempt = 1; attempt <= policy.maxAttempts(); attempt++) {
            attemptsOut[0] = attempt;
            log.info("EDI request: eqp={}, lot={}, attempt={}", eqp, lotId, attempt);
            long t0 = System.currentTimeMillis();
            try {
                HttpResponse<String> resp = client.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
                String body = resp.body() == null ? "" : resp.body();
                log.info("EDI response: eqp={}, status={}, bytes={}, elapsed={}ms, attempt={}",
                        eqp, resp.statusCode(), body.getBytes(StandardCharsets.UTF_8).length, System.currentTimeMillis() - t0, attempt);
                if (resp.statusCode() >= 500) {
                    throw new IOException("HTTP " + resp.statusCode());
                }
                if (resp.statusCode() != 200) {
                    log.warn("EDI request rejected: eqp={}, lot={}, status={}", eqp, lotId, resp.statusCode());
                    return null;
                }
                return parseResponse(ctx, eqp, resp.statusCode(), body);
            } catch (IOException e) {
                // HttpTimeoutException, ConnectException 포함
                lastCause = e.getClass().getSimpleName() + (e.getMessage() != null ? ": " + e.getMessage() : "");
                log.warn("EDI call error: eqp={}, attempt={}, cause={}", eqp, attempt, lastCause);
                if (policy.canRetry(attempt)) {
                    AlarmManager.raise(AlarmCode.COL_EDI_RETRY, ctx,
                            "EDI request retry: eqp={}, attempt={}, cause={}", eqp, attempt, lastCause);
                    policy.sleepBeforeRetry(attempt);
                } else {
                    AlarmManager.raise(AlarmCode.COL_EDI_EXHAUSTED, ctx,
                            "EDI retry exhausted: eqp={}, attempts={}, lastCause={}", eqp, attempt, lastCause);
                }
            }
        }
        return null;
    }

    /** HTTP 200 이지만 본문이 JSON 이 아닌 경우 (설비 SW 오류 페이지 등) */
    String parseResponse(AlarmContext ctx, String eqp, int status, String body) {
        String trimmed = body.trim();
        if (!(trimmed.startsWith("{") || trimmed.startsWith("["))) {
            String preview = trimmed.length() > BODY_PREVIEW ? trimmed.substring(0, BODY_PREVIEW) + "..." : trimmed;
            AlarmManager.raise(AlarmCode.COL_EDI_BAD_RESPONSE, ctx,
                    "EDI invalid response: eqp={}, status={}, body={}", eqp, status, preview);
            return null;
        }
        return trimmed;
    }
}
