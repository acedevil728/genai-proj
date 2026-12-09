package com.pht.col.ftp;

import com.pht.col.InterfaceConfig;
import com.pht.col.RetryPolicy;
import com.pht.col.dao.CollectHistory;
import com.pht.col.dao.CollectHistoryDao;
import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.common.util.TxContext;
import org.apache.commons.net.ftp.FTP;
import org.apache.commons.net.ftp.FTPClient;
import org.apache.commons.net.ftp.FTPFile;
import org.apache.commons.net.ftp.FTPReply;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;

/**
 * FTP 파일 수집 (Track Summary CSV, Scanner Result/Event XML).
 * <p>
 * 흐름: 원격 목록 조회 → 미수집 파일 선별 → 안정화 확인 → 다운로드(최초 1회 + RETRY_CNT 회 재시도) → 크기 검증 → 이력 기록.
 * 데이터 전송 타임아웃은 인터페이스별 TB_INTERFACE.TIMEOUT_SEC 를 쓴다.
 * 수집 파일은 {local.store.path}/{IF_ID}/ 에 저장되며 PRS 가 가져간다.
 */
public class FtpCollector {

    private static final Logger log = LoggerFactory.getLogger(FtpCollector.class);
    private static final int CONNECT_TIMEOUT_MS = 10_000;
    private static final int BUFFER_SIZE = 64 * 1024;

    private final CollectHistoryDao historyDao;
    private final FileStabilityChecker stabilityChecker = new FileStabilityChecker();
    private final Path storeRoot = Paths.get(ConfigLoader.get("local.store.path", "/data/pht/collect"));
    private final boolean passive = ConfigLoader.getBool("ftp.passive", true);

    public FtpCollector(CollectHistoryDao historyDao) {
        this.historyDao = historyDao;
    }

    /** 인터페이스 1개 수집 주기 실행 */
    public void collect(InterfaceConfig cfg) throws InterruptedException {
        FTPClient ftp = new FTPClient();
        try {
            connect(ftp, cfg);
            for (FTPFile remote : listRemote(cfg, ftp)) {
                String fileName = remote.getName();
                if (historyDao.isCollected(cfg.getIfId(), fileName)) {
                    continue;
                }
                String txId = TxContext.newTxId();
                if (!stabilityChecker.waitStable(ftp, cfg, fileName, txId)) {
                    continue; // 쓰기 중인 파일은 다음 주기에 다시 확인
                }
                download(cfg, fileName, remote.getSize(), txId);
            }
        } catch (IOException e) {
            log.warn("FTP listing failed: if={}, endpoint={}, reply={}, cause={}",
                    cfg.getIfId(), cfg.getEndpoint(), reply(ftp), e.getMessage());
        } finally {
            disconnect(ftp);
        }
    }

    /** 원격 디렉터리에서 FILE_PATTERN 과 일치하는 파일 목록 */
    List<FTPFile> listRemote(InterfaceConfig cfg, FTPClient ftp) throws IOException {
        FTPFile[] files = ftp.listFiles(cfg.getSrcPath());
        List<FTPFile> matched = new ArrayList<>();
        for (FTPFile f : files) {
            if (f != null && f.isFile() && cfg.matches(f.getName())) {
                matched.add(f);
            }
        }
        if (matched.isEmpty()) {
            AlarmManager.raise(AlarmCode.COL_REMOTE_NOT_FOUND, AlarmContext.none().eqp(cfg.getEqpId()),
                    "Remote file not found: pattern={}, path={}", cfg.getFilePattern(), cfg.getSrcPath());
        }
        return matched;
    }

    /**
     * 파일 1건 다운로드. 최초 1회 + RETRY_CNT 회 재시도.
     * 재시도마다 COL-W-1002, 모두 실패하면 COL-E-1003. 로컬 저장 실패는 재시도하지 않는다.
     */
    public boolean download(InterfaceConfig cfg, String fileName, long remoteSize, String txId) throws InterruptedException {
        RetryPolicy policy = RetryPolicy.of(cfg);
        String lotId = cfg.lotIdFromFileName(fileName);
        AlarmContext ctx = AlarmContext.of(txId).eqp(cfg.getEqpId()).lot(lotId).file(fileName, remoteSize);
        Path target = storeRoot.resolve(cfg.getIfId()).resolve(fileName);
        long start = System.currentTimeMillis();
        String lastCause = null;

        log.info("FTP download start: if={}, file={}, remoteSize={}", cfg.getIfId(), fileName, remoteSize);
        for (int attempt = 1; attempt <= policy.maxAttempts(); attempt++) {
            FTPClient ftp = new FTPClient();
            boolean retry = false;
            try {
                connect(ftp, cfg);
                long localSize = retrieve(ftp, cfg, fileName, target, ctx);
                verifySize(ctx, fileName, remoteSize, localSize);
                long elapsed = System.currentTimeMillis() - start;
                log.info("FTP download done: file={}, size={}, elapsed={}ms, attempt={}", fileName, localSize, elapsed, attempt);
                historyDao.insert(CollectHistory.success(cfg.getIfId(), lotId, txId, "FTP", fileName, localSize, attempt, elapsed));
                return true;
            } catch (LocalSaveException e) {
                // saveLocal 에서 알람 처리됨. 디스크 문제는 재시도해도 같으므로 바로 실패
                historyDao.insert(CollectHistory.fail(cfg.getIfId(), lotId, txId, "FTP", fileName, remoteSize, attempt,
                        System.currentTimeMillis() - start, e.getMessage()));
                return false;
            } catch (IOException e) {
                lastCause = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                log.warn("FTP error: file={}, attempt={}, reply={}", fileName, attempt, reply(ftp));
                if (policy.canRetry(attempt)) {
                    AlarmManager.raise(AlarmCode.COL_FTP_RETRY, ctx,
                            "FTP download retry: file={}, attempt={}, cause={}", fileName, attempt, lastCause);
                    retry = true;
                } else {
                    AlarmManager.raise(AlarmCode.COL_FTP_FAILED, ctx,
                            "FTP download failed after {} attempts: file={}, cause={}", attempt, fileName, lastCause);
                }
            } finally {
                disconnect(ftp);
            }
            if (retry) {
                policy.sleepBeforeRetry(attempt);
            }
        }
        historyDao.insert(CollectHistory.fail(cfg.getIfId(), lotId, txId, "FTP", fileName, remoteSize,
                policy.maxAttempts(), System.currentTimeMillis() - start, lastCause));
        return false;
    }

