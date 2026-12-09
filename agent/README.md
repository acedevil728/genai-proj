# Agent — Photo 공정 알람 분석기

- 아이템 1: 알람 한 줄 → 판정(장애/정상 사유/정상 범위), 원인 후보, 근거, 조치 리포트 (Agent + RAG)
- 아이템 2: 모듈 → 코드 속 알람과 알람 마스터의 불일치 점검표 (Agent)

Agent 는 직접 구현한 Tool 호출 루프(Python)이고, LLM 은 Anthropic API 로 호출한다 (과제 정의서 §7.1~§7.8).
사내 LLM(OpenAI 호환)은 같은 루프에 Provider 만 추가한다 (4단계).

| 문서 | 내용 |
|---|---|
| [docs/PLAN.md](docs/PLAN.md) | 구축 계획 (0~4단계, 확인 방법, 함정) |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) | **직접 실행해 보기** — 단계별 명령과 보여야 하는 결과 |
| [docs/기록지.md](docs/기록지.md) | 개선 과정 기록지 (시작 결과, 개선 3번 이상, 테스트) |
| [bench/traps.md](bench/traps.md) | 함정 목록 |
| [API.md](API.md) | Agent UI 가 호출하는 Agent 서비스 계약 (4단계) |
| [CLAUDE.md](CLAUDE.md) | 이 작업 폴더의 개발 규칙 |

## 폴더

```
agent/
  CLAUDE.md, .claude/          개발 규칙, 개발용 권한·Hook (정답 폴더 수정·.env 열람 차단)
  .env.example                 키 이름만 — agent/.env 로 복사해서 직접 채움 (제출 제외)
  pht_agent/                   Agent 본체 — 루프, LLM Adapter, 마스킹, 저장 전 검증 (1단계)
    result_schema.py           결과 형식 (Agent 가 내고 채점이 읽음)
  tools/                       Tool 스크립트 (1단계)
  skills/                      SKILL.md (1단계)
  bench/
    split.py                   정답셋 78건 → 평가셋 58 / 테스트셋 20 (시드 고정, 결과는 simulator/eval/split.json)
    run_eval.py                일괄 실행 (케이스별 리포트·호출 기록·토큰·시간) → 자동 채점
    score.py                   채점 · --compare 로 풀림/나빠짐
    test_score.py              채점기 자체 점검
    dummy_agent.py             파이프라인 점검용 가짜 Agent
    traps.md                   함정 목록 (파일 · 함정 · 겨냥한 문항)
    work_examples.md           업무 한 건 먼저 적기 (입력 → 정답 3건)
    runs/                      실행 결과
  docs/
```

## 지켜야 할 것

- 정답(`../simulator/eval/`, `../simulator/generator/`)은 채점 스크립트만 읽는다. Agent 의 Tool 은 접근하지 못한다.
- API 키는 `agent/.env` 에만. 코드·로그·trace·리포트에 남기지 않는다.
- Recipe ID 는 LLM 으로 원본이 나가지 않는다 (마스킹, 채점에서 누출 0 건 확인).
