package com.pht.common.rv;

import com.tibco.tibrv.TibrvMsg;

/**
 * RV 수신 콜백.
 * <p>
 * {@link RvTransportWrapper#createListener(String, RvMessageCallback)} 로 등록하며,
 * 콜백은 RV dispatcher 스레드에서 호출된다. 콜백 안에서 오래 걸리는 작업을 하면
 * 수신 큐가 쌓여(rv.pending.msg.limit) slow consumer / DATALOSS advisory 의 원인이 된다.
 */
public interface RvMessageCallback {

    /**
     * 메시지 수신.
     *
     * @param subject 수신 subject (예: FAB1.PHT.TRK.SUMMARY)
     * @param msg     수신 메시지
     */
    void onMsg(String subject, TibrvMsg msg);

    /**
     * RV advisory 수신 (_RV.> ). 필요한 리스너만 구현한다.
     *
     * @param name advisory subject (예: _RV.ERROR.SYSTEM.DATALOSS.INBOUND.BCAST)
     * @param msg  advisory 메시지
     */
    default void onAdvisory(String name, TibrvMsg msg) {
        // 기본 무시
    }
}
