package com.pht.prs.parser;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.prs.dispatch.ParseTask;
import com.pht.prs.spec.InterfaceSpec;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Set;

/**
 * Track 이벤트 로그 고정길이 파서 (TRK_EVT, 스펙 TRK-EVT-1.x).
 * <p>
 * 레코드 레이아웃은 TB_INTERFACE_FIELD(SEQ 순, LENGTH)를 따른다.
 * 앞 5개 필드는 고정: 시각(14) / 설비(10) / 이벤트코드(6) / Lot(10) / Wafer(2).
 */
public class EventLogFixedParser {

    private static final Logger log = LoggerFactory.getLogger(EventLogFixedParser.class);

    /** 이벤트 코드 정의 (설비 SW 5.2.x 기준) */
    private static final Set<String> KNOWN_EVENTS = Set.of(
            "LOTSTR", "LOTEND", "WFRIN", "WFROUT", "COATST", "COATED", "SBKST", "SBKED",
            "PEBST", "PEBED", "DEVST", "DEVED", "ALMSET", "ALMCLR", "IDLE", "PMSTR", "PMEND", "RCPCHG");

    public ParseResult<EventRecord> parse(byte[] content, ParseTask task, InterfaceSpec spec) {
        ParseResult<EventRecord> result = new ParseResult<>();
        String[] lines = new String(content, StandardCharsets.US_ASCII).split("\r?\n");
        for (int i = 0; i < lines.length; i++) {
            if (lines[i].isEmpty()) {
                continue;
            }
            EventRecord rec = parseRecord(lines[i], i + 1, task, spec);
            if (rec == null) {
                result.addFail();
            } else {
                result.addSuccess(rec, rec.getLotId());
            }
        }
        log.debug("Event log parsed: file={}, records={}, fail={}",
                task.getFileName(), result.getTotalCnt(), result.getFailCnt());
        return result;
    }

    /**
     * 레코드 1줄 파싱. 길이가 맞지 않으면 null.
     */
    EventRecord parseRecord(String line, int lineNo, ParseTask task, InterfaceSpec spec) {
        int expected = spec.getRecordLength();
        if (line.length() != expected) {
            AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId())
                    .file(task.getFileName(), task.getFileSize());
            AlarmManager.raise(AlarmCode.PRS_RECORD_LENGTH, ctx,
                    "Record length mismatch: expected={}, actual={}, lineNo={}", expected, line.length(), lineNo);
            return null;
        }

        List<InterfaceSpec.Field> fields = spec.getFields();
        String[] values = new String[fields.size()];
        int pos = 0;
        for (int i = 0; i < fields.size(); i++) {
            int len = fields.get(i).length();
            values[i] = line.substring(pos, pos + len).trim();
            pos += len;
        }

        String eventDt = values[0];
        String eqpId = values[1];
        String code = values[2];
        String lotId = values[3];
        String waferId = values[4];

        if (!KNOWN_EVENTS.contains(code)) {
            // 미정의 코드는 경고만 하고 레코드는 그대로 저장
            AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(eqpId).lot(lotId)
                    .file(task.getFileName(), task.getFileSize());
            AlarmManager.raise(AlarmCode.PRS_UNKNOWN_EVENT, ctx,
                    "Unknown event code: code={}, eqp={}", code, eqpId);
        }

        EventRecord rec = new EventRecord(eventDt, eqpId, code, lotId, waferId);
        for (int i = 5; i < fields.size(); i++) {
            rec.putAttr(fields.get(i).name(), values[i]);
        }
        return rec;
    }
}
