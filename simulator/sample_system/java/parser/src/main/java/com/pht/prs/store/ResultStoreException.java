package com.pht.prs.store;

/**
 * 파싱 결과 DB 저장 실패.
 */
public class ResultStoreException extends RuntimeException {

    private static final long serialVersionUID = 1L;

    public ResultStoreException(String message, Throwable cause) {
        super(message, cause);
    }
}
