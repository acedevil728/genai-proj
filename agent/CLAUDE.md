# Agent 작업 폴더 규칙

Photo 공정 알람 원인 분석 Agent(아이템 1)와 코드↔알람 마스터 불일치 점검 Agent(아이템 2)를 만든다.
Agent 는 `pht_agent/` 의 직접 구현한 Tool 호출 루프이고 LLM 은 Anthropic API 로 부른다. 계획: `docs/PLAN.md`, 실행 방법: `docs/RUNBOOK.md`.

## 반드시 지킬 것

- **정답은 보지도 고치지도 않는다.** `../simulator/eval/`, `../simulator/generator/` 는 채점 스크립트(`bench/score.py`, `bench/split.py`)만 읽는다. Agent 의 Tool 허용 경로에도 넣지 않는다.
- **확인 방법은 고정.** `bench/score.py` 의 채점 기준과 `split.json` 은 개선 중에 바꾸지 않는다. 테스트셋은 `--set test --final` 로 마지막에 한 번만.
- **개선은 한 번에 하나.** 바꾸기 전에 풀릴 케이스를 `docs/기록지.md` 에 적고 → 바꾸고 → 같은 평가셋으로 다시 재고 → `score.py --compare` 로 풀림·나빠짐을 적고 → 유지 또는 되돌림.
- **키는 파일에 쓰지 않는다.** `.env` 는 읽지도 출력하지도 않는다. 코드·로그·trace·리포트에 키를 남기지 않는다.
- **Recipe ID 는 LLM 으로 원본이 나가면 안 된다.** LLM 경계(`masking.py`)에서 `<RCP_nnn>` 으로 바꾸고, trace.jsonl 에는 마스킹된 내용만 쓴다. 채점이 누출을 센다(0 필수).

## Tool 을 추가·수정할 때

- `tools/<이름>.py` 하나 = Tool 하나. `SPEC`(이름, 설명, 입력 JSON Schema)과 `run(**kwargs) -> dict` 를 둔다.
- 설명에는 **무엇이 들어 있고, 무엇을 세며, 언제 쓰고, 무엇은 없는지**를 쓴다 (7일차).
- 결과는 행 수·길이 상한을 두고, 잘렸으면 잘렸다고 적는다. 오류는 예외 대신 `{"error": ...}` 로 돌려준다.
- `python -m tools.<이름> ...` 으로 단독 실행해 확인한다.
- 숫자·판정 기준·마스킹처럼 정확해야 하는 것은 프롬프트가 아니라 코드로.

## 코드 스타일

- 짧고 읽기 쉽게. 제출 코드의 아무 줄이나 설명할 수 있어야 한다 (캡스톤 규칙).
- 외부 라이브러리는 꼭 필요한 것만 (상업적 무료 라이선스만).
