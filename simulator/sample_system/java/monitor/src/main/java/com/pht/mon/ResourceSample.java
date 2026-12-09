package com.pht.mon;

/**
 * 서버 리소스 샘플 1건 (1분 간격, TB_SERVER_RESOURCE_HIST).
 *
 * @param cpuPct     CPU 사용률 (%)
 * @param memPct     메모리 사용률 (%, MemAvailable 기준)
 * @param memTotalMb 물리 메모리 (MB)
 * @param swapUsedMb swap 사용량 (MB)
 * @param loadAvg    1분 load average
 * @param busyProc   파일 처리 중인 워커 프로세스 수
 */
public record ResourceSample(double cpuPct, double memPct, long memTotalMb, long swapUsedMb, double loadAvg, int busyProc) {

    /** swap 사용량의 물리 메모리 대비 비율 (%) */
    public double swapPctOfMem() {
        return memTotalMb <= 0 ? 0.0 : swapUsedMb * 100.0 / memTotalMb;
    }
}
