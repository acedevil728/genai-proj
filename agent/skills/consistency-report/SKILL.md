---
name: consistency-report
description: 코드↔알람 마스터 불일치 점검표 양식. 항목별 유형·근거·조치를 표로 쓰고 끝에 JSON 블록을 붙인다. 최종 답을 쓰기 직전에 읽는다.
---

# 불일치 점검표 양식

```
## 요약
모듈 X: 코드 알람 N종, 마스터 M종, 불일치 K건 (유형별 건수)

## 불일치 목록
| 알람 코드 | 유형 | 코드 위치 | 근거 | 조치 제안 |
|---|---|---|---|---|

## 확인이 더 필요한 후보
- 넣지 않은 후보와 이유 (오탐을 줄이기 위해 확신이 없는 것은 여기에)
```

맨 끝에 ```json 블록 하나:

```json
{
  "modules": ["ABC"],
  "findings": [
    {"alarm_code": "ABC-W-0000", "type": "unregistered | dead | level_mismatch | msg_mismatch | dup_use",
     "file": "sample_system/... 또는 null", "line": 34, "evidence": "근거 한 줄", "action": "조치 제안 한 줄"}
  ]
}
```

규칙
- 한 알람 코드에 유형이 둘이면 항목을 둘로 쓴다.
- `dead` 는 코드 위치가 없으므로 file·line 을 null 로.
- 확신이 없는 후보는 findings 에 넣지 않고 "확인이 더 필요한 후보"에만 쓴다.
