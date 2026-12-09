package com.pht.prs.parser;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * 파일 1건 파싱 결과.
 * <p>
 * 성공 레코드는 모두 메모리(리스트)에 보관했다가 파싱이 끝나면 한 번에 저장한다.
 */
public class ParseResult<T> {

    private final List<T> records = new ArrayList<>();
    private final Set<String> lotIds = new LinkedHashSet<>();
    private int totalCnt;
    private int failCnt;

    public void addSuccess(T record, String lotId) {
        records.add(record);
        totalCnt++;
        if (lotId != null && !lotId.isBlank()) {
            lotIds.add(lotId);
        }
    }

    public void addFail() {
        totalCnt++;
        failCnt++;
    }

    public List<T> getRecords() {
        return records;
    }

    public int getTotalCnt() {
        return totalCnt;
    }

    public int getSuccessCnt() {
        return records.size();
    }

    public int getFailCnt() {
        return failCnt;
    }

    public Set<String> getLotIds() {
        return lotIds;
    }

    /** 대표 Lot (파일에 Lot 이 하나면 그 Lot, 여러 개면 첫 Lot) */
    public String getFirstLotId() {
        return lotIds.isEmpty() ? null : lotIds.iterator().next();
    }

    public boolean isEmpty() {
        return totalCnt == 0;
    }
}
