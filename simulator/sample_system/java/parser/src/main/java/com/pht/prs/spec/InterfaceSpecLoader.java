package com.pht.prs.spec;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 인터페이스 스펙 로더.
 * <p>
 * TB_INTERFACE 에서 포맷·필드 수·스펙 버전을, TB_INTERFACE_FIELD 에서 필드 목록을 읽는다.
 * 파일마다 DB 를 조회하지 않도록 10분 캐시를 둔다 (스펙 변경 시 최대 10분 지연 반영).
 */
public class InterfaceSpecLoader {

    private static final Logger log = LoggerFactory.getLogger(InterfaceSpecLoader.class);

    private static final long CACHE_TTL_MS = 10 * 60 * 1000L;

    private static final String SQL_INTERFACE =
            "SELECT IF_ID, EQP_ID, DATA_KIND, COLLECT_METHOD, FILE_FORMAT, FIELD_COUNT, TIMEOUT_SEC, SPEC_VERSION "
                    + "  FROM TB_INTERFACE WHERE IF_ID = ?";

    private static final String SQL_FIELDS =
            "SELECT SEQ, FIELD_NAME, DATA_TYPE, LENGTH, NULLABLE_YN "
                    + "  FROM TB_INTERFACE_FIELD WHERE IF_ID = ? ORDER BY SEQ";

    private record CacheEntry(InterfaceSpec spec, long loadedAt) {
    }

    private final Map<String, CacheEntry> cache = new ConcurrentHashMap<>();

    /**
     * 인터페이스 스펙 조회.
     *
     * @param ifId    인터페이스 ID
     * @param txId    알람 상관 키
     * @return 스펙. 미등록이면 null
     */
    public InterfaceSpec load(String ifId, String txId) {
        CacheEntry cached = cache.get(ifId);
        if (cached != null && System.currentTimeMillis() - cached.loadedAt() < CACHE_TTL_MS) {
            return cached.spec();
        }

        InterfaceSpec spec = null;
        String version = null;
        try (Connection conn = DbConnectionPool.getInstance().getConnection()) {
            spec = select(conn, ifId);
            version = spec == null ? null : spec.getSpecVersion();
        } catch (SQLException e) {
            log.error("Interface spec query error: if={}, cause={}", ifId, e.getMessage(), e);
            // DB 오류 시에는 이전 캐시라도 사용
            return cached == null ? null : cached.spec();
        }

        // CSV / FIXED 는 필드 정의가 반드시 있어야 파싱 가능
        boolean needFields = spec != null
                && ("CSV".equals(spec.getFileFormat()) || "FIXED".equals(spec.getFileFormat()));
        if (spec == null || (needFields && spec.getFields().isEmpty())) {
            AlarmContext ctx = AlarmContext.of(txId);
            AlarmManager.raise(AlarmCode.PRS_SPEC_NOT_FOUND, ctx,
                    "Interface spec not found: if={}, version={}", ifId, version == null ? "-" : version);
            return null;
        }

        cache.put(ifId, new CacheEntry(spec, System.currentTimeMillis()));
        log.debug("Interface spec loaded: {}", spec);
        return spec;
    }

    private InterfaceSpec select(Connection conn, String ifId) throws SQLException {
        String eqpId;
        String dataKind;
        String method;
        String format;
        int fieldCount;
        int timeoutSec;
        String specVersion;
        try (PreparedStatement ps = conn.prepareStatement(SQL_INTERFACE)) {
            ps.setString(1, ifId);
            try (ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) {
                    return null;
                }
                eqpId = rs.getString("EQP_ID");
                dataKind = rs.getString("DATA_KIND");
                method = rs.getString("COLLECT_METHOD");
                format = rs.getString("FILE_FORMAT");
                fieldCount = rs.getInt("FIELD_COUNT");
                timeoutSec = rs.getInt("TIMEOUT_SEC");
                specVersion = rs.getString("SPEC_VERSION");
            }
        }

        List<InterfaceSpec.Field> fields = new ArrayList<>();
        try (PreparedStatement ps = conn.prepareStatement(SQL_FIELDS)) {
            ps.setString(1, ifId);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    fields.add(new InterfaceSpec.Field(rs.getInt("SEQ"), rs.getString("FIELD_NAME"),
                            rs.getString("DATA_TYPE"), rs.getInt("LENGTH"), "Y".equals(rs.getString("NULLABLE_YN"))));
                }
            }
        }
        return new InterfaceSpec(ifId, eqpId, dataKind, method, format, fieldCount, timeoutSec, specVersion, fields);
    }

    /** 운영자가 기준정보를 바꾼 뒤 즉시 반영할 때 사용 */
    public void evict(String ifId) {
        cache.remove(ifId);
    }
}
