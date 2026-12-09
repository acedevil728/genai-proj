package com.pht.prc.master;

import com.pht.common.db.DbConnectionPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;

/**
 * 기준정보 캐시 (5분 갱신).
 * <p>
 * 메시지마다 기준정보 테이블을 조회하지 않도록 테이블 전체를 메모리에 올려 두고 5분마다 다시 읽는다.
 * 따라서 기준정보를 등록·수정해도 최대 5분 동안은 이전 값으로 판정된다.
 * 갱신 중 DB 오류가 나면 이전 캐시를 그대로 사용한다.
 */
public class MasterCache<V> {

    private static final Logger log = LoggerFactory.getLogger(MasterCache.class);

    public static final long REFRESH_INTERVAL_MS = 5 * 60 * 1000L;

    /** ResultSet 1행 → (키, 값) */
    @FunctionalInterface
    public interface RowMapper<V> {
        Map.Entry<String, V> map(ResultSet rs) throws SQLException;
    }

    private final String name;
    private final String sql;
    private final RowMapper<V> mapper;
    private volatile Map<String, V> data = Collections.emptyMap();
    private volatile long loadedAt;

    public MasterCache(String name, String sql, RowMapper<V> mapper) {
        this.name = name;
        this.sql = sql;
        this.mapper = mapper;
    }

    public V get(String key) {
        if (System.currentTimeMillis() - loadedAt >= REFRESH_INTERVAL_MS) {
            refresh();
        }
        return key == null ? null : data.get(key);
    }

    public Map<String, V> all() {
        if (System.currentTimeMillis() - loadedAt >= REFRESH_INTERVAL_MS) {
            refresh();
        }
        return data;
    }

    public synchronized void refresh() {
        if (System.currentTimeMillis() - loadedAt < REFRESH_INTERVAL_MS && !data.isEmpty()) {
            return; // 다른 스레드가 방금 갱신함
        }
        long t0 = System.currentTimeMillis();
        Map<String, V> fresh = new HashMap<>();
        try (Connection conn = DbConnectionPool.getInstance().getConnection();
             PreparedStatement ps = conn.prepareStatement(sql);
             ResultSet rs = ps.executeQuery()) {
            while (rs.next()) {
                Map.Entry<String, V> e = mapper.map(rs);
                fresh.put(e.getKey(), e.getValue());
            }
            data = fresh;
            log.debug("Master cache refreshed: {} rows={}, elapsed={}ms", name, fresh.size(), System.currentTimeMillis() - t0);
        } catch (SQLException e) {
            log.warn("Master cache refresh failed, keep previous: {} rows={}, cause={}", name, data.size(), e.getMessage());
        } finally {
            loadedAt = System.currentTimeMillis();
        }
    }
}
