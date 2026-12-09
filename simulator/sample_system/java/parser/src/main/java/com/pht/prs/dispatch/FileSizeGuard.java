package com.pht.prs.dispatch;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * 대용량 파일 감지.
 * <p>
 * large.file.bytes(기본 1GB)를 넘는 파일은 경고 알람만 남기고 처리는 그대로 진행한다.
 * (Scanner 이벤트 XML 은 시간대에 따라 수 GB 까지 커질 수 있음)
 */
public class FileSizeGuard {

    private static final Logger log = LoggerFactory.getLogger(FileSizeGuard.class);

    private final long threshold;

    public FileSizeGuard() {
        this.threshold = ConfigLoader.getLong("large.file.bytes");
    }

    /**
     * @return 대용량 여부 (처리 중단 용도 아님, 로그·통계용)
     */
    public boolean check(ParseTask task) {
        long size = task.getFileSize();
        if (size > threshold) {
            AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(task.getLotId())
                    .file(task.getFileName(), size);
            AlarmManager.raise(AlarmCode.PRS_LARGE_FILE, ctx,
                    "Large file: file={}, size={}, threshold={}", task.getFileName(), size, threshold);
            return true;
        }
        log.trace("File size ok: file={}, size={}", task.getFileName(), size);
        return false;
    }
}
