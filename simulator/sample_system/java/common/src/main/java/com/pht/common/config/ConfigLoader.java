package com.pht.common.config;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.Reader;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Properties;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 설정 로더.
 * <p>
 * {PHT_CONFIG_DIR}/application-common.properties 를 먼저 읽고, 모듈별 application-{module}.properties 로 덮어쓴다.
 * 같은 키가 JVM 시스템 프로퍼티(-Dkey=value)로 주어지면 그 값을 우선한다.
 * 값의 ${ENV_NAME} 은 환경변수로 치환한다 (예: db.password=${PHT_DB_PASSWORD}).
 * <p>
 * 인터페이스별 타임아웃·재시도 횟수 등은 DB(TB_INTERFACE)가 기준이고, 여기 값은 기본값으로만 쓴다.
 */
public final class ConfigLoader {

    private static final Logger log = LoggerFactory.getLogger(ConfigLoader.class);
    private static final Pattern ENV_REF = Pattern.compile("\\$\\{([A-Z0-9_]+)}");
    private static final String DEFAULT_CONFIG_DIR = "/opt/pht/config";

    private static final Properties PROPS = new Properties();
    private static volatile boolean commonLoaded;
    private static volatile String module = "common";

    private static final String SERVER_ID = resolveServerId();
    private static final String PROC_ID = resolveProcId();

    private ConfigLoader() {
    }

    /** 모듈 기동 시 1회 호출. module: col, prs, snd, prc, mon */
    public static synchronized void load(String moduleName) {
        module = moduleName;
        Path[] files = {
                configDir().resolve("application-common.properties"),
                configDir().resolve("application-" + moduleName + ".properties")};
        commonLoaded = true;
        for (Path file : files) {
            try {
                loadFile(file);
            } catch (IOException | IllegalArgumentException e) {
                AlarmManager.raise(AlarmCode.CONFIG_LOAD_FAILED, AlarmContext.none(),
                        "Config load failed: file={}, cause={}", file, e.toString());
                throw new IllegalStateException("config load failed: " + file, e);
            }
        }
        log.info("Config loaded: module={}, dir={}, keys={}, server={}, proc={}",
                moduleName, configDir(), PROPS.size(), SERVER_ID, PROC_ID);
    }

    /** load() 전에 get() 이 불린 경우 (유틸성 실행 등) 공통 설정만 읽는다 */
    private static synchronized void ensureCommon() {
        if (!commonLoaded) {
            commonLoaded = true;
            Path file = configDir().resolve("application-common.properties");
            try {
                loadFile(file);
            } catch (IOException | IllegalArgumentException e) {
                log.error("Common config not loaded: file={}, cause={}", file, e.toString());
            }
        }
    }

    private static void loadFile(Path file) throws IOException {
        try (Reader reader = Files.newBufferedReader(file, StandardCharsets.UTF_8)) {
            Properties p = new Properties();
            p.load(reader);
            for (String key : p.stringPropertyNames()) {
                PROPS.setProperty(key, resolveEnv(p.getProperty(key).trim()));
            }
        }
    }

    private static String resolveEnv(String value) {
        Matcher m = ENV_REF.matcher(value);
        StringBuilder sb = new StringBuilder();
        while (m.find()) {
            String env = System.getenv(m.group(1));
            m.appendReplacement(sb, Matcher.quoteReplacement(env == null ? "" : env));
        }
        m.appendTail(sb);
        return sb.toString();
    }

    private static Path configDir() {
        String dir = System.getenv("PHT_CONFIG_DIR");
        return Paths.get(dir == null || dir.isBlank() ? DEFAULT_CONFIG_DIR : dir);
    }

    // ------------------------------------------------------------------ 조회

    public static String get(String key) {
        String sys = System.getProperty(key);
        if (sys != null) {
            return sys;
        }
        if (!commonLoaded) {
            ensureCommon();
        }
        return PROPS.getProperty(key);
    }

    public static String get(String key, String defaultValue) {
        String v = get(key);
        return v == null || v.isEmpty() ? defaultValue : v;
    }

    public static int getInt(String key) {
        return Integer.parseInt(required(key));
    }

    public static int getInt(String key, int defaultValue) {
        String v = get(key);
        return v == null || v.isEmpty() ? defaultValue : Integer.parseInt(v);
    }

    public static long getLong(String key) {
        return Long.parseLong(required(key));
    }

    public static long getLong(String key, long defaultValue) {
        String v = get(key);
        return v == null || v.isEmpty() ? defaultValue : Long.parseLong(v);
    }

    public static boolean getBool(String key) {
        return Boolean.parseBoolean(required(key));
    }

    public static boolean getBool(String key, boolean defaultValue) {
        String v = get(key);
        return v == null || v.isEmpty() ? defaultValue : Boolean.parseBoolean(v);
    }

    private static String required(String key) {
        String v = get(key);
        if (v == null || v.isEmpty()) {
            throw new IllegalStateException("required config missing: " + key);
        }
        return v;
    }

    // ------------------------------------------------------------------ 서버 / 프로세스 식별

    /** 서버 ID (예: PHT-PRS-02). 환경변수 SERVER_ID 기준 */
    public static String getServerId() {
        return SERVER_ID;
    }

    /** 프로세스 ID (예: prs-p07, mon-agent). 환경변수 PROC_ID 기준 */
    public static String getProcId() {
        return PROC_ID;
    }

    public static String getModule() {
        return module;
    }

    private static String resolveServerId() {
        String v = System.getenv("SERVER_ID");
        if (v == null || v.isBlank()) {
            v = System.getProperty("SERVER_ID");
        }
        if (v == null || v.isBlank()) {
            try {
                v = InetAddress.getLocalHost().getHostName().toUpperCase();
            } catch (IOException e) {
                v = "UNKNOWN";
            }
        }
        return v;
    }

    private static String resolveProcId() {
        String v = System.getenv("PROC_ID");
        if (v == null || v.isBlank()) {
            v = System.getProperty("PROC_ID", "standalone");
        }
        return v;
    }
}
