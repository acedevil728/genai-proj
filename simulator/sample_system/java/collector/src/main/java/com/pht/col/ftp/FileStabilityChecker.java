package com.pht.col.ftp;

import com.pht.col.InterfaceConfig;
import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import org.apache.commons.net.ftp.FTPClient;
import org.apache.commons.net.ftp.FTPFile;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;

/**
 * 원천 파일 안정화(쓰기 완료) 확인.
 * <p>
 * 원천 서버가 아직 쓰고 있는 파일을 가져가지 않도록, STABLE_WAIT_SEC 간격으로 원격 크기를 두 번 비교한다.
 * 두 값이 같으면 쓰기가 끝난 것으로 본다. TB_INTERFACE.STABLE_WAIT_SEC 가 0 이하이면 확인 없이 통과한다.
 */
public class FileStabilityChecker {

    private static final Logger log = LoggerFactory.getLogger(FileStabilityChecker.class);

    /**
     * @return true: 수집 진행, false: 아직 쓰는 중 (다음 주기에 다시 확인)
     */
    public boolean waitStable(FTPClient ftp, InterfaceConfig cfg, String fileName, String txId)
            throws IOException, InterruptedException {
        int stableWaitSec = cfg.getStableWaitSec();
        AlarmContext ctx = AlarmContext.of(txId).eqp(cfg.getEqpId()).lot(cfg.lotIdFromFileName(fileName));

        if (stableWaitSec <= 0) {
            // 안정화 대기 미설정 인터페이스 → 크기 비교 없이 바로 수집
            AlarmManager.raise("COL-W-1021", ctx,
                    "Stability check skipped: stableWaitSec={}, file={}", stableWaitSec, fileName);
            return true;
        }

        String remotePath = cfg.getSrcPath() + "/" + fileName;
        long size1 = remoteSize(ftp, remotePath);
        Thread.sleep(stableWaitSec * 1000L);
        long size2 = remoteSize(ftp, remotePath);

        if (size1 >= 0 && size1 == size2) {
            log.info("File stable: file={}, size={}, waited={}s", fileName, size2, stableWaitSec);
            return true;
        }
        ctx.file(fileName, size2);
        AlarmManager.raise(AlarmCode.COL_FILE_NOT_STABLE, ctx,
                "File not stable within wait: file={}, size1={}, size2={}, waitSec={}", fileName, size1, size2, stableWaitSec);
        return false;
    }

    private long remoteSize(FTPClient ftp, String remotePath) throws IOException {
        FTPFile[] files = ftp.listFiles(remotePath);
        if (files == null || files.length != 1) {
            log.debug("remote size unknown: path={}, reply={}", remotePath, ftp.getReplyString());
            return -1L;
        }
        return files[0].getSize();
    }
}
