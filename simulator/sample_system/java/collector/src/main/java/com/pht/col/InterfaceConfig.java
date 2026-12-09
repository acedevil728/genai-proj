package com.pht.col;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 인터페이스 정의 (TB_INTERFACE 1행).
 * <p>
 * 타임아웃·재시도 횟수·안정화 대기 시간은 인터페이스별 DB 값이 기준이며,
 * DB 값이 비어 있을 때만 application-col.properties 기본값을 쓴다 (InterfaceConfigDao 에서 채움).
 */
public class InterfaceConfig {

    private String ifId;
    private String eqpId;
    private String dataKind;        // SUMMARY / RESULT / EVENT / PARAM
    private String collectMethod;   // FTP / HTTP / SSH
    private String endpoint;        // FTP: ftp://user@host:port, HTTP: 설비 호스트, SSH: 호스트
    private String filePattern;     // 예: TRK01_SUM_{yyyymmdd}_{hhmm}.csv
    private String fileFormat;      // CSV / XML / JSON / FIXED
    private int fieldCount;
    private String srcPath;
    private int timeoutSec;
    private int retryCnt;
    private int stableWaitSec;
    private String specVersion;

    private transient Pattern fileRegex;

    public String getIfId() { return ifId; }
    public void setIfId(String ifId) { this.ifId = ifId; }
    public String getEqpId() { return eqpId; }
    public void setEqpId(String eqpId) { this.eqpId = eqpId; }
    public String getDataKind() { return dataKind; }
    public void setDataKind(String dataKind) { this.dataKind = dataKind; }
    public String getCollectMethod() { return collectMethod; }
    public void setCollectMethod(String collectMethod) { this.collectMethod = collectMethod; }
    public String getEndpoint() { return endpoint; }
    public void setEndpoint(String endpoint) { this.endpoint = endpoint; }
    public String getFilePattern() { return filePattern; }
    public void setFilePattern(String filePattern) { this.filePattern = filePattern; this.fileRegex = null; }
    public String getFileFormat() { return fileFormat; }
    public void setFileFormat(String fileFormat) { this.fileFormat = fileFormat; }
    public int getFieldCount() { return fieldCount; }
    public void setFieldCount(int fieldCount) { this.fieldCount = fieldCount; }
    public String getSrcPath() { return srcPath; }
    public void setSrcPath(String srcPath) { this.srcPath = srcPath; }
    public int getTimeoutSec() { return timeoutSec; }
    public void setTimeoutSec(int timeoutSec) { this.timeoutSec = timeoutSec; }
    public int getRetryCnt() { return retryCnt; }
    public void setRetryCnt(int retryCnt) { this.retryCnt = retryCnt; }
    public int getStableWaitSec() { return stableWaitSec; }
    public void setStableWaitSec(int stableWaitSec) { this.stableWaitSec = stableWaitSec; }
    public String getSpecVersion() { return specVersion; }
    public void setSpecVersion(String specVersion) { this.specVersion = specVersion; }

    /** 파일명이 FILE_PATTERN 과 일치하는지 */
    public boolean matches(String fileName) {
        return regex().matcher(fileName).matches();
    }

    /** 파일명에 Lot ID 가 들어가는 패턴({lot})이면 Lot ID 추출, 아니면 null */
    public String lotIdFromFileName(String fileName) {
        if (filePattern == null || !filePattern.contains("{lot}")) {
            return null;
        }
        Matcher m = regex().matcher(fileName);
        return m.matches() ? m.group("lot") : null;
    }

    private Pattern regex() {
        if (fileRegex == null) {
            StringBuilder sb = new StringBuilder();
            Matcher m = Pattern.compile("\\{([a-zA-Z]+)}").matcher(filePattern);
            int last = 0;
            while (m.find()) {
                sb.append(Pattern.quote(filePattern.substring(last, m.start())));
                sb.append("lot".equals(m.group(1)) ? "(?<lot>[A-Z0-9]+)" : "[A-Za-z0-9]+");
                last = m.end();
            }
            sb.append(Pattern.quote(filePattern.substring(last)));
            fileRegex = Pattern.compile(sb.toString());
        }
        return fileRegex;
    }

    @Override
    public String toString() {
        return "InterfaceConfig[" + ifId + ", eqp=" + eqpId + ", method=" + collectMethod + ", kind=" + dataKind
                + ", timeout=" + timeoutSec + "s, retry=" + retryCnt + ", stableWait=" + stableWaitSec + "s, spec=" + specVersion + "]";
    }
}
