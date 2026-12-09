package com.pht.prs.parser;

/**
 * 파일 단위로 파싱을 중단해야 하는 오류 (XML 파싱 불가, 미지원 스키마 등).
 * 레코드 단위 오류는 예외 대신 실패 건수로 집계한다.
 */
public class ParseException extends Exception {

    private static final long serialVersionUID = 1L;

    public ParseException(String message) {
        super(message);
    }

    public ParseException(String message, Throwable cause) {
        super(message, cause);
    }
}
