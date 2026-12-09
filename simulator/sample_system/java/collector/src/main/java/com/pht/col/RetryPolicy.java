package com.pht.col;

import com.pht.common.config.ConfigLoader;

/**
 * 수집 재시도 정책.
 * <p>
 * 최초 1회 + 재시도 RETRY_CNT 회 (기본 2회, 총 3회).
 * 재시도 간격은 collect.retry.backoff.ms × 시도 번호 (선형 증가).
 */
public final class RetryPolicy {

    private final int retryCnt;
    private final long backoffMs;

    public RetryPolicy(int retryCnt) {
        this(retryCnt, ConfigLoader.getLong("collect.retry.backoff.ms", 3_000L));
    }

    public RetryPolicy(int retryCnt, long backoffMs) {
        this.retryCnt = Math.max(0, retryCnt);
        this.backoffMs = backoffMs;
    }

    /** 인터페이스 설정 기준 정책 (RETRY_CNT 가 없으면 collect.retry.count) */
    public static RetryPolicy of(InterfaceConfig cfg) {
        return new RetryPolicy(cfg.getRetryCnt());
    }

    /** 최대 시도 횟수 (최초 1회 포함) */
    public int maxAttempts() {
        return 1 + retryCnt;
    }

    public int retryCount() {
        return retryCnt;
    }

    /** attempt 번째 시도가 실패했을 때 재시도할 수 있는지 */
    public boolean canRetry(int attempt) {
        return attempt <= retryCnt;
    }

    public long backoffMs(int attempt) {
        return backoffMs * attempt;
    }

    /** 재시도 전 대기 */
    public void sleepBeforeRetry(int attempt) throws InterruptedException {
        Thread.sleep(backoffMs(attempt));
    }
}
