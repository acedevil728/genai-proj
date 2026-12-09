package com.pht.common.util;

import org.slf4j.MDC;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * TXID(파일 1건 처리 단위 ID) 생성 및 현재 스레드 보관.
 * <p>
 * 형식: "TX" + yyyyMMddHHmmss + "-" + 4자리 일련번호 (예: TX20261201091022-0457)
 * <br>
 * TXID 는 COL 에서 파일 수집 시 처음 발급되어 PRS → SND(RV 메시지 필드) → PRC 로 그대로 전파된다.
 * 일련번호는 프로세스별 카운터이며, 프로세스 간 충돌을 줄이기 위해 시작값을 무작위로 둔다.
 */
public final class TxContext {

    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyyMMddHHmmss");
    private static final AtomicInteger SEQ = new AtomicInteger(ThreadLocalRandom.current().nextInt(10_000));
    private static final ThreadLocal<String> CURRENT = new ThreadLocal<>();

    public static final String MDC_KEY = "txid";

    private TxContext() {
    }

    /** 새 TXID 발급 (스레드에 바인딩하지 않음) */
    public static String newTxId() {
        int seq = Math.floorMod(SEQ.getAndIncrement(), 10_000);
        return "TX" + LocalDateTime.now().format(TS) + "-" + String.format("%04d", seq);
    }

    /** 새 TXID 를 발급해 현재 스레드에 바인딩 */
    public static String begin() {
        String txId = newTxId();
        bind(txId);
        return txId;
    }

    /** 상위 모듈에서 전달받은 TXID 를 현재 스레드에 바인딩 (PRS/SND/PRC) */
    public static void bind(String txId) {
        CURRENT.set(txId);
        if (txId != null) {
            MDC.put(MDC_KEY, txId);
        }
    }

    /** 현재 스레드의 TXID (없으면 null) */
    public static String current() {
        return CURRENT.get();
    }

    public static void clear() {
        CURRENT.remove();
        MDC.remove(MDC_KEY);
    }
}
