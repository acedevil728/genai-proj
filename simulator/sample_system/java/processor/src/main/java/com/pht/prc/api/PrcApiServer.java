package com.pht.prc.api;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.rv.RvTransportWrapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import com.tibco.tibrv.TibrvException;
import com.tibco.tibrv.TibrvMsg;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeParseException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 모니터링 UI(WPF)용 REST API 서버 (PHT-PRC-01, 포트 api.port).
 * <pre>
 * GET  /api/alarms?from=&amp;limit=      알람 이력 (alarm_id, alarm_code, level, module, server, process, occur_time, ...)
 * GET  /api/lots/{lotId}/status        Lot 처리 현황 (Lot 이력, 처리 이력, 수신 이력)
 * POST /api/reprocess                  {lot_id, scope(ALL|TRK|SCN), requester, request_time} → FAB1.PHT.CTRL.REPROCESS 발행
 * POST /api/alarms/ui                  UI 알람 수신 → TB_ALARM_HIST 저장
 * </pre>
 */
public class PrcApiServer {

    private static final Logger log = LoggerFactory.getLogger(PrcApiServer.class);

    private static final String REPROCESS_SUBJECT = "FAB1.PHT.CTRL.REPROCESS";
    private static final Set<String> SCOPES = Set.of("ALL", "TRK", "SCN");
    private static final int DEFAULT_LIMIT = 200;
    private static final int MAX_LIMIT = 2000;

    private final int port;
    private final ApiQueryDao dao = new ApiQueryDao();
    private HttpServer server;

    public PrcApiServer() {
        this.port = ConfigLoader.getInt("api.port");
    }

