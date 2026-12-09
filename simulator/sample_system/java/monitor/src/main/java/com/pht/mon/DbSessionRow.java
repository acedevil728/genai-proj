package com.pht.mon;

import java.sql.Timestamp;

/**
 * DB 세션 1건 (V$SESSION 조회 결과 → TB_DB_SESSION_HIST).
 * <p>
 * 주목 대상 세션만 저장한다: ACTIVE, 열린 트랜잭션 보유, blocking/blocked 세션. (트랜잭션 없는 유휴 풀 커넥션은 제외)
 * txStart 는 V$TRANSACTION.START_TIME (MM/DD/YY HH24:MI:SS 문자열).
 * <p>
 * clientServer / clientProcId 는 커넥션 풀이 설정한 CLIENT_IDENTIFIER("서버/프로세스")에서 나눈 값이다.
 */
public record DbSessionRow(
        int sid,
        int serialNo,
        String dbUser,
        String clientServer,
        String clientProcId,
        String machine,
        String program,
        String module,
        String status,
        Timestamp logonTime,
        long lastCallSec,
        String sqlId,
        String sqlSummary,
        String waitEvent,
        Integer blockingSid,
        String txStart) {

    public boolean isActive() {
        return "ACTIVE".equals(status);
    }

    public boolean isBlocked() {
        return blockingSid != null;
    }

    /** 열린 트랜잭션이 있는지 (V$TRANSACTION 조인 결과) */
    public boolean hasOpenTx() {
        return txStart != null;
    }
}
