package com.pht.prc.store;

/**
 * 처리 결과 저장 실패. Lock 대기 초과(ORA-30006 / ORA-00054)는 lockTimeout=true.
 */
public class StoreException extends RuntimeException {

    private static final long serialVersionUID = 1L;

    private final boolean lockTimeout;

    public StoreException(String message, Throwable cause, boolean lockTimeout) {
        super(message, cause);
        this.lockTimeout = lockTimeout;
    }

    public boolean isLockTimeout() {
        return lockTimeout;
    }
}
