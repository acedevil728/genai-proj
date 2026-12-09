# Photo 공정 알람 자동 분석 Agent

과제 정의서: [docs/01_project_definition.md](docs/01_project_definition.md)

## 처음 받았을 때

```powershell
git clone --recurse-submodules https://github.com/acedevil728/genai-proj.git
cd genai-proj
python simulator/generator/build_all.py   # 생성 데이터(DB 약 150MB, Splunk 로그 31일)를 다시 만든다. 1~2분, 시드 고정이라 항상 같다
python simulator/generator/verify.py      # 27/27 passed 확인
```

- 생성 데이터(`simulator/data/db`, `simulator/data/splunk`)는 크기 때문에 저장소에 넣지 않는다. 정답셋(`simulator/eval`)은 저장소에 있다.
- `agent-ui` 는 별도 저장소를 가리키는 서브모듈이다. 이미 clone 했다면 `git submodule update --init`.
- API 키는 `agent/.env` 에만 둔다 (`agent/.env.example` 참고, 버전 관리 제외).

이 저장소는 서로 독립된 3개 묶음으로 나뉜다. 묶음끼리는 **정해진 인터페이스로만** 연결한다.

| 묶음 | 폴더 | 내용 | 상태 |
|---|---|---|---|
| Agent UI | [agent-ui/](agent-ui/) (서브모듈: [chat-ui-with-motion](https://github.com/acedevil728/chat-ui-with-motion)) | 여러 Agent 공용 채팅 UI (Vue 3) + UI 백엔드 (Spring Boot 4 / Java 21, Agent 로 중계만) | 완료 (Agent 서비스 연결 대기) |
| 시뮬레이터 | [simulator/](simulator/) | 가상 Photo 공정 시스템: 설비 파일 수집·파싱·RV·처리기 소스 코드, 운영 문서, 인프라 모사(DB·Splunk 로그·RV), 데이터 생성기, 정답셋 | 소스·데이터 완료, Splunk Mock·DB MCP 서버 예정 |
| Agent | [agent/](agent/) | 알람 로그 기반 분석기: 직접 구현한 Tool 루프 + Claude API, Tool, Masking, RAG, 평가 — 계획 [agent/docs/PLAN.md](agent/docs/PLAN.md) | 0단계(평가 틀) 완료 |

```
agent-ui ──(REST + SSE: /api/agents/{id}/… → /v1/…)──▶ agent
agent ──(Splunk REST / DB MCP / 파일 읽기)──▶ simulator (실제 환경에서는 사내 Splunk·Oracle MCP·코드 저장소)
평가 ──▶ simulator/eval (Agent 접근 금지)
```

## 묶음 간 계약

| 연결 | 계약 | 정의 위치 |
|---|---|---|
| agent-ui ↔ agent | REST·SSE 이벤트, 리포트 JSON | [agent/API.md](agent/API.md), [agent-ui/web/src/types/agent.ts](agent-ui/web/src/types/agent.ts) |
| agent → simulator (로그) | Splunk REST `search/jobs/export` 형태, `index=pht_app` | 정의서 §5.3, §7.4 |
| agent → simulator (DB) | DB MCP `list_tables`/`describe_table`/`read_query` (읽기 전용) | 정의서 §7.4, [simulator/data/ddl](simulator/data/ddl) |
| agent → simulator (파일) | 읽기 허용 경로: `simulator/sample_system/`, `simulator/docs_ops/` 만 | 정의서 §7.4 |

`simulator/eval/`, `simulator/generator/` 는 정답이 들어 있으므로 **Agent 의 파일 Tool 허용 경로에 넣지 않는다.**