    public void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/api/alarms", this::handleAlarms);
        server.createContext("/api/lots/", this::handleLotStatus);
        server.createContext("/api/reprocess", this::handleReprocess);
        server.setExecutor(Executors.newFixedThreadPool(8, r -> new Thread(r, "prc-api")));
        server.start();
        log.info("API server started: port={}", port);
    }

    /**
     * API 서버 종료 (배포·재기동 포함).
     */
    public void stop(String reason) {
        AlarmContext ctx = AlarmContext.of(null);
        AlarmManager.raise(AlarmCode.PRC_API_STOPPING, ctx,
                "API server stopping: reason={}", reason);
        if (server != null) {
            server.stop(2);
        }
    }

    // ------------------------------------------------------------------ handlers

    private void handleAlarms(HttpExchange ex) throws IOException {
        try {
            String path = ex.getRequestURI().getPath();
            if ("/api/alarms/ui".equals(path) && "POST".equals(ex.getRequestMethod())) {
                handleUiAlarm(ex);
                return;
            }
            if (!"GET".equals(ex.getRequestMethod())) {
                send(ex, 405, "{\"error\":\"method not allowed\"}");
                return;
            }
            Map<String, String> q = query(ex);
            Timestamp from = parseTime(q.get("from"), LocalDateTime.now().minusHours(24));
            int limit = Math.min(MAX_LIMIT, parseInt(q.get("limit"), DEFAULT_LIMIT));
            List<Map<String, Object>> alarms = dao.findAlarms(from, limit);
            send(ex, 200, Json.write(alarms));
        } catch (SQLException e) {
            log.error("Alarm query failed: {}", e.getMessage());
            send(ex, 500, "{\"error\":\"db error\"}");
        }
    }

    private void handleUiAlarm(HttpExchange ex) throws IOException, SQLException {
        String body = readBody(ex);
        String code = Json.field(body, "alarm_code");
        if (code == null) {
            send(ex, 400, "{\"error\":\"alarm_code required\"}");
            return;
        }
        String host = Json.field(body, "server");
        if (host == null) {
            host = ex.getRemoteAddress().getHostString();
        }
        Timestamp occur = parseTime(Json.field(body, "occur_time"), LocalDateTime.now());
        String alarmId = dao.insertUiAlarm(code, occur, host, nvl(Json.field(body, "process"), "PhotoMonitorUI"),
                Json.field(body, "lot_id"), Json.field(body, "eqp_id"), Json.field(body, "txid"),
                Json.field(body, "message"));
        log.debug("UI alarm stored: id={}, code={}, host={}", alarmId, code, host);
        send(ex, 201, "{\"alarm_id\":\"" + alarmId + "\"}");
    }

    private void handleLotStatus(HttpExchange ex) throws IOException {
        // /api/lots/{lotId}/status
        String[] seg = ex.getRequestURI().getPath().split("/");
        if (seg.length != 5 || !"status".equals(seg[4]) || !"GET".equals(ex.getRequestMethod())) {
            send(ex, 404, "{\"error\":\"not found\"}");
            return;
        }
        String lotId = URLDecoder.decode(seg[3], StandardCharsets.UTF_8);
        try {
            Map<String, Object> status = dao.findLotStatus(lotId);
            if (status == null) {
                send(ex, 404, "{\"error\":\"lot not found\",\"lot_id\":\"" + Json.escape(lotId) + "\"}");
                return;
            }
            send(ex, 200, Json.write(status));
        } catch (SQLException e) {
            log.error("Lot status query failed: lot={}, cause={}", lotId, e.getMessage());
            send(ex, 500, "{\"error\":\"db error\"}");
        }
    }

    private void handleReprocess(HttpExchange ex) throws IOException {
        if (!"POST".equals(ex.getRequestMethod())) {
            send(ex, 405, "{\"error\":\"method not allowed\"}");
            return;
        }
        String body = readBody(ex);
        String lotId = Json.field(body, "lot_id");
        String scope = nvl(Json.field(body, "scope"), "ALL").toUpperCase();
        String requester = nvl(Json.field(body, "requester"), ex.getRemoteAddress().getHostString());
        String requestTime = nvl(Json.field(body, "request_time"), OffsetDateTime.now().toString());
        if (lotId == null || lotId.isBlank() || !SCOPES.contains(scope)) {
            send(ex, 400, "{\"error\":\"lot_id and scope(ALL|TRK|SCN) required\"}");
            return;
        }
        try {
            TibrvMsg msg = new TibrvMsg();
            msg.add("LOT_ID", lotId);
            msg.add("SCOPE", scope);
            msg.add("REQUESTER", requester);
            msg.add("REQ_DT", requestTime);
            RvTransportWrapper.getInstance().send(REPROCESS_SUBJECT, msg);
            log.debug("Reprocess request published: lot={}, scope={}, requester={}", lotId, scope, requester);
            send(ex, 202, "{\"result\":\"ACCEPTED\",\"lot_id\":\"" + Json.escape(lotId) + "\"}");
        } catch (TibrvException | RuntimeException e) {
            log.error("Reprocess publish failed: lot={}, cause={}", lotId, e.getMessage());
            send(ex, 503, "{\"error\":\"rv publish failed\"}");
        }
    }

    // ------------------------------------------------------------------ util

    private static void send(HttpExchange ex, int status, String json) throws IOException {
        byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        ex.sendResponseHeaders(status, bytes.length);
        try (OutputStream os = ex.getResponseBody()) {
            os.write(bytes);
        }
    }

    private static String readBody(HttpExchange ex) throws IOException {
        try (InputStream in = ex.getRequestBody()) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static Map<String, String> query(HttpExchange ex) {
        Map<String, String> m = new HashMap<>();
        String raw = ex.getRequestURI().getRawQuery();
        if (raw == null) {
            return m;
        }
        for (String kv : raw.split("&")) {
            int eq = kv.indexOf('=');
            if (eq > 0) {
                m.put(kv.substring(0, eq), URLDecoder.decode(kv.substring(eq + 1), StandardCharsets.UTF_8));
            }
        }
        return m;
    }

    private static Timestamp parseTime(String s, LocalDateTime def) {
        if (s == null || s.isBlank()) {
            return Timestamp.valueOf(def);
        }
        try {
            return Timestamp.from(OffsetDateTime.parse(s).toInstant());
        } catch (DateTimeParseException e) {
            try {
                return Timestamp.valueOf(LocalDateTime.parse(s));
            } catch (DateTimeParseException e2) {
                return Timestamp.valueOf(def);
            }
        }
    }

    private static int parseInt(String s, int def) {
        try {
            return s == null ? def : Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return def;
        }
    }

    private static String nvl(String s, String def) {
        return s == null || s.isBlank() ? def : s;
    }

    /** 최소 JSON 직렬화/필드 추출 (외부 라이브러리 미사용) */
    static final class Json {

        private static final ZoneId ZONE = ZoneId.systemDefault();

        private Json() {
        }

        static String write(Object o) {
            StringBuilder sb = new StringBuilder();
            append(sb, o);
            return sb.toString();
        }

        @SuppressWarnings("unchecked")
        private static void append(StringBuilder sb, Object o) {
            if (o == null) {
                sb.append("null");
            } else if (o instanceof Map<?, ?> map) {
                sb.append('{');
                boolean first = true;
                for (Map.Entry<?, ?> e : map.entrySet()) {
                    if (!first) {
                        sb.append(',');
                    }
                    sb.append('"').append(escape(String.valueOf(e.getKey()))).append("\":");
                    append(sb, e.getValue());
                    first = false;
                }
                sb.append('}');
            } else if (o instanceof List<?> list) {
                sb.append('[');
                for (int i = 0; i < list.size(); i++) {
                    if (i > 0) {
                        sb.append(',');
                    }
                    append(sb, list.get(i));
                }
                sb.append(']');
            } else if (o instanceof Number || o instanceof Boolean) {
                sb.append(o);
            } else if (o instanceof Timestamp ts) {
                sb.append('"').append(ts.toLocalDateTime().atZone(ZONE).toOffsetDateTime()).append('"');
            } else {
                sb.append('"').append(escape(o.toString())).append('"');
            }
        }

        static String escape(String s) {
            StringBuilder sb = new StringBuilder(s.length() + 8);
            for (char c : s.toCharArray()) {
                switch (c) {
                    case '"' -> sb.append("\\\"");
                    case '\\' -> sb.append("\\\\");
                    case '\n' -> sb.append("\\n");
                    case '\r' -> sb.append("\\r");
                    case '\t' -> sb.append("\\t");
                    default -> {
                        if (c < 0x20) {
                            sb.append(String.format("\\u%04x", (int) c));
                        } else {
                            sb.append(c);
                        }
                    }
                }
            }
            return sb.toString();
        }

        /** 최상위 문자열/숫자 필드 값 추출. 없거나 null 이면 null */
        static String field(String json, String name) {
            if (json == null) {
                return null;
            }
            Pattern p = Pattern.compile("\"" + Pattern.quote(name) + "\"\\s*:\\s*(\"((?:\\\\.|[^\"\\\\])*)\"|-?[0-9.]+|true|false|null)");
            Matcher m = p.matcher(json);
            if (!m.find()) {
                return null;
            }
            if (m.group(2) != null) {
                return m.group(2).replace("\\\"", "\"").replace("\\\\", "\\").replace("\\n", "\n");
            }
            String v = m.group(1);
            return "null".equals(v) ? null : v;
        }
    }
}
