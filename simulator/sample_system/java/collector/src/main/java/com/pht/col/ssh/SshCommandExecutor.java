package com.pht.col.ssh;

import com.jcraft.jsch.ChannelExec;
import com.jcraft.jsch.ChannelSftp;
import com.jcraft.jsch.JSch;
import com.jcraft.jsch.JSchException;
import com.jcraft.jsch.Session;
import com.jcraft.jsch.SftpException;
import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Properties;

/**
 * SSH 원격 명령 실행 (JSch).
 * <p>
 * - 키 인증, known_hosts 기반 호스트 키 검증(StrictHostKeyChecking=yes).
 *   원격 서버 재설치·교체로 호스트 키가 바뀌면 "HostKey has been changed" 로 접속이 거부된다.
 *   이 경우 known_hosts 갱신 전까지 해당 호스트 명령은 계속 실패한다.
 * - 명령이 ssh.timeout.sec(또는 인터페이스 TIMEOUT_SEC) 안에 끝나지 않으면 채널을 끊고 COL-W-1202.
 */
public class SshCommandExecutor {

    private static final Logger log = LoggerFactory.getLogger(SshCommandExecutor.class);
    private static final int CONNECT_TIMEOUT_MS = 15_000;
    private static final String SSH_DIR = System.getProperty("user.home") + "/.ssh";

    private final String user = ConfigLoader.get("ssh.user", "phtcol");
    private final String knownHosts = System.getProperty("pht.ssh.known_hosts", SSH_DIR + "/known_hosts");
    private final String identity = System.getProperty("pht.ssh.identity", SSH_DIR + "/id_rsa");

    /** 세션 연결. 인증 실패는 여기서 알람, 그 외(호스트 키, 네트워크)는 호출자에게 넘긴다 */
    Session connect(String host, AlarmContext ctx) throws JSchException {
        JSch jsch = new JSch();
        jsch.setKnownHosts(knownHosts);
        jsch.addIdentity(identity);
        Session session = jsch.getSession(user, host, 22);
        Properties config = new Properties();
        config.put("StrictHostKeyChecking", "yes");
        config.put("PreferredAuthentications", "publickey");
        session.setConfig(config);
        session.setTimeout(CONNECT_TIMEOUT_MS);
        try {
            session.connect(CONNECT_TIMEOUT_MS);
        } catch (JSchException e) {
            String msg = e.getMessage() == null ? "" : e.getMessage();
            if (msg.startsWith("Auth fail") || msg.startsWith("Auth cancel")) {
                AlarmManager.raise(AlarmCode.COL_SSH_AUTH_FAILED, ctx,
                        "SSH authentication failed: host={}, user={}", host, user);
                throw new SshAuthException(host, e);
            }
            throw e;
        }
        return session;
    }

    /**
     * 원격 명령 실행 후 표준 출력 반환.
     * 호스트 키 검증 실패·접속 실패·exit code != 0 은 COL-E-1201.
     */
    public String execute(String host, String cmd, int timeoutSec, AlarmContext ctx)
            throws SshCommandException, InterruptedException {
        log.info("SSH exec: host={}, cmd={}", host, cmd);
        long t0 = System.currentTimeMillis();
        long deadline = t0 + timeoutSec * 1000L;
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ByteArrayOutputStream errOut = new ByteArrayOutputStream();
        Session session = null;
        ChannelExec channel = null;
        int exit = -1;
        String err = null;
        try {
            session = connect(host, ctx);
            channel = (ChannelExec) session.openChannel("exec");
            channel.setCommand(cmd);
            channel.setErrStream(errOut);
            InputStream in = channel.getInputStream();
            channel.connect(CONNECT_TIMEOUT_MS);

            byte[] buf = new byte[8192];
            while (true) {
                while (in.available() > 0) {
                    int n = in.read(buf);
                    if (n < 0) {
                        break;
                    }
                    out.write(buf, 0, n);
                }
                if (channel.isClosed() && in.available() == 0) {
                    break;
                }
                if (System.currentTimeMillis() > deadline) {
                    AlarmManager.raise(AlarmCode.COL_SSH_TIMEOUT, ctx,
                            "SSH command timeout: host={}, cmd={}, timeoutSec={}", host, cmd, timeoutSec);
                    throw new SshCommandException(host, "timeout after " + timeoutSec + "s", -1);
                }
                Thread.sleep(200L);
            }
            exit = channel.getExitStatus();
            log.info("SSH exec done: host={}, exit={}, elapsed={}ms", host, exit, System.currentTimeMillis() - t0);
            if (exit != 0) {
                err = errOut.toString(StandardCharsets.UTF_8).trim();
            }
        } catch (SshAuthException e) {
            throw new SshCommandException(host, e.getMessage(), -1, e);
        } catch (JSchException | IOException e) {
            // 예: "HostKey has been changed: [host]:22", "reject HostKey", "timeout: socket is not established"
            err = e.getMessage();
        } finally {
            if (channel != null) {
                channel.disconnect();
            }
            if (session != null) {
                session.disconnect();
            }
        }

        if (err != null) {
            AlarmManager.raise(AlarmCode.COL_SSH_FAILED, ctx,
                    "SSH command failed: host={}, cmd={}, exit={}, err={}", host, cmd, exit, err);
            throw new SshCommandException(host, err, exit);
        }
        return out.toString(StandardCharsets.UTF_8);
    }

    /**
     * 원격 명령이 만든 결과 파일(압축)을 SFTP 로 가져온 뒤 원격 임시 파일 삭제.
     *
     * @return 로컬 파일 크기
     */
    public long fetchOutput(String host, String remotePath, Path localPath, AlarmContext ctx) throws SshCommandException {
        Session session = null;
        ChannelSftp sftp = null;
        try {
            session = connect(host, ctx);
            sftp = (ChannelSftp) session.openChannel("sftp");
            sftp.connect(CONNECT_TIMEOUT_MS);
            Files.createDirectories(localPath.getParent());
            sftp.get(remotePath, localPath.toString());
            sftp.rm(remotePath);
            return Files.size(localPath);
        } catch (SshAuthException e) {
            throw new SshCommandException(host, e.getMessage(), -1, e);
        } catch (JSchException | SftpException | IOException e) {
            // TODO 전용 코드 분리 필요 (원격 결과 회수 실패를 로컬 저장 실패 코드로 보고하고 있음)
            AlarmManager.raise(AlarmCode.COL_LOCAL_SAVE_FAILED, ctx,
                    "Remote output fetch failed: host={}, path={}, cause={}", host, remotePath, e.getMessage());
            throw new SshCommandException(host, "fetch failed: " + e.getMessage(), -1, e);
        } finally {
            if (sftp != null) {
                sftp.disconnect();
            }
            if (session != null) {
                session.disconnect();
            }
        }
    }

    /** 인증 실패 구분용 (connect 에서 이미 알람 처리됨) */
    static final class SshAuthException extends JSchException {
        SshAuthException(String host, JSchException cause) {
            super("Auth fail: " + host, cause);
        }
    }
}
