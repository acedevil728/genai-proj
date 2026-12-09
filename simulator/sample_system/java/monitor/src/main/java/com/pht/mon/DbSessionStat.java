package com.pht.mon;

/**
 * 접속 클라이언트(서버)·모듈별 세션 수 (TB_DB_SESSION_STAT).
 *
 * @param clientServer 접속 서버 (V$SESSION.MACHINE, 도메인 제외 대문자)
 * @param module       V$SESSION.MODULE (커넥션 풀이 PHT-{모듈} 로 설정)
 * @param sessionCnt   세션 수
 * @param activeCnt    ACTIVE 세션 수
 * @param inactiveCnt  INACTIVE 세션 수
 */
public record DbSessionStat(String clientServer, String module, int sessionCnt, int activeCnt, int inactiveCnt) {
}
