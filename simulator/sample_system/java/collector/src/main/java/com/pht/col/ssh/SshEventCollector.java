package com.pht.col.ssh;

import com.pht.col.InterfaceConfig;
import com.pht.col.dao.CollectHistory;
import com.pht.col.dao.CollectHistoryDao;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.config.ConfigLoader;
import com.pht.common.util.TxContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;

/**
 * Track 이벤트 로그 수집 (SSH).
 * <p>
 * 설비 서버에서 ssh.cmd.trk.event 로 직전 1시간 이벤트 로그를 압축 추출하고(표준 출력 마지막 줄 = 원격 결과 경로),
 * SFTP 로 가져온다. 시간 단위 파일이므로 이미 수집한 시간대는 건너뛴다.
 */
public class SshEventCollector {

    private static final Logger log = LoggerFactory.getLogger(SshEventCollector.class);
    private static final DateTimeFormatter HOUR_ARG = DateTimeFormatter.ofPattern("yyyyMMddHH");
    private static final DateTimeFormatter YMD = DateTimeFormatter.ofPattern("yyyyMMdd");
    private static final DateTimeFormatter HH = DateTimeFormatter.ofPattern("HH");

    private final CollectHistoryDao historyDao;
    private final SshCommandExecutor executor = new SshCommandExecutor();
    private final String cmdTemplate = ConfigLoader.get("ssh.cmd.trk.event", "/opt/eqp/bin/export_evt.sh --hour {hour}");
    private final Path storeRoot = Paths.get(ConfigLoader.get("local.store.path", "/data/pht/collect"));

    public SshEventCollector(CollectHistoryDao historyDao) {
        this.historyDao = historyDao;
    }

    public void collect(InterfaceConfig cfg) throws InterruptedException {
        LocalDateTime hour = LocalDateTime.now().minusHours(1).withMinute(0).withSecond(0).withNano(0);
        String fileName = cfg.getFilePattern()
                .replace("{yyyymmdd}", hour.format(YMD))
                .replace("{hh}", hour.format(HH));
        if (historyDao.isCollected(cfg.getIfId(), fileName)) {
            return;
        }
        String txId = TxContext.newTxId();
        AlarmContext ctx = AlarmContext.of(txId).eqp(cfg.getEqpId()).file(fileName, -1L);
        String host = cfg.getEndpoint();
        String cmd = cmdTemplate.replace("{hour}", hour.format(HOUR_ARG));
        long start = System.currentTimeMillis();
        try {
            String stdout = executor.execute(host, cmd, cfg.getTimeoutSec(), ctx);
            String remotePath = lastLine(stdout);
            if (remotePath.isEmpty()) {
                log.warn("SSH export produced no output path: host={}, cmd={}", host, cmd);
                return;
            }
            String localName = remotePath.substring(remotePath.lastIndexOf('/') + 1);
            long size = executor.fetchOutput(host, remotePath, storeRoot.resolve(cfg.getIfId()).resolve(localName), ctx);
            historyDao.insert(CollectHistory.success(cfg.getIfId(), null, txId, "SSH", fileName, size, 1,
                    System.currentTimeMillis() - start));
        } catch (SshCommandException e) {
            historyDao.insert(CollectHistory.fail(cfg.getIfId(), null, txId, "SSH", fileName, -1L, 1,
                    System.currentTimeMillis() - start, e.getMessage()));
        }
    }

    private static String lastLine(String text) {
        String[] lines = text.trim().split("\\R");
        return lines.length == 0 ? "" : lines[lines.length - 1].trim();
    }
}
