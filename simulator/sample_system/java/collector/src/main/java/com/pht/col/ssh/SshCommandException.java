package com.pht.col.ssh;

/**
 * SSH 원격 명령 실패 (인증 실패, 호스트 키 검증 실패, exit code != 0, 타임아웃, 결과 회수 실패).
 */
public class SshCommandException extends Exception {

    private final String host;
    private final int exitCode;

    public SshCommandException(String host, String message, int exitCode) {
        super(message);
        this.host = host;
        this.exitCode = exitCode;
    }

    public SshCommandException(String host, String message, int exitCode, Throwable cause) {
        super(message, cause);
        this.host = host;
        this.exitCode = exitCode;
    }

    public String getHost() {
        return host;
    }

    /** 원격 명령 exit code (명령 실행 전 실패면 -1) */
    public int getExitCode() {
        return exitCode;
    }
}
