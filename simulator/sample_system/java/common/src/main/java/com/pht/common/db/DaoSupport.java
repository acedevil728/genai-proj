package com.pht.common.db;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.sql.Types;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

/**
 * DAO 공통 기반 클래스.
 * <p>
 * 모든 메서드는 try-with-resources 로 커넥션·Statement 를 반환한다. 신규 DAO 는 이 클래스를 상속해
 * {@link #update}, {@link #queryList}, {@link #inTransaction} 을 쓰는 것을 원칙으로 한다.
 * 커넥션은 autoCommit=false 이므로 update()/batch() 는 내부에서 commit 한다.
 */
public abstract class DaoSupport {

    protected final DbConnectionPool pool = DbConnectionPool.getInstance();

    @FunctionalInterface
    public interface RowMapper<T> {
        T map(ResultSet rs) throws SQLException;
    }

    @FunctionalInterface
    public interface ConnectionCallback<T> {
        T doInConnection(Connection conn) throws SQLException;
    }

    @FunctionalInterface
    public interface BatchBinder<T> {
        void bind(PreparedStatement ps, T item) throws SQLException;
    }

    /** INSERT/UPDATE/DELETE 1건 실행 후 commit */
    protected int update(String sql, Object... params) throws SQLException {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {
            bind(ps, params);
            int n = ps.executeUpdate();
            conn.commit();
            return n;
        }
    }

    /** 배치 실행 후 commit */
    protected <T> int batch(String sql, List<T> items, BatchBinder<T> binder) throws SQLException {
        if (items == null || items.isEmpty()) {
            return 0;
        }
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {
            for (T item : items) {
                binder.bind(ps, item);
                ps.addBatch();
            }
            int[] results = ps.executeBatch();
            conn.commit();
            return results.length;
        }
    }

    protected <T> List<T> queryList(String sql, RowMapper<T> mapper, Object... params) throws SQLException {
        try (Connection conn = pool.getConnection();
             PreparedStatement ps = conn.prepareStatement(sql)) {
            bind(ps, params);
            try (ResultSet rs = ps.executeQuery()) {
                List<T> list = new ArrayList<>();
                while (rs.next()) {
                    list.add(mapper.map(rs));
                }
                return list;
            }
        }
    }

    /** 단건 조회. 없으면 null */
    protected <T> T queryOne(String sql, RowMapper<T> mapper, Object... params) throws SQLException {
        List<T> list = queryList(sql, mapper, params);
        return list.isEmpty() ? null : list.get(0);
    }

    /** 커넥션 하나로 여러 SQL 을 실행. commit 은 호출자가 결정 */
    protected <T> T withConnection(ConnectionCallback<T> callback) throws SQLException {
        try (Connection conn = pool.getConnection()) {
            return callback.doInConnection(conn);
        }
    }

    /** 트랜잭션 단위 실행. 예외 시 rollback, 정상 종료 시 commit */
    protected <T> T inTransaction(ConnectionCallback<T> callback) throws SQLException {
        try (Connection conn = pool.getConnection()) {
            try {
                T result = callback.doInConnection(conn);
                conn.commit();
                return result;
            } catch (SQLException | RuntimeException e) {
                conn.rollback();
                throw e;
            }
        }
    }

    /** 파라미터 바인딩 (null, 시간 타입 처리 포함) */
    protected static void bind(PreparedStatement ps, Object... params) throws SQLException {
        if (params == null) {
            return;
        }
        for (int i = 0; i < params.length; i++) {
            Object p = params[i];
            int idx = i + 1;
            if (p == null) {
                ps.setNull(idx, Types.VARCHAR);
            } else if (p instanceof LocalDateTime ldt) {
                ps.setTimestamp(idx, Timestamp.valueOf(ldt));
            } else if (p instanceof Instant inst) {
                ps.setTimestamp(idx, Timestamp.from(inst));
            } else {
                ps.setObject(idx, p);
            }
        }
    }

    protected static String truncate(String s, int max) {
        return s == null || s.length() <= max ? s : s.substring(0, max);
    }
}
