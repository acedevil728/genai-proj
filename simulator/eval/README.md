# 정답셋 (Agent 접근 금지)

이 폴더는 평가 전용이다. Agent 의 파일 Tool 허용 경로에 넣지 않는다.

- scenarios.json: 시나리오별 정답 (근본 원인, 카테고리, 판정, 코드 위치, 필수 근거, 기대 조치)
- eval_set.jsonl: 평가 케이스 (입력 알람 = 실제 생성된 알람의 로그 라인 또는 이벤트 JSON)
- eval_extra.jsonl: 추가 케이스 — 지저분한 입력(X), 단서 없는 입력(Y), 답이 없는 문항(U) (extra_cases.py)
- split.json: 평가셋/테스트셋 분할 (agent/bench/split.py 가 만듦, 이 스크립트는 건드리지 않음)
- alarm_in_code_truth.csv: 코드 내 알람 정답본 (정적 추출 평가용)
- generation_report.json: 생성 통계, 경고