    /** 접속·로그인. 실패 시 FTP 응답 문자열(예: "530 Login incorrect.")을 예외 메시지로 그대로 올린다 */
    private void connect(FTPClient ftp, InterfaceConfig cfg) throws IOException {
        URI uri = URI.create(cfg.getEndpoint());
        String user = uri.getUserInfo();
        String password = System.getenv("PHT_FTP_PASSWORD");
        int timeoutMs = cfg.getTimeoutSec() * 1000;

        ftp.setConnectTimeout(CONNECT_TIMEOUT_MS);
        ftp.setDataTimeout(Duration.ofSeconds(cfg.getTimeoutSec()));
        ftp.connect(uri.getHost(), uri.getPort() > 0 ? uri.getPort() : 21);
        if (!FTPReply.isPositiveCompletion(ftp.getReplyCode())) {
            throw new IOException(ftp.getReplyString().trim());
        }
        ftp.setSoTimeout(timeoutMs);
        if (!ftp.login(user, password)) {
            throw new IOException(ftp.getReplyString().trim());
        }
        ftp.setFileType(FTP.BINARY_FILE_TYPE);
        if (passive) {
            ftp.enterLocalPassiveMode();
        }
    }

    private long retrieve(FTPClient ftp, InterfaceConfig cfg, String fileName, Path target, AlarmContext ctx) throws IOException {
        String remotePath = cfg.getSrcPath() + "/" + fileName;
        try (InputStream in = ftp.retrieveFileStream(remotePath)) {
            if (in == null) {
                throw new IOException(ftp.getReplyString().trim());
            }
            saveLocal(in, target, ctx);
        }
        if (!ftp.completePendingCommand()) {
            throw new IOException(ftp.getReplyString().trim());
        }
        return Files.size(target);
    }

    /** 원격 스트림을 임시 파일(.part)로 받은 뒤 원래 이름으로 이동 */
    void saveLocal(InputStream in, Path target, AlarmContext ctx) throws IOException {
        Path tmp = target.resolveSibling(target.getFileName() + ".part");
        byte[] buf = new byte[BUFFER_SIZE];
        try {
            Files.createDirectories(target.getParent());
            try (OutputStream out = Files.newOutputStream(tmp)) {
                int n;
                while ((n = readRemote(in, buf)) != -1) {
                    out.write(buf, 0, n);
                }
            }
            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (RemoteReadException e) {
            Files.deleteIfExists(tmp);
            throw e; // 원격 전송 오류 → download() 에서 재시도
        } catch (IOException e) {
            AlarmManager.raise(AlarmCode.COL_LOCAL_SAVE_FAILED, ctx,
                    "Local file save failed: path={}, cause={}", target, e.getMessage());
            deleteQuietly(tmp);
            throw new LocalSaveException(target, e);
        }
    }

    /** 다운로드 후 크기 비교. 다르면 부분 전송으로 보고 재시도 */
    void verifySize(AlarmContext ctx, String fileName, long remoteSize, long localSize) throws IOException {
        if (remoteSize >= 0 && remoteSize != localSize) {
            AlarmManager.raise(AlarmCode.COL_PARTIAL_DOWNLOAD, ctx,
                    "Downloaded size mismatch: file={}, remote={}, local={}", fileName, remoteSize, localSize);
            throw new IOException("size mismatch: remote=" + remoteSize + ", local=" + localSize);
        }
    }

    private static int readRemote(InputStream in, byte[] buf) throws RemoteReadException {
        try {
            return in.read(buf);
        } catch (IOException e) {
            throw new RemoteReadException(e);
        }
    }

    private static String reply(FTPClient ftp) {
        String r = ftp.getReplyString();
        return r == null ? "" : r.trim();
    }

    private static void disconnect(FTPClient ftp) {
        if (ftp != null && ftp.isConnected()) {
            try {
                ftp.logout();
            } catch (IOException ignore) {
                // ignore
            }
            try {
                ftp.disconnect();
            } catch (IOException ignore) {
                // ignore
            }
        }
    }

    private static void deleteQuietly(Path p) {
        try {
            Files.deleteIfExists(p);
        } catch (IOException ignore) {
            // 디스크 full 상태에서도 삭제는 대부분 성공한다
        }
    }

    /** 원격 수신 중 오류 (로컬 저장 오류와 구분) */
    private static final class RemoteReadException extends IOException {
        RemoteReadException(IOException cause) {
            super(cause.getMessage(), cause);
        }
    }
}
