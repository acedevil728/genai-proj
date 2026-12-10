# Agent 서비스 API (공용 Agent UI 가 호출하는 계약)

공용 Agent UI(`agent-ui/`)는 **여러 Agent** 를 같은 화면에서 쓴다. Agent 마다 단계(step) 구성과 결과 형식이 다르므로,
각 Agent 는 아래 계약으로 자기 정보·단계·진행·결과를 알려 준다. 분석 오케스트레이션, LLM 호출, Tool, 마스킹·복원,
이력·피드백 저장 등 **실제 기능은 모두 Agent 서비스에 있다.** UI 백엔드(`agent-ui/api`, Spring Boot)는 중계만 한다.

- 타입 정의의 기준: [agent-ui/web/src/types/agent.ts](../agent-ui/web/src/types/agent.ts)
- 설계 배경: [agent-ui/docs/DESIGN.md](../agent-ui/docs/DESIGN.md)

## 1. 연결 구조

```
브라우저 ──/api/agents/{agentId}/x──▶ UI 백엔드 ──/v1/x──▶ Agent 서비스 (agentId 로 찾은 주소)
                                                         └─(A2A, 선택)──▶ 다른 Agent 들
```

- UI 백엔드 설정 `agents.list[]` 에 `{id, name, base-url}` 로 Agent 를 등록한다. `id` 는 화면 주소(`/a/{id}`)와 API 경로에 쓰인다.
- UI 백엔드는 요청마다 `X-Request-Id` 헤더를 붙인다. Agent 는 로그에 그대로 남긴다.
- 모든 본문은 JSON(snake_case), 경로는 `/v1` 아래.

| 메서드·경로 | 요청 | 응답 |
|---|---|---|
| `GET /v1/manifest` | — | `200 AgentManifest` (아래 2) |
| `POST /v1/analyze` | `{ "input": "...", "thread_id": "선택" }` | `200 { "analysis_id", "thread_id" }` |
| `GET /v1/analyze/{analysis_id}/stream` | — | `200 text/event-stream` (아래 3) |
| `GET /v1/history` | — | `200 HistoryItem[]` |
| `GET /v1/thread/{thread_id}` | — | `200 AnalysisRecord[]` (저장된 이벤트 포함 — 화면이 재생해서 복원) |
| `GET /v1/report/{analysis_id}` | — | `200 AnalysisRecord` |
| `DELETE /v1/thread/{thread_id}` | — | `200 { "deleted": n }` · 진행 중이면 `409` · 없으면 `404`. 기록·실행 기록·피드백을 지움 |
| `DELETE /v1/history` | — | `200 { "deleted_threads", "skipped_running" }` (진행 중인 대화는 남김) |
| `POST /v1/feedback` | `{ "analysis_id", "rating": "correct\|partial\|incorrect", "correction"?, "comment"? }` | `200 {}` |
| `GET /v1/examples` | — | `200 ExampleInput[]` (데모용, 없으면 `[]`) |
| `GET /v1/health` | — | `200 { "status": "UP" }` |

ID(`analysis_id`, `thread_id`)는 `[A-Za-z0-9_-]{1,64}`.

**구현**: [`service.py`](service.py) (표준 라이브러리 HTTP 서버, `--item alarm|consistency --port`). 분석은 백그라운드 스레드에서
`runner.run_case(..., on_event=...)` 로 돌고, 진행 이벤트는 [`pht_agent/events.py`](pht_agent/events.py) 가 만든다
(Tool → 단계 매핑, 근거 카드는 모델이 쓴 근거 + 실제 Tool 결과로 로컬에서 구성). 스트림은 쌓인 이벤트를 처음부터 재생한 뒤 이어서 보낸다.
`/v1/examples` 는 데모 알람 + 평가셋 질문(입력만, `examples/eval_questions.jsonl`)을 준다.

## 2. manifest — Agent 소개 (A2A 의 Agent Card 에 대응)

```json
{
  "name": "테스트 실패 분석 Agent",
  "description": "CI 테스트 실패를 flaky / 회귀 / 환경 문제로 분류합니다.",
  "version": "0.3.0",
  "steps": [
    { "key": "ci_log", "title": "CI 로그 수집", "hint": "실패 job 로그", "short": "로그", "kind": "log" },
    { "key": "delegate_log", "title": "로그 분석 위임", "short": "위임", "kind": "delegate" },
    { "key": "report", "title": "분류·리포트", "short": "리포트", "kind": "report" }
  ],
  "input": { "placeholder": "실패한 테스트 이름을 붙여 넣으세요", "hint": "예: tests/test_x.py::test_y" },
  "notice": "입력창 아래 안내 문구 (선택)",
  "feedback": { "correction_label": "실제 분류" },
  "delegates": [{ "id": "log-analyzer", "name": "로그 분석 Agent" }]
}
```

- `steps` 는 **기본 계획**이다. 분석마다 `plan` 이벤트로 바꿀 수 있다.
- `kind` 는 아이콘·모션 선택에만 쓴다: `lookup · code · log · db · server · search · test · llm · delegate · report · generic`. 모르는 값은 generic.
- `short` 는 좁은 자리(모션 다이어그램)용 4자 내외 이름.
- UI 백엔드는 manifest 에 `id`(설정값)·`status`(UP/DOWN)를 덧붙여 화면에 준다. `name` 이 없으면 설정의 name 을 쓴다.

## 3. SSE 이벤트

