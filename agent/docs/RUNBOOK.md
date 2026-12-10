# 직접 실행해 보기 (단계별 시나리오)

각 단계가 끝나면 아래 명령을 **직접** 실행해서 결과를 눈으로 확인한다. 명령은 모두 `agent` 폴더에서 PowerShell 로 실행한다.

```powershell
cd C:\Users\User\Documents\genai_miniproj\agent
```

- 결과는 `bench\runs\<시각>_<아이템>_<셋>_<태그>\` 에 쌓인다. `summary.md` 가 요약, `scores.csv` 는 케이스별 표(엑셀로 열림), `cases\<케이스>\` 에 리포트와 호출 기록이 있다.
- ⏳ 표시가 있는 시나리오는 그 단계가 끝나야 쓸 수 있다.

---

## 0단계 — 확인 방법과 뼈대 (지금 실행 가능, API 키 불필요)

### 0-1. 평가셋 / 테스트셋 분할 확인

```powershell
python bench\split.py
```

보이는 것:
```
split.json 그대로 (변경 없음)
eval: 61건, 시나리오 25개 | 유형 {'연쇄': 20, '단일': 14, ..., '답없음': 3} | 입력 {'log': 29, 'json': 26, 'messy': 3, 'no_clue': 3} | ...
test: 21건, 시나리오 17개 | ...
숨긴 시나리오(테스트에만): S12, S14, S24, S5
아이템 2 평가 모듈 ['COL', 'PRS', 'PRC', 'COM', 'UI'] / 테스트 모듈 ['SND', 'MON']
```
- 몇 번을 실행해도 같은 결과여야 한다 (시드 고정). 분할 결과는 정답 폴더 `simulator\eval\split.json` 에 있다.
- 평가셋 61 = 시나리오 52 + 지저분한 입력 3(X) + 단서 없는 입력 3(Y) + 답 없는 문항 3(U). 추가 케이스는 `simulator\eval\eval_extra.jsonl` (재료 만들기 가이드의 함정).

### 0-2. 채점기 자체 점검

```powershell
python bench\test_score.py
```

보이는 것: `ok: 정답 그대로 → 맞음 100.0%, 코드 위치 100.0%, 누출 0 / 원본 흘림 → 누출 2건 / 아이템 2 재현율 100.0% (심은 불일치 12건)`
- 정답을 그대로 낸 가짜 결과는 100점, Recipe 원본을 흘린 결과는 누출로 잡히는지 확인하는 것이다.

### 0-3. 파이프라인 점검 (가짜 Agent)

```powershell
python bench\run_eval.py --agent dummy --tag pipeline
```

보이는 것: 61건이 바로 끝나고 `맞음 0/61 (0.0%)` · `Recipe 누출 1건`.
- 가짜 Agent 는 항상 같은 답(장애/OTHER)을 내므로 0점이 바닥값이다.
- 누출 1건은 정상이다: 가짜 Agent 는 마스킹을 하지 않아서, Recipe ID 가 든 입력 1건이 그대로 기록됐다. 진짜 Agent 는 0건이어야 한다.

```powershell
python bench\run_eval.py --agent dummy --item consistency --tag pipeline
```

보이는 것: 모듈별 표. 아무것도 찾지 않았으므로 재현율 0, `놓친 것` 열에 심은 불일치가 보인다.

### 0-4. 결과 파일 열어 보기

```powershell
explorer bench\runs
```
- 가장 최근 폴더의 `summary.md`(유형별 표, 4칸 진단, 틀린 케이스 목록)와 `scores.csv` 를 열어 본다.

### 0-5. API 키 넣기 (1단계 전에)

```powershell
Copy-Item .env.example .env
notepad .env
```
- `ANTHROPIC_API_KEY=` 뒤에 키를 붙여 넣고 저장한다. `.env` 는 제출 ZIP 에서 빠진다.

---

## 1단계 — v0, 끝까지 한 번 ⏳

### 1-1. 설정 확인 (API 호출 없음)

```powershell
python cli.py check
```
보이는 것: 모델 이름, 키 있음/없음(값은 안 보임), 데이터 경로, Tool 목록.

### 1-2. Tool 하나씩 직접 돌려 보기 (API 호출 없음)

```powershell
python -m tools.lookup_alarm COL-E-1003
python -m tools.splunk_search "2026-11-10 03:00" "2026-11-10 04:00" --count_by host --max_rows 3
python -m tools.query_db describe TB_FILE_COLLECT_HIST
python -m tools.query_db query --sql "SELECT CAUSE_CATEGORY, COUNT(*) FROM TB_ACTION_HIST GROUP BY 1"
python -m tools.search_cases "FTP 로그인 실패 530 수집" --top_k 3
python -m tools.read_code grep sample_system/config "stable"
python -m tools.compare_master COL
```
보이는 것: 각 Tool 의 JSON 결과 (인자는 Tool 입력 순서대로, 나머지는 `--이름 값`). Recipe ID 는 원본으로 보인다(로컬 실행이라서). LLM 으로 갈 때만 `<RCP_nnn>` 으로 바뀐다.
- 잘못된 조회는 예외 대신 `{"error": ...}` 로 나온다: `python -m tools.query_db query --sql "DELETE FROM TB_CONFIG"`

### 1-3. 알람 1건 분석 (API 호출 있음, 건당 약 $0.1·30~60초)

```powershell
python cli.py analyze --file examples\edi_retry.txt
python cli.py analyze --file examples\cpu_high.txt
python cli.py consistency COL
```
보이는 것: 호출한 Tool 이 한 줄씩 → 판정·원인 카테고리·마스터 등록 → LLM·Tool 호출 수와 토큰 → 리포트 파일 경로(`out\<시각>_alarm\report.md`).
- `examples\` 는 평가셋·테스트셋에 없는 데모용 알람이다 (평가에 섞이지 않게). 직접 알람 한 줄을 따옴표로 넣어도 된다.

### 1-4. 표본 실행 → 전체 실행 → 시작 결과

> 재료 난이도 점검 (재료 만들기 가이드): v0 맞음이 90% 를 넘으면 함정을 더 심고, 0% 에 가까우면 정답표·채점을 다시 확인한다.

```powershell
python bench\run_eval.py --agent pht --sample 20 --tag v0-try
python bench\run_eval.py --agent pht --tag v0
python bench\run_eval.py --agent pht --tag v0-2nd
python bench\run_eval.py --agent b0 --tag b0
python bench\run_eval.py --agent pht --item consistency --tag v0
```
- 표본 20건으로 시간·토큰을 먼저 본 뒤 전체 61건. 같은 설정을 2번 돌려 흔들림을 본다. `b0` 는 Tool 없이 알람 문장만 LLM 에 준 비교 기준.
- `summary.md` 의 숫자를 `docs\기록지.md` 의 "시작 결과" 표에 옮긴다.

### 1-5. 케이스 하나 들여다보기

```powershell
python bench\show_case.py bench\runs\<run 폴더> C001
```
보이는 것: 입력 알람 → Tool 호출 순서(오류 난 호출은 결과도) → 판정·카테고리·후보 → 정답과 비교 → 필수 근거별 확보 여부(O/X, `-` 는 자동 확인 불가).
- `--full` 을 붙이면 모든 Tool 결과의 앞부분도 보인다. 호출 기록 원본은 `cases\<케이스>\trace.jsonl` (LLM 으로 나간 마스킹된 내용만).

---

## 2단계 — 개선 (3번 이상) ⏳

한 번의 개선 = 아래 순서 그대로.

1. 직전 run 의 `summary.md` 에서 4칸 진단과 틀린 케이스를 본다. 몇 건은 `show_case.py` 로 들여다본다.
2. **바꾸기 전에** `docs\기록지.md` 에 "풀릴 케이스 예측"을 적는다.
3. 한 가지만 바꾼다 (Tool 설명, 판정 규칙, 정형 Tool, 검색 방식 등).
4. 다시 잰다 (빠르게 볼 땐 `--sample 20`, 판정은 전체로):
   ```powershell
   python bench\run_eval.py --agent pht --tag imp1
   python bench\score.py bench\runs\<imp1 폴더> --compare bench\runs\<v0 폴더>
   ```
   보이는 것: `공통 61건: 전 49 → 후 55` / `풀림 5: C014 C031 ...` / `나빠짐 1: C040`
5. 기록지에 결과와 판단(유지·되돌림)을 적는다.

---

## 3단계 — 테스트와 제출 ⏳

```powershell
python bench\run_eval.py --agent pht --set test --final --tag final
python bench\run_eval.py --agent pht --item consistency --set test --final --tag final
```
- 테스트셋은 **한 번만** 돌아간다. 두 번째는 막힌다(`bench\runs\TEST_LOCK.json`).

```powershell
python bench\pack_submit.py
```
보이는 것: 제출 ZIP 경로, 들어간 파일 수, `.env`·키·실데이터 검사 결과.

### (선택) 화면으로 보기 — 실제 Agent 연결

```powershell
..\agent-ui\start.cmd
```
- `agent\service.py` 두 개(8100 알람 분석, 8101 정합성 점검) + UI 백엔드(8080) + 웹 UI(5173)가 뜬다. 종료는 `..\agent-ui\stop.cmd`.
- 우상단 **테스트 질문** 버튼: 평가셋 61건의 입력(정답 없음)과 데모 알람을 검색·유형별로 골라 바로 분석한다.
- 화면에서 보이는 것: 단계별 진행(Tool 호출이 어느 단계인지), 근거 카드(코드·DB 행·로그 줄·과거 사례), 판정 배지·리포트, Recipe 토큰 복원표.
- 분석 1건 = 실제 API 호출(약 $0.14, 30~60초). 기록은 `agent\out\service\<item>\` 에 남아 재시작해도 이력이 보인다.
- Agent 서비스만 따로: `python service.py --item alarm --port 8100` (평가 실행 `bench\run_eval.py` 와는 별개 — 설정 지문이 같으면 같은 Agent).
- 평가셋 질문 목록을 다시 만들 때: `python bench\export_questions.py`
