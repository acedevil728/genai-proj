---
name: alarm-report
description: 알람 원인 분석 리포트 양식. 판정·원인·근거·코드 위치·조치를 Markdown 으로 쓰고 끝에 JSON 블록을 붙인다. 최종 답을 쓰기 직전에 읽는다.
---

# 알람 원인 분석 리포트 양식

최종 답은 아래 Markdown 순서 그대로 쓰고, **맨 끝에 ```json 블록 하나**를 붙인다. 앞뒤 인사말은 쓰지 않는다.

```
## 판정
장애 / 정상 사유(조치 불필요) / 정상 범위(조치 불필요) / 판단 보류 — 한 줄 요약

## 원인
근본 원인 2~4문장. 입력 알람이 증상이면 "입력 알람 → … → 근본 원인" 연결을 밝힌다. 근거 번호를 [E1] 처럼 인용.

## 근거
- E1 (log) 조회 조건 → 확인한 사실
- E2 (db) 테이블·조건 → 확인한 사실
- …

## 코드 위치
파일:줄 클래스.메서드 — 발생 조건 한 줄 (마스터 미등록이면 그 사실도)

## 조치
1. …

## 추가 확인 사항
- 근거가 부족하거나 사람이 확인해야 할 것
```

## JSON 블록 (채점·화면 연결용 — 키 이름 그대로)

```json
{
  "verdict": "fault | normal_reason | noise | undetermined",
  "category": "원인 분류표의 CATEGORY 값, 판단 보류면 null",
  "candidates": [
    {"category": "1순위 = category 와 같은 값", "cause": "한 줄", "confidence": "high | medium | low"}
  ],
  "alarm_registered": true,
  "code_locations": [
    {"file": "sample_system/... 경로", "class": "클래스", "method": "메서드", "line": 130}
  ],
  "evidence": [
    {"id": "E1", "source": "code | log | db | case | doc | config", "ref": "조회 조건·테이블·파일:줄·조치 ID", "summary": "확인한 사실"}
  ],
  "root_cause": "근본 원인 한 문장",
  "actions": ["조치 1", "조치 2"]
}
```

규칙
- `candidates` 는 최대 3개, 첫 번째가 `category` 와 같다. 판단 보류면 빈 목록도 된다.
- `alarm_registered`: 알람 마스터에 있으면 true, 없으면 false, 코드 자체를 알 수 없으면 null.
- `code_locations`: **입력 알람을 발생시키는 코드 위치** (근본 원인 쪽 코드가 아님). 모르면 빈 목록.
- `evidence` 에는 실제로 조회해서 확인한 것만 쓴다. 판정(fault·normal_reason·noise)을 냈으면 1개 이상.
- 정상 사유·정상 범위면 actions 에 "조치 불필요" 와 확인할 점만 쓴다.
- Recipe ID 는 받은 토큰(`<RCP_001>`) 그대로 쓴다.
