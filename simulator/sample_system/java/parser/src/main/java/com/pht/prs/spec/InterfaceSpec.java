package com.pht.prs.spec;

import java.util.Collections;
import java.util.List;

/**
 * 인터페이스 스펙 (TB_INTERFACE + TB_INTERFACE_FIELD).
 * <p>
 * 설정 파일 값은 기본값일 뿐이고, 실제 파싱 기준(필드 수, 스펙 버전, 필드 길이)은 DB 기준정보를 따른다.
 */
public class InterfaceSpec {

    /** TB_INTERFACE_FIELD 한 행 */
    public record Field(int seq, String name, String dataType, int length, boolean nullable) {
    }

    private final String ifId;
    private final String eqpId;
    private final String dataKind;      // SUMMARY / PARAM / RESULT / EVENT
    private final String collectMethod; // FTP / HTTP / SSH
    private final String fileFormat;    // CSV / JSON / XML / FIXED
    private final int fieldCount;
    private final int timeoutSec;
    private final String specVersion;
    private final List<Field> fields;

    public InterfaceSpec(String ifId, String eqpId, String dataKind, String collectMethod, String fileFormat,
                         int fieldCount, int timeoutSec, String specVersion, List<Field> fields) {
        this.ifId = ifId;
        this.eqpId = eqpId;
        this.dataKind = dataKind;
        this.collectMethod = collectMethod;
        this.fileFormat = fileFormat;
        this.fieldCount = fieldCount;
        this.timeoutSec = timeoutSec;
        this.specVersion = specVersion;
        this.fields = fields == null ? Collections.emptyList() : List.copyOf(fields);
    }

    public String getIfId() {
        return ifId;
    }

    public String getEqpId() {
        return eqpId;
    }

    public String getDataKind() {
        return dataKind;
    }

    public String getCollectMethod() {
        return collectMethod;
    }

    public String getFileFormat() {
        return fileFormat;
    }

    /** CSV / FIXED 의 필드 수 (TB_INTERFACE.FIELD_COUNT) */
    public int getFieldCount() {
        return fieldCount;
    }

    public int getTimeoutSec() {
        return timeoutSec;
    }

    public String getSpecVersion() {
        return specVersion;
    }

    public List<Field> getFields() {
        return fields;
    }

    /** 고정길이 레코드 전체 길이 = 필드 LENGTH 합 */
    public int getRecordLength() {
        int sum = 0;
        for (Field f : fields) {
            sum += f.length();
        }
        return sum;
    }

    public boolean isEqpType(String prefix) {
        return eqpId != null && eqpId.startsWith(prefix);
    }

    @Override
    public String toString() {
        return "InterfaceSpec[" + ifId + ", " + fileFormat + ", fields=" + fieldCount + ", ver=" + specVersion + "]";
    }
}
