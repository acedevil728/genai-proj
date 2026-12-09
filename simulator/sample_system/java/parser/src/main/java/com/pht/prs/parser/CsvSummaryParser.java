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
 * Track Summary CSV 파서 (TRK_SUM, 스펙 TRK-SUM-2.x).
 * <p>
 * 헤더 1행 + Wafer 단위 데이터 행. 필드 순서는 고정이며 필드 수는 TB_INTERFACE.FIELD_COUNT 로 검증한다.
 * 필드 수가 다른 행은 해당 행만 실패 처리하고 나머지 행은 계속 파싱한다.
 */
public class CsvSummaryParser {

    private static final Logger log = LoggerFactory.getLogger(CsvSummaryParser.class);

    /** 필드 순서 (interface_spec_track.md 기준, 2.3 = 24필드) */
    static final List<String> FIELD_NAMES = List.of(
            "LOT_ID", "WAFER_ID", "SLOT_NO", "EQP_ID", "RECIPE_ID", "PRODUCT", "LAYER", "STEP_ID",
            "COAT_START_DT", "COAT_END_DT", "SPIN_RPM", "PR_DISPENSE_ML", "SOFT_BAKE_TEMP", "SOFT_BAKE_SEC",
            "PEB_TEMP", "PEB_SEC", "DEV_TIME_SEC", "HP_TEMP_MAX", "CUP_EXH_PRESSURE", "CHAMBER_TEMP",
            "CHAMBER_HUMIDITY", "FILM_THICK", "FILM_UNIFORMITY", "RESULT_CODE");

    /** 숫자형 측정값 필드 */
    private static final Set<String> NUMERIC_FIELDS = Set.of(
            "SPIN_RPM", "PR_DISPENSE_ML", "SOFT_BAKE_TEMP", "SOFT_BAKE_SEC", "PEB_TEMP", "PEB_SEC",
            "DEV_TIME_SEC", "HP_TEMP_MAX", "CUP_EXH_PRESSURE", "CHAMBER_TEMP", "CHAMBER_HUMIDITY",
            "FILM_THICK", "FILM_UNIFORMITY");

    private static final String DELIMITER = ",";

    /**
     * 파일 내용 전체를 받아 파싱한다.
     *
     * @param content 파일 전체 바이트 (ParseWorker 가 메모리에 적재)
     */
    public ParseResult<TrackSummaryRecord> parse(byte[] content, ParseTask task, InterfaceSpec spec) {
        ParseResult<TrackSummaryRecord> result = new ParseResult<>();
        String text = new String(content, StandardCharsets.UTF_8);
        String[] lines = text.split("\r?\n");

        int dataLines = 0;
        for (int i = 1; i < lines.length; i++) { // 0번 행은 헤더
            String line = lines[i];
            if (line.isBlank()) {
                continue;
            }
            dataLines++;
            TrackSummaryRecord rec = parseLine(line, i + 1, task, spec);
            if (rec == null) {
                result.addFail();
            } else {
                result.addSuccess(rec, rec.getLotId());
            }
        }

        if (dataLines == 0) {
            // 설비 미가동 구간 등에서 헤더만 있는 파일이 들어온다
            AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(task.getLotId())
                    .file(task.getFileName(), task.getFileSize());
            AlarmManager.raise(AlarmCode.PRS_EMPTY_FILE, ctx,
                    "Empty file (header only): file={}, size={}", task.getFileName(), task.getFileSize());
        }
        log.debug("CSV parsed: file={}, lines={}, ok={}, fail={}",
                task.getFileName(), dataLines, result.getSuccessCnt(), result.getFailCnt());
        return result;
    }

    /**
     * 데이터 1행 파싱. 실패 시 null.
     */
    TrackSummaryRecord parseLine(String line, int lineNo, ParseTask task, InterfaceSpec spec) {
        String[] fields = line.split(DELIMITER, -1);
        String lotId = fields.length > 0 ? fields[0].trim() : null;
        String waferId = fields.length > 1 ? fields[1].trim() : null;
        String eqpId = fields.length > 3 ? fields[3].trim() : task.getEqpId();
        String fileName = task.getFileName();
        long fileSize = task.getFileSize();
        String txId = task.getTxId();

        if (fields.length != spec.getFieldCount()) {
            AlarmContext ctx = AlarmContext.of(txId).eqp(eqpId).lot(lotId).wafer(waferId).file(fileName, fileSize);
            AlarmManager.raise(AlarmCode.PRS_FIELD_COUNT_MISMATCH, ctx,
                    "Field count mismatch: expected={}, actual={}, file={}", spec.getFieldCount(), fields.length, fileName);
            return null;
        }

        TrackSummaryRecord rec = new TrackSummaryRecord();
        rec.setLotId(lotId);
        rec.setWaferId(waferId);
        rec.setEqpId(eqpId);
        rec.setRecipeId(fields[4].trim());
        rec.setProduct(fields[5].trim());
        rec.setLayer(fields[6].trim());
        rec.setStepId(fields[7].trim());
        rec.setCoatStartDt(fields[8].trim());
        rec.setCoatEndDt(fields[9].trim());
        rec.setResultCode(fields[FIELD_NAMES.size() - 1].trim());

        AlarmContext ctx = AlarmContext.of(txId).eqp(eqpId).lot(lotId).wafer(waferId).file(fileName, fileSize);
        Double slot = toNumber("SLOT_NO", fields[2].trim(), lineNo, ctx);
        if (slot == null) {
            return null;
        }
        rec.setSlotNo(slot.intValue());

        for (int idx = 10; idx < FIELD_NAMES.size() - 1; idx++) {
            String name = FIELD_NAMES.get(idx);
            String raw = fields[idx].trim();
            if (!NUMERIC_FIELDS.contains(name)) {
                continue;
            }
            if (raw.isEmpty()) {
                rec.putParam(name, null); // NULL 허용 필드는 판정 단계에서 처리
                continue;
            }
            Double v = toNumber(name, raw, lineNo, ctx);
            if (v == null) {
                return null;
            }
            rec.putParam(name, v);
        }
        return rec;
    }

    /**
     * 숫자 변환. 형식 오류면 알람 후 null.
     */
    Double toNumber(String field, String value, int lineNo, AlarmContext ctx) {
        try {
            return Double.valueOf(value);
        } catch (NumberFormatException e) {
            AlarmManager.raise(AlarmCode.PRS_NUMBER_FORMAT, ctx,
                    "Numeric format error: field={}, value={}, line={}", field, value, lineNo);
            return null;
        }
    }
}