`event:` 이름 + `data:` JSON 한 줄. 15초 넘게 이벤트가 없으면 주석 줄(`: ping`)을 보낸다.

| 이벤트 | data | 설명 |
|---|---|---|
| `plan` | `{ steps: StepDef[] }` | (선택, 처음에) 이번 분석의 단계 계획. 없으면 manifest.steps |
| `step_start` | `{ step, ts, title?, kind?, short?, agent?, parent? }` | 단계 시작. 계획에 없던 단계면 정의를 같이 싣는다 |
| `tool_call` | `{ step, call_id, tool, input, ts, agent? }` | Tool 호출 |
| `evidence` | `{ evidence: { id, step, kind, title, summary?, agent?, ... } }` | 근거. kind = `code · query · series · case · log` |
| `step_end` | `{ step, status, summary, elapsed_ms }` | status = `ok · warn · fail · skipped` |
| `report_delta` | `{ text }` | 결과 본문(Markdown) 조각. `[E1]` 로 근거 인용 |
| `input_required` | `{ question }` | 사용자에게 추가 정보 요청 후 멈춤. 사용자는 같은 `thread_id` 로 다시 `analyze` |
| `done` | `{ report: ReportDisplay }` | 완료 (아래 4) |
| `error` | `{ message }` | 실패 |

- `done` · `error` · `input_required` 이후 연결을 닫는다.
- 이미 끝난 분석을 다시 구독하면 저장된 이벤트를 재생한 뒤 닫는다.

### A2A — 다른 Agent 에 위임한 결과 표시

사용자가 고른 Agent 가 다른 Agent 에 일을 맡기면(A2A), **그 결과를 같은 이벤트 형식으로 바꿔** 보낸다. UI 는 A2A 전송 자체를 모른다.

```
event: step_start
data: {"step":"delegate_log","ts":"..."}                                   ← 위임 단계 (kind=delegate 는 계획에 있음)
event: step_start
data: {"step":"log_pattern","title":"실패 패턴 검색","kind":"log",
       "agent":{"id":"log-analyzer","name":"로그 분석 Agent"},"parent":"delegate_log","ts":"..."}   ← 위임받은 Agent 의 하위 단계
event: evidence
data: {"evidence":{"id":"E2","step":"log_pattern","agent":{"id":"log-analyzer","name":"로그 분석 Agent"}, ...}}
event: step_end
data: {"step":"log_pattern","status":"ok","summary":"...","elapsed_ms":1500}
event: step_end
data: {"step":"delegate_log","status":"ok","summary":"로그 분석 Agent 결과 수신","elapsed_ms":2200}
```

- `agent` : 그 단계·근거를 **실제로 수행한 Agent**. 화면은 선택한 Agent 와 다르면 이름 배지를 붙인다.
- `parent` : 하위 단계면 상위 단계 key. 화면은 들여쓰기로 보여 주고, 진행률은 최상위 단계만 센다.
- A2A 대응: manifest ≈ Agent Card, 분석 ≈ Task, `input_required`/`done`/`error` ≈ TaskState, 리포트 ≈ Artifact.

## 4. 결과 리포트 (화면 표시용)

```json
{
  "summary": {
    "badge": { "label": "Flaky", "tone": "ok" },
    "headline": "러너 부하 때 수신 대기 시간 초과",
    "subject": "test_seq_gap_detect",
    "tag": "FLAKY_TIMEOUT",
    "confidence": "high",
    "evidence": ["E1", "E2"],
    "chips": [{ "label": "코드 결함 아님", "tone": "ok" }]
  },
  "sections": [{ "title": "추가 확인 사항", "items": ["..."] }],
  "notices": [{ "tone": "warn", "text": "Recipe ID 1건은 LLM 에 토큰으로만 전달됐습니다." }],
  "masking": [{ "token": "<RCP_001>", "value": "PH-N3A-M1-01" }],
  "contributors": [{ "id": "test-triage", "name": "테스트 실패 분석 Agent", "role": "분류" },
                   { "id": "log-analyzer", "name": "로그 분석 Agent", "role": "로그 분석 (A2A)" }],
  "trace": { "model": "claude-opus-5-5", "tool_calls": 6, "elapsed_sec": 16.4, "input_tokens": 18200, "output_tokens": 890 },
  "data": { "...": "Agent 고유 결과 원본 (예: 알람 분석 부록 B 형식). 화면은 해석하지 않음" }
}
```

- `tone` : `fault`(장애·오류) · `warn`(주의) · `ok`(정상) · `info`(참고) · `neutral`
- 본문은 `report_delta` 로 오고, 이 객체에는 머리 요약과 보조 섹션만 둔다. 모두 선택 필드다.
- `masking` : 화면 표시용으로 **Agent 가 로컬에서 복원한** 값. LLM 트레이스 저장본은 마스킹 상태를 유지한다 (정의서 §7.8).
- 알람 분석 Agent 는 부록 B 형식 결과를 이 형식으로 바꿔서 보내고, 원본은 `data` 에 둔다.

## 5. 오류

`4xx/5xx` 에 `{ "error": "CODE", "message": "..." }`. UI 백엔드는 Agent 의 상태 코드와 본문을 그대로 전달한다.
UI 백엔드가 직접 만드는 오류: 등록되지 않은 Agent `404 AGENT_NOT_FOUND`, 연결 실패 `503 AGENT_UNAVAILABLE`, 입력 형식 `400 INVALID_REQUEST`, 입력 길이 초과 `413`.
