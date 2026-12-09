package com.pht.col.dao;

import com.pht.col.InterfaceConfig;
import com.pht.common.config.ConfigLoader;
import com.pht.common.db.DaoSupport;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;

/**
 * 인터페이스 정의 조회 (TB_INTERFACE).
 * <p>
 * DB 에 값이 없는 항목만 application-col.properties 기본값으로 채운다.
 */
public class InterfaceConfigDao extends DaoSupport {

    private static final String SELECT_BY_EQP_TYPE =
            "SELECT I.IF_ID, I.EQP_ID, I.DATA_KIND, I.COLLECT_METHOD, I.ENDPOINT, I.FILE_PATTERN, I.FILE_FORMAT, "
                    + "       I.FIELD_COUNT, I.SRC_PATH, I.TIMEOUT_SEC, I.RETRY_CNT, I.STABLE_WAIT_SEC, I.SPEC_VERSION "
                    + "  FROM TB_INTERFACE I "
                    + "  JOIN TB_EQUIPMENT E ON E.EQP_ID = I.EQP_ID "
                    + " WHERE E.EQP_TYPE = ? AND E.USE_YN = 'Y' "
                    + " ORDER BY I.IF_ID";

    /** 설비 유형(TRACK / SCANNER) 기준 수집 대상 인터페이스 */
    public List<InterfaceConfig> findByEqpType(String eqpType) throws SQLException {
        return queryList(SELECT_BY_EQP_TYPE, this::map, eqpType);
    }

    private InterfaceConfig map(ResultSet rs) throws SQLException {
        InterfaceConfig c = new InterfaceConfig();
        c.setIfId(rs.getString("IF_ID"));
        c.setEqpId(rs.getString("EQP_ID"));
        c.setDataKind(rs.getString("DATA_KIND"));
        c.setCollectMethod(rs.getString("COLLECT_METHOD"));
        c.setEndpoint(rs.getString("ENDPOINT"));
        c.setFilePattern(rs.getString("FILE_PATTERN"));
        c.setFileFormat(rs.getString("FILE_FORMAT"));
        c.setFieldCount(rs.getInt("FIELD_COUNT"));
        c.setSrcPath(rs.getString("SRC_PATH"));
        c.setSpecVersion(rs.getString("SPEC_VERSION"));

        int timeout = rs.getInt("TIMEOUT_SEC");
        c.setTimeoutSec(rs.wasNull() ? defaultTimeout(c.getCollectMethod()) : timeout);

        int retry = rs.getInt("RETRY_CNT");
        c.setRetryCnt(rs.wasNull() ? ConfigLoader.getInt("collect.retry.count", 2) : retry);

        // STABLE_WAIT_SEC 는 0 도 유효한 값 (0 이하이면 안정화 확인 생략)
        int stable = rs.getInt("STABLE_WAIT_SEC");
        c.setStableWaitSec(rs.wasNull() ? ConfigLoader.getInt("file.stable.wait.sec", 30) : stable);
        return c;
    }

    private static int defaultTimeout(String method) {
        return switch (method == null ? "" : method) {
            case "HTTP" -> ConfigLoader.getInt("edi.timeout.sec", 10);
            case "SSH" -> ConfigLoader.getInt("ssh.timeout.sec", 300);
            default -> ConfigLoader.getInt("ftp.timeout.sec", 120);
        };
    }
}
