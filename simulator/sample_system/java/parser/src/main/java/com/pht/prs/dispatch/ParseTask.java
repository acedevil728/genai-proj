package com.pht.prs.dispatch;

import java.io.IOException;
import java.io.Reader;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Properties;

/**
 * 파싱 작업 1건 (수집 파일 1개).
 * <p>
 * 분배 프로세스가 워커 inbox 디렉터리에 {txid}.task 파일(Properties)로 기록하고,
 * 워커 프로세스가 읽어서 처리한다.
 */
public class ParseTask {

    private String txId;
    private long collectSeq;
    private String ifId;
    private String eqpId;
    private String lotId;
    private String fileName;
    private String filePath;
    private long fileSize;
    private long assignedAt;
    private String procId;

    public static ParseTask read(Path taskFile) throws IOException {
        Properties p = new Properties();
        try (Reader r = Files.newBufferedReader(taskFile, StandardCharsets.UTF_8)) {
            p.load(r);
        }
        ParseTask t = new ParseTask();
        t.txId = p.getProperty("txid");
        t.collectSeq = Long.parseLong(p.getProperty("collectSeq", "0"));
        t.ifId = p.getProperty("ifId");
        t.eqpId = p.getProperty("eqpId");
        t.lotId = emptyToNull(p.getProperty("lotId"));
        t.fileName = p.getProperty("fileName");
        t.filePath = p.getProperty("filePath");
        t.fileSize = Long.parseLong(p.getProperty("fileSize", "0"));
        t.assignedAt = Long.parseLong(p.getProperty("assignedAt", "0"));
        t.procId = p.getProperty("procId");
        return t;
    }

    public void write(Path taskFile) throws IOException {
        Properties p = new Properties();
        p.setProperty("txid", txId);
        p.setProperty("collectSeq", String.valueOf(collectSeq));
        p.setProperty("ifId", ifId);
        p.setProperty("eqpId", eqpId == null ? "" : eqpId);
        p.setProperty("lotId", lotId == null ? "" : lotId);
        p.setProperty("fileName", fileName);
        p.setProperty("filePath", filePath);
        p.setProperty("fileSize", String.valueOf(fileSize));
        p.setProperty("assignedAt", String.valueOf(assignedAt));
        p.setProperty("procId", procId == null ? "" : procId);
        Path tmp = taskFile.resolveSibling(taskFile.getFileName() + ".tmp");
        try (Writer w = Files.newBufferedWriter(tmp, StandardCharsets.UTF_8)) {
            p.store(w, "parse task");
        }
        Files.move(tmp, taskFile); // 워커가 쓰는 중인 파일을 읽지 않도록 rename
    }

    private static String emptyToNull(String s) {
        return s == null || s.isEmpty() ? null : s;
    }

    public Path getPath() {
        return Paths.get(filePath);
    }

    public String getTxId() {
        return txId;
    }

    public void setTxId(String txId) {
        this.txId = txId;
    }

    public long getCollectSeq() {
        return collectSeq;
    }

    public void setCollectSeq(long collectSeq) {
        this.collectSeq = collectSeq;
    }

    public String getIfId() {
        return ifId;
    }

    public void setIfId(String ifId) {
        this.ifId = ifId;
    }

    public String getEqpId() {
        return eqpId;
    }

    public void setEqpId(String eqpId) {
        this.eqpId = eqpId;
    }

    public String getLotId() {
        return lotId;
    }

    public void setLotId(String lotId) {
        this.lotId = lotId;
    }

    public String getFileName() {
        return fileName;
    }

    public void setFileName(String fileName) {
        this.fileName = fileName;
    }

    public String getFilePath() {
        return filePath;
    }

    public void setFilePath(String filePath) {
        this.filePath = filePath;
    }

    public long getFileSize() {
        return fileSize;
    }

    public void setFileSize(long fileSize) {
        this.fileSize = fileSize;
    }

    public long getAssignedAt() {
        return assignedAt;
    }

    public void setAssignedAt(long assignedAt) {
        this.assignedAt = assignedAt;
    }

    public String getProcId() {
        return procId;
    }

    public void setProcId(String procId) {
        this.procId = procId;
    }

    @Override
    public String toString() {
        return "ParseTask[" + txId + ", " + ifId + ", " + fileName + ", " + fileSize + "B, proc=" + procId + "]";
    }
}
