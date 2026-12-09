package com.pht.snd;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.HashMap;
import java.util.Map;

/**
 * subject 별 RV 시퀀스 번호(SEQ_NO) 발급.
 * <p>
 * 현재 값은 seq.store.path/{subject}.seq 파일에 저장해 재기동 후에도 이어서 발급한다.
 * 수신 측(PRC)은 subject 별로 SEQ_NO 연속성을 검사해 유실(gap)·중복을 감지한다.
 */
public class SequenceGenerator {

    private static final Logger log = LoggerFactory.getLogger(SequenceGenerator.class);

    private final Path storeDir;
    private final Map<String, Long> current = new HashMap<>();

    public SequenceGenerator() {
        this.storeDir = Paths.get(ConfigLoader.get("seq.store.path"));
    }

    /**
     * 다음 시퀀스 번호. 저장 실패 시에도 메모리 값으로 계속 발급한다.
     */
    public synchronized long next(String subject) {
        Long last = current.get(subject);
        if (last == null) {
            last = loadStored(subject);
        }
        long seq = last + 1;
        current.put(subject, seq);

        try {
            Files.createDirectories(storeDir);
            Path file = storeDir.resolve(subject + ".seq");
            Path tmp = storeDir.resolve(subject + ".seq.tmp");
            Files.writeString(tmp, Long.toString(seq), StandardCharsets.US_ASCII);
            Files.move(tmp, file, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException e) {
            AlarmContext ctx = AlarmContext.of(null);
            AlarmManager.raise(AlarmCode.SND_SEQ_STORE_FAILED, ctx,
                    "Sequence store update failed: subject={}, cause={}", subject, e.getMessage());
        }
        return seq;
    }

    public synchronized long peek(String subject) {
        Long v = current.get(subject);
        return v == null ? loadStored(subject) : v;
    }

    private long loadStored(String subject) {
        Path file = storeDir.resolve(subject + ".seq");
        try {
            if (Files.exists(file)) {
                long v = Long.parseLong(Files.readString(file, StandardCharsets.US_ASCII).trim());
                log.info("Sequence restored: subject={}, last={}", subject, v);
                return v;
            }
        } catch (IOException | NumberFormatException e) {
            log.warn("Sequence file read failed, start from 0: subject={}, cause={}", subject, e.getMessage());
        }
        return 0L;
    }
}
