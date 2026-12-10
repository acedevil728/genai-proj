# 과제 정의서 — Photo 공정 알람 자동 분석 Agent

| 항목 | 내용 |
|---|---|
| 문서 버전 | v1.9 |
| 작성일 | 2026-12-10 |
| 과제 유형 | LLM 응용 미니 프로젝트 — **Agent(핵심) + RAG(보조) + Fine-tuning(필요 시)** |
| 대상 도메인 | 반도체 Photo 공정 — Spinner(Track, Coater/Developer) · Scanner(노광) 설비/공정 데이터 |
| 실행 형태 | 예시(가상) 환경에서 구축·검증 → 실제 환경(사내 LLM API(OpenAI 호환), Oracle, 실 Splunk/RV)으로 이관 가능한 구조 |
| 데이터 보호 | 실제 환경에서는 소스 코드·로그·DB 데이터를 외부 LLM으로 보내지 않음. 사내 LLM에도 **Recipe ID는 마스킹 후 전달** (§7.8) |
| 구현 범위 | Agent 는 직접 구현한 Tool 호출 루프 + **Claude API** 로 구현. 사내 LLM 은 Provider 인터페이스와 이관 가이드만 제공. 구축 계획과 캡스톤(12/10~12/11) 범위는 `agent/docs/PLAN.md` (§11) |

### 변경 이력
| 버전 | 내용 |
|---|---|
| v0.1 | 초안 (도메인·LLM·메시지 방식은 가정 상태) |
| v1.0 | 확정 사항 반영: Photo Spinner/Scanner 도메인, RV(non-buffered, multicast/broadcast), WPF UI(비중 낮음), Splunk API 로그 조회, Claude API(예시)/OpenAI API(실제), DB 전용 MCP, 문서는 직접 읽기, Fine-tuning 필요 시 적용(V100/RTX4090), 알람 양식 자체 정의, 일정·인원 표기 생략 |
| v1.1 | 실제 환경 GPU를 V100 16GB로 확정하고 Fine-tuning 모델 크기 기준 조정. LLM 인증 키(Claude/OpenAI)는 별도 환경 변수 파일로 제공하는 방식 확정 |
| v1.2 | 실제 환경 LLM은 사내 LLM API(OpenAI 호환)로 확정하고 외부 LLM 전송 금지 반영. Recipe 정보 마스킹 설계(§7.8), 관련 요구사항·KPI·평가·리스크 추가. 정식 양식은 아직 미수령 |
| v1.3 | 마스킹 범위를 Recipe ID로 한정. 사내 LLM 사양 반영(Tool calling 지원, 컨텍스트 1M, 호출 제한 미확인). 이번 구현 범위를 Claude Provider로 한정하고 사내 LLM Provider는 이관 시 추가 |
| v1.4 | 운영 특성 반영(§4.6): Lot ID를 주 상관 키로 지정, 수집 방식 FTP/HTTP(설비 EDI)/SSH 명령, 재시도 2회, 파일 크기 수십 Byte~5GB, 서버당 약 16개 프로세스, 메모리·swap·CPU 리소스 이슈. Resource Monitor(MON) 모듈, 리소스·프로세스 이력 테이블, 관련 시나리오(S15~S21)·요구사항·KPI 추가 |
| v1.5 | DB 접속·세션 알람 반영(§4.7): 접속 실패, 계정 잠김, 커넥션 풀 고갈, 세션 한도 초과, 장기 세션·blocking. 알람 유형 `DB`, DB 세션·커넥션 풀 이력 테이블, 시나리오(S22~S26), DB 장애 시 Agent 동작 원칙 추가 |
| v1.6 | Agent 웹 UI 설계 추가(§7.9): Vue 3 기반 채팅 UI, Photo 공정 모션(PR이 중앙에서 퍼지는 Spin coating 로더, 회로 패턴이 드러나는 노광 진행 맵), 상업적 사용이 무료인 오픈소스 라이선스 정책 |
| v1.7 | UI 백엔드를 Spring Boot(Java 21) 중계 전용으로 확정, 실제 기능은 Agent 서비스에 두는 원칙 반영(§7.9, `agent/API.md`). 저장소를 Agent UI / 시뮬레이터 / Agent 세 묶음으로 분리(부록 A). PRC 수신 구조를 PRIMARY(PRC-01)·STANDBY(PRC-02)로 확정, API 경로에 대화 단위 조회 추가 |
| v1.8 | Agent UI 를 여러 Agent 공용으로 확장 (manifest, 가변 단계, A2A 표시, Agent 등록부). 기준 문서를 `agent/API.md`, `agent-ui/docs/DESIGN.md` 로 이관 |
| v1.9 | 구축 계획 확정(`agent/docs/PLAN.md`): 평가 틀을 먼저 고정하고 v0 를 끝까지 돌린 뒤 한 번에 하나씩 개선(0~4단계, §11). 개인 캡스톤 아이템(RAG + 에이전트 2개: 알람 원인 분석, 코드↔마스터 불일치 점검) 반영. 정답셋 82건(시나리오 70 + 지저분한 입력·단서 없는 입력·답 없는 문항 각 4), 평가셋 61 / 테스트셋 21 분할(§6.8). 연동 계층 단계화(캡스톤은 파일·SQLite 직접 조회, Splunk REST Mock·DB MCP 는 4단계). Claude Code CLI 는 개발 도구로만 사용. 결과 형식(부록 B)·디렉터리(부록 A)·산출물·리스크·결정 사항 갱신 |

---

## 1. 과제 개요

### 1.1 과제명
**LLM Agent 기반 Photo 공정 데이터 시스템 알람 자동 분석**
(부제: 소스 코드·알람 마스터·Splunk 로그·운영 DB를 근거로 원인 추정과 조치 가이드를 자동 생성)

### 1.2 추진 배경
- Photo 공정의 Spinner(Track)·Scanner 설비 데이터는 **파일 수집 → 파싱 → RV 메시지 전송 → 백엔드 처리** 순서로 여러 Java 모듈을 거치며, 운영자는 WPF UI로 현황을 본다.
- 모듈마다 알람이 수십 종 있고, 알람이 나면 운영자가 수작업으로 분석한다.
  1. 알람 코드로 **등록된 Error 알람 리스트(알람 마스터)** 확인
  2. **소스 코드**에서 발생 위치와 조건 검색
  3. **Splunk**에서 앞뒤 로그와 같은 Lot ID의 모듈 간 로그 추적
  4. **DB 기준정보**(설비, 인터페이스 스펙, Recipe, Reticle, RV Subject) 확인
  5. **DB 이력정보**(수집/파싱/전송/수신/처리 이력, 과거 알람·조치) 확인
  6. 원인 판단 → 조치 → 조치 이력 기록
- 특히 **RV가 non-buffered(신뢰 전송 보장 없음) 방식**이라 송신 측은 "성공"인데 수신 측에서 메시지가 빠지는 경우가 있다. 이때 원인을 찾으려면 송신·수신 이력과 RV advisory 로그를 함께 대조해야 해서 분석 난이도가 높다.
- 운영 환경 특성도 분석을 어렵게 한다.
  - 설비로의 HTTP 호출(EDI)은 매우 불안정해 재시도 경고가 일상적으로 발생한다. 정상 범위의 재시도와 실제 장애를 구분해야 한다.
  - 파일 크기가 수십 Byte부터 1~5GB까지 다양하고, 서버당 약 16개 프로세스가 파일 전체와 파싱 결과를 메모리에 올려 처리한다. 대용량 파일이 몰리면 swap 사용, CPU 80% 초과 같은 리소스 알람이 생기고, 이것이 다른 알람(처리 지연, RV 유실 등)의 근본 원인이 되기도 한다.
- 분석 품질이 **담당자 경험에 의존**한다. 코드와 알람 마스터가 서로 맞지 않는 경우(미등록 알람, 메시지 불일치)도 혼선을 일으킨다.

### 1.3 과제 목적
1. 알람 1건이 들어오면 Agent가 **알람 마스터 → 소스 코드/문서(직접 읽기) → Splunk 로그 → DB(MCP) → 과거 사례(RAG)**를 스스로 조회해 **원인 후보와 조치 가이드를 근거와 함께** 제시한다.
2. 실제 환경을 그대로 쓸 수 없으므로 실제 구조를 본뜬 **가상 시스템**(예시 소스 코드, 알람 리스트, 운영 문서, Splunk Mock, SQLite DB)을 만들어 검증한다.
3. LLM 제공자(예시: Claude API, 실제: 사내 LLM API(OpenAI 호환))와 DB(예시: SQLite, 실제: Oracle)를 **바꿔 끼울 수 있는 구조**로 만들어 실제 환경 이관 가능성을 확인한다.
4. 직접 읽기 / RAG / Fine-tuning이 각각 얼마나 기여하는지 **정량적으로 비교**한다.

### 1.4 과제 범위

| 구분 | 포함 (In-Scope) | 제외 (Out-of-Scope) |
|---|---|---|
| 데이터 | 가상 소스 코드(Java 6모듈(MON 포함) + C# WPF UI), 코드 내 알람 로그 리스트, 등록 Error 알람 리스트, 운영 문서, Splunk Mock 로그, SQLite 기준/이력 DB | 실제 운영 코드·로그·DB |
| 기능 | 알람 단건 분석, 연쇄 알람 근본 원인 추적, 코드 위치·발생 조건 제시, 로그/DB 근거 제시, 조치 가이드, 분석 리포트, 코드↔마스터 정합성 점검, Recipe ID 마스킹 | 자동 조치 실행(재기동, 데이터 수정 등), 실시간 알람 구독 연동 |
| LLM 기법 | Agent(Tool Calling + MCP), RAG(조치 이력·문서), Fine-tuning(효과가 입증될 때만) | 모델 사전학습 |
| 연동 | DB 전용 MCP 서버(SQLite), Splunk REST API Mock, 로컬 파일 읽기 | 실제 Oracle/Splunk/RV 연결, 사내 LLM Provider 구현·검증 (이관 방안만 문서화) |
| UI | Agent 웹 채팅 UI (Vue 3, §7.9) + CLI | 운영용 정식 UI, 사용자 인증·권한 관리 |

---

## 2. 현황 및 문제점 (AS-IS)

| # | 문제점 | 영향 |
|---|---|---|
| P1 | 알람 분석이 담당자 경험·암묵지에 의존 | 담당자 부재 시 분석 지연, 인수인계 어려움 |
| P2 | 알람 → 코드 위치 추적을 수동 검색으로 수행 | 모듈이 많을수록 탐색 시간 증가 |
| P3 | 알람 마스터와 실제 코드 불일치 (미등록, 사장 코드, 메시지·레벨 불일치) | 잘못된 가이드 참조, 혼선 |
| P4 | 근거 확인에 Splunk 검색(SPL)과 여러 DB 테이블 조회가 모두 필요 | 조회 부담, 확인 누락 |
| P5 | RV non-buffered 특성상 송신 성공·수신 누락 같은 "보이지 않는 실패"가 존재 | 근본 원인(수신 측 부하, 네트워크/서비스 설정) 파악 어려움 |
| P6 | 연쇄 알람(수집 실패 → 파싱 입력 없음 → 처리 지연)에서 증상만 조치 | 근본 원인이 남아 재발 |
| P7 | 과거 조치 이력이 쌓여 있어도 유사 사례 검색이 어려움 | 같은 원인을 반복해서 분석 |
| P8 | 리소스(메모리·swap·CPU) 알람과 업무 알람의 시간적 연관을 사람이 맞춰 봐야 함 | 근본 원인(대용량 파일 동시 처리 등)을 놓치고 증상만 조치 |
| P9 | 불안정한 EDI 재시도 경고, 단발성 CPU 초과 같은 "정상 범위 노이즈"가 많음 | 불필요한 대응, 또는 실제 장애를 노이즈로 오판 |
| P10 | DB 접속 실패·장기 세션은 전 모듈·전 서버에 동시에 영향을 주어 알람이 폭주함 | 공통 원인(DB 계정, 리스너, 세션 한도, 커넥션 누수, 장기 트랜잭션)을 찾기 전까지 개별 알람에 매달림. 영향이 가장 큰 알람 |

---

## 3. 목표 (TO-BE) 및 기대 효과

### 3.1 TO-BE 시나리오 (예)
```
[알람 입력]
  alarm_code=PRC-E-4030  module=PRC  server=PHT-PRC-01  eqp=PHT-SCN-02
  msg="RV sequence gap detected: subject=FAB1.PHT.SCN.RESULT, expected=18231, received=18240"
      │
      ▼
[Agent]
  1) 알람 정의 조회        → 마스터: 등록됨, Error, 표준 조치 "송신 이력 대조 후 재전송"
                              코드: RvResultListener.java:211 (seq != lastSeq+1)
  2) 코드·문서 직접 읽기   → 수신 리스너는 단일 스레드 큐 처리, 큐 적재 한도 설정값 참조
                              운영 문서: RV advisory 대응 가이드 확인
  3) Splunk 조회          → 같은 시각 PRC 서버 로그에 _RV.*.DATALOSS.* / SLOWCONSUMER advisory 존재
                              PRC 처리 지연(처리시간 급증) 로그 확인
  4) DB 조회 (MCP)        → TB_RV_SEND_HIST: seq 18232~18239 송신 "성공" (송신 측은 정상)
                              TB_RV_RECV_HIST: 동일 seq 수신 기록 없음
                              TB_BATCH_JOB_HIST: 같은 시각 대량 집계 배치가 PRC-01에서 실행 중
  5) 유사 사례 (RAG)      → ACT-2026-0917: "집계 배치와 수신 리스너 동시 실행 → slow consumer → data loss"
      │
      ▼
[분석 리포트]
  - 원인 후보 1 (높음): 집계 배치로 인한 수신 프로세스 처리 지연 → RV slow consumer → 메시지 유실
  - 원인 후보 2 (낮음): 네트워크 구간 패킷 유실 (다른 수신 서버에는 유실 없음 → 가능성 낮음)
  - 조치: 누락 seq 8건 재전송 요청, 배치 실행 시간대 분리 또는 수신 처리 분리, 큐 한도 점검
  - 근거: [코드] RvResultListener.java:211 / [로그] Splunk 3건 / [DB] SEND 8건-RECV 0건 / [사례] ACT-2026-0917
```

### 3.2 정량 목표 (KPI) — 가상 데이터 기준

| KPI | 정의 | 목표 |
|---|---|---|
| 원인 추정 정확도 (Top-1) | 정답 근본 원인 = Agent 1순위 | ≥ 70% |
| 원인 추정 정확도 (Top-3) | 정답이 상위 3개 후보 안에 있음 | ≥ 90% |
| 코드 위치 정확도 | 알람 발생 위치의 클래스·메서드를 맞힘 | ≥ 90% |
| 필수 근거 확보율 | 시나리오별 필수 로그/테이블을 조회한 비율 | ≥ 85% |
| Tool 호출 성공률 | Tool 호출이 오류 없이 결과를 돌려준 비율 (= 1 − Tool 오류율) | ≥ 95% |
| 근거 충실도 (Groundedness) | 리포트 주장 중 근거가 있는 비율 (score.py 에서는 재지 않음 — 리포트 표본을 따로 검수) | ≥ 90% |
| 정합성 점검 재현율 | 일부러 심어 둔 코드↔마스터 불일치 탐지율 | ≥ 90% |
| 정상 범위 판정 정확도 | "조치 불필요"가 정답인 케이스(EDI 재시도 후 성공, 단발성 CPU 초과 등)에서 판정과 사유 카테고리를 모두 맞힌 비율 (유형별 표의 정상 범위·정상 사유 행). 실제 장애를 정상으로 오판한 건은 틀린 케이스 표에서 확인 | ≥ 80%, 오판 최소화 |
| Recipe 마스킹 누출 | LLM으로 나간 요청에 원본 Recipe ID가 포함된 건수 | **0건** (필수) |
| 응답 시간 / 비용 | 알람 1건 분석 완료 시간, 토큰 사용량 | ≤ 90초, 건당 토큰 기록 |
| 판단 보류 정확도 | 근거가 존재하지 않는 알람(답 없는 문항)을 "판단 보류"로 낸 비율 (유형별 표의 답없음 행). 근거 없이 원인을 지어내면 오답 | 기록 (시작 결과 후 목표 설정) |
| 입력 견고성 | 입력 형식별 표에서 지저분한 입력(잡담·줄바꿈·화면 표 복사)·단서 없는 입력의 정답률 (기준은 원인 추정 정확도와 같음) | 기록 (시작 결과 후 목표 설정) |

> 목표치는 시작 결과(B0, v0, §9) 측정 후 다시 조정한다. 평가셋·테스트셋 구성은 §6.8.

### 3.3 기대 효과
- 알람 1차 분석 시간 단축, 분석 품질 표준화, 신규 인력 온보딩 지원
- RV 유실처럼 "송신 정상·수신 누락" 유형을 체계적으로 탐지·설명
- 알람 마스터 품질 개선 (불일치 자동 탐지)
- 조치 이력이 지식으로 쌓이는 구조 확보

---

## 4. 대상 시스템 정의 (가상 시스템)

### 4.1 도메인 개요 — Photo 공정

| 설비 | 역할 | 주요 데이터 (예시) |
|---|---|---|
| **Spinner (Track)** — Coater/Developer | PR 도포(Spin Coat), Soft Bake, PEB, 현상 | Spin speed(rpm), PR dispense 량, Hot plate 온도, Bake 시간, Cup 배기압, 온습도, 막두께 |
| **Scanner** — 노광기 | Reticle 패턴 노광, Alignment, Focus/Leveling | Dose(mJ/cm²), Focus offset, Leveling, Alignment 결과, Overlay 보정값, Reticle ID, Shot/Field 수 |
| **Litho Cell** | Track 1대 + Scanner 1대가 인라인으로 연결된 단위 | 같은 Lot/Wafer가 Track → Scanner → Track(현상) 순서로 이동 |

- 가상 Fab: `FAB1`, 설비: `PHT-TRK-01~04`, `PHT-SCN-01~04` (Cell `LC01~LC04`)
- 공정 키: Lot ID, Wafer ID(슬롯), Product, Layer, Step, Recipe ID, Reticle ID
- 벤더·모델명은 일반화된 가상 이름 사용 (`VENDOR_A`, `TRK-MODEL-X` 등)

### 4.2 시스템 구성

| 모듈 ID | 모듈명 | 언어 | 역할 | 알람 번호 대역 |
|---|---|---|---|---|
| COL | File Collector | Java | FTP 다운로드, 설비 HTTP 호출(EDI), SSH 원격 명령 실행으로 파일 수집. 재시도 최대 2회, 파일 안정화(쓰기 완료) 확인, 수집 이력 기록 | 1xxx |
| PRS | Parser | Java | Track Summary(CSV), Scanner 결과(XML), 이벤트 로그(고정길이)를 인터페이스 스펙대로 파싱·검증 | 2xxx |
| SND | RV Publisher | Java | 파싱 결과를 RV 메시지로 발행(broadcast/multicast), 송신 이력·시퀀스 번호 기록 | 3xxx |
| PRC | Data Processor | Java | RV 구독 → 시퀀스 검증 → 기준정보 매핑(Recipe/Reticle/Cell) → Spec 판정 → 저장, 집계 배치 | 4xxx |
| UI | Monitoring UI | C# (WPF) | 처리 현황·알람 조회, 수동 재처리 요청 (알람은 소수, **알람 처리는 백엔드 중심**) | 5xxx |
| MON | Resource Monitor | Java | 서버별 CPU·메모리·swap 사용률, 프로세스 상태(기동/종료/OOM/재기동)를 수집하고 임계 초과 시 알람. **DB 세션 모니터**(세션 수·장기 세션·blocking 세션 주기 점검) 포함 | 6xxx |
| COM | Common Library | Java | 알람 발생 유틸(AlarmManager), RV Transport 래퍼, DB 접속, 설정 로딩, 로깅 | 9xxx |

- COL·PRS·SND·PRC는 **멀티프로세스**로 동작한다. 서버당 약 16개 프로세스가 떠 있고, 작업(파일/Lot)이 프로세스에 나뉘어 할당된다.

### 4.3 데이터 흐름
```
[Track/Scanner 원천 서버]
        │ 파일(CSV/XML/LOG)
        ▼
   [COL 수집] ──▶ [PRS 파싱] ──▶ [SND RV 발행] ══ RV (non-buffered, multicast/broadcast) ══▶ [PRC 수신·처리] ──▶ [DB]
        │              │                │      subject: FAB1.PHT.{TRK|SCN}.{SUMMARY|RESULT|EVENT}       │
        └──────────────┴────────────────┴─────────────── 앱 로그 / 알람 ───────────────────────────────┘
                                                              │
                                                     [Splunk] (index=pht_app)  ← Agent가 REST API로 조회
                                                              │
                                                      [WPF UI] ← 운영자
```

### 4.4 RV 메시지 특성 (분석에 영향을 주는 점)
- **Non-buffered / 신뢰 전송 미보장**: 송신 API 호출이 성공해도 수신을 보장하지 않는다. 수신 측 부하, daemon 연결, 네트워크 문제로 **조용히 유실**될 수 있다.
- **Multicast/Broadcast**: 같은 subject를 여러 수신자가 받는다. "특정 수신 서버만 유실"인지 "전체 유실"인지로 원인 범위를 좁힐 수 있다.
- **Advisory 메시지**: 유실·지연 시 RV daemon이 advisory를 낸다(예: `_RV.ERROR.SYSTEM.DATALOSS.INBOUND.BCAST`, slow consumer 경고). 앱이 이를 로그로 남긴다는 가정이다.
- **보완 설계(가상 시스템에 구현)**: 메시지에 `LOT_ID`·`TXID`·`SEQ_NO` 필드를 넣고, 수신 측이 시퀀스 gap을 검사해 알람(PRC-E-4030)을 낸다. 송신/수신 이력을 각각 DB에 기록해 **대조 분석**이 가능하게 한다.
- 예시 Java 코드는 TIBCO RV Java API를 감싼 **래퍼 인터페이스(`RvTransportWrapper`)** 기준으로 작성한다. 라이브러리가 없어도 코드는 읽히고 분석되면 되며, 컴파일·실행은 요구하지 않는다.

### 4.5 RV Subject 체계 (안)
| Subject | 발행 | 구독 | 내용 |
|---|---|---|---|
| `FAB1.PHT.TRK.SUMMARY` | SND | PRC | Track Wafer 단위 Summary |
| `FAB1.PHT.SCN.RESULT` | SND | PRC | Scanner Lot/Wafer 노광 결과 |
| `FAB1.PHT.{TRK,SCN}.EVENT` | SND | PRC | 설비 이벤트 로그 |
| `FAB1.PHT.CTRL.REPROCESS` | UI/PRC | SND | 재처리·재전송 요청 |
| `FAB1.PHT.ALARM.{MODULE}` | 전 모듈 | UI, 알람 수집기 | 알람 이벤트 브로드캐스트 |

### 4.6 운영 특성 (분석에 영향을 주는 점)

**(1) 상관 키 — Lot ID**
- 실제 운영에서는 **Lot ID를 키로 잡는 경우가 많다.** 모든 앱 로그, 이력 테이블, RV 메시지에 `LOT_ID`를 넣고, Agent는 Lot ID로 모듈 간 흐름을 추적한다.
- 보조 키: `EQP_ID` + 파일명(파일 단위), `TXID`(파일 1건 처리 단위 ID — 파일 하나에 여러 Lot이 있거나 Lot 하나가 여러 파일로 나뉠 때 구분용), `SEQ_NO`(RV 메시지 단위)

**(2) 수집 방식과 재시도**
| 방식 | 대상 | 특성 |
|---|---|---|
| FTP | 원천 서버의 Track Summary, Scanner 결과 파일 | 대용량 파일은 전송 시간이 길어 타임아웃 설정이 중요 |
| HTTP (설비 EDI) | 설비에 직접 HTTP 호출해 데이터 요청 | **매우 불안정.** 다만 보통 2~3회 시도 안에 정상 응답 |
| SSH 명령 | 설비/원천 서버에서 원격 명령 실행 (파일 목록 조회, 압축, 로그 추출 등) | 계정·권한·호스트 키 변경, 명령 실행 시간 초과 등이 실패 원인 |
- 재시도 정책: **최초 1회 + 재시도 2회(총 3회)**. 재시도할 때마다 WARN 알람(`COL-W-…`), 3회 모두 실패하면 ERROR 알람(`COL-E-…`)
- 분석 관점: EDI 재시도 경고는 일상적이다. **재시도 후 성공했는지, 같은 설비에서 연속 실패하는지, 다른 설비도 실패하는지**로 정상 범위 불안정과 실제 장애(설비 서비스 다운 등)를 구분한다. 3회로도 부족해 가끔 생기는 단발성 소진도 정상 범위에 가깝다.

**(3) 파일 크기**
- 작게는 수십 Byte, 크게는 **1~5GB**
- 작은 파일: 헤더만 있거나 빈 파일 → 파싱 결과 0건 / 대용량: 전송 타임아웃, 부분 전송, 메모리 부족
- 예시 데이터에서는 GB 단위 파일을 실제로 만들지 않는다. 파일 크기는 이력·로그의 메타데이터(`FILE_SIZE`)로 표현하고, 실제 샘플 파일은 작은 것만 둔다.

**(4) 멀티프로세스와 리소스**
- 서버당 약 16개 프로세스가 동작하며, 각 프로세스는 **파일 전체와 파싱 결과를 메모리에 올려** 처리한다.
- 대용량 파일 여러 건이 같은 서버에 동시에 몰리면 메모리 부족 → **swap 사용 증가** → 처리 지연·GC 지연 → 심하면 프로세스 OOM 종료·재기동 (처리 중이던 Lot 누락)
- 작업이 순간적으로 몰리면 **CPU 사용률이 80%를 넘어 알람**이 발생한다. 짧게 끝나는 단발성 초과는 정상 범위일 수 있다.
- 분석 관점: 리소스 알람은 그 자체가 결과이기도 하고, 다른 알람(처리 지연, 타임아웃, RV slow consumer로 인한 유실)의 근본 원인이기도 하다. **같은 서버·같은 시간대의 리소스 추이, 프로세스별 처리 중 파일과 크기, 재기동 이력**을 함께 봐야 한다.

### 4.7 DB 접속·세션 알람 (최중요 알람군)

전 모듈이 DB에 이력·기준정보를 읽고 쓰기 때문에, DB 접속·세션 문제는 **모든 서버·프로세스에 동시에 영향을 주는 가장 중요한 알람**이다.

**발생 지점**
- 각 모듈 프로세스의 커넥션 풀(`COM` `DbConnectionPool`): 접속 실패, 인증 실패, 커넥션 획득 타임아웃
- DB 세션 모니터(`MON`): 일정 주기로 세션 현황을 조회해 장기 세션·blocking 세션·세션 수 과다를 점검 (실제 Oracle의 세션 뷰 조회를 모사)

**알람 목록 (안)**
| 코드 | 레벨 | 내용 | 대표 원인 |
|---|---|---|---|
| COM-F-9001 | F | DB 접속 실패 | 리스너 중단, 네트워크 단절, DB 재기동·Failover |
| COM-F-9002 | F | DB 인증 실패·계정 잠김 | 비밀번호 만료·변경, 반복 실패로 계정 잠김 |
| COM-E-9003 | E | 커넥션 획득 타임아웃 (풀 고갈) | 커넥션 누수, 풀 크기 부족, 느린 SQL로 반환 지연 |
| COM-E-9004 | E | 세션·프로세스 한도 초과로 접속 거부 | 프로세스 수 × 풀 크기 × 서버 수가 DB 한도 초과 |
| MON-W-6020 | W | 장기 세션 감지 (기준 시간 초과, 기본 30분) | 커밋 없는 장기 트랜잭션, 멈춘(hang) 프로세스, 반환 안 된 커넥션 |
| MON-E-6021 | E | Blocking 세션 감지 (다른 세션이 Lock 대기) | 장기 트랜잭션이 Lock 보유 → 다른 프로세스 Lock timeout |
| MON-W-6022 | W | 세션 수 임계 초과 (한도의 85%) | 풀 설정 변경, 프로세스 증설, 누수 진행 중 |
- 실제 환경의 Oracle 오류 코드를 로그에 그대로 남긴다 (예: `ORA-12541` 리스너 없음, `ORA-01017` 인증 실패, `ORA-28000` 계정 잠김, `ORA-00018`/`ORA-00020` 세션·프로세스 한도 초과).

**분석 관점**
- **영향 범위로 원인 범위를 좁힌다**: 전 서버 동시 → DB·계정·네트워크 공통 원인 / 특정 모듈·서버만 → 해당 프로세스의 누수·설정 / 특정 시간대만 → 배치·작업 계획
- 장기 세션은 **어느 서버·프로세스·모듈의 세션인지, 어떤 SQL을 실행 중인지, 누구를 막고 있는지**를 함께 본다. 다른 모듈의 Lock timeout(PRC-E-4021 등)의 근본 원인일 수 있다.
- 세션 한도는 **프로세스 수(서버당 약 16) × 프로세스당 풀 최대 크기 × 서버 수**로 계산되므로, 풀·프로세스 설정 변경 이력과 함께 본다.
- 장기 세션 강제 종료(kill) 같은 조치는 Agent가 실행하지 않는다. 대상 세션과 근거를 제시하고 DBA 확인을 권고한다.

**DB 장애 시 Agent 동작 원칙**
- 실제 환경에서 DB가 장애이면 Agent의 DB MCP 조회도 실패할 수 있다. 이때 분석을 멈추지 않고 **DB 조회 실패 자체를 근거로 기록**한 뒤 Splunk 로그·코드·설정·운영 문서로 분석을 이어 간다.
- Agent의 DB MCP는 장애를 키우지 않도록 **읽기 전용 계정, 커넥션 1개, 짧은 타임아웃, Lock을 잡지 않는 조회만** 사용한다.

---

## 5. 알람 양식 정의

### 5.1 알람 코드 체계
- 형식: `{모듈}-{레벨}-{번호}` 예) `COL-E-1003`, `PRS-W-2101`, `PRC-E-4030`
- 레벨: `F`(Fatal) / `E`(Error) / `W`(Warning) / `I`(Info)
- 번호 대역: COL 1xxx / PRS 2xxx / SND 3xxx / PRC 4xxx / UI 5xxx / MON 6xxx / COM 9xxx
- 유형 구분(마스터의 `ALARM_TYPE`): `SYS`(시스템/연동 오류), `DATA`(데이터 검증 오류 — Spec out, 기준정보 미존재 등), `RV`(메시지 전송/수신), `RES`(리소스 — CPU·메모리·swap·프로세스), `DB`(DB 접속·인증·커넥션 풀·세션)
- DB 접속 실패·인증 실패는 레벨 `F`, 통보 대상(`NOTIFY_YN=Y`)으로 등록한다 (§4.7).

### 5.2 코드 내 알람 발생 방식
```java
AlarmManager.raise(AlarmCode.PRS_FIELD_COUNT_MISMATCH,          // "PRS-E-2005"
    AlarmContext.of(txId).eqp(eqpId).lot(lotId).file(fileName),
    "Field count mismatch: expected={}, actual={}, file={}", spec.getFieldCount(), fields.length, fileName);
```
```csharp
AlarmClient.Raise("UI-E-5001", ctx, $"API server connection failed: host={host}, timeout={timeoutMs}ms");
```
- 알람 코드는 상수 클래스(`AlarmCode.java`)와 문자열 리터럴 **두 방식을 섞어** 쓴다 (정적 추출 난이도를 현실적으로 반영).

### 5.3 알람 로그 라인 양식 (앱 로그 → Splunk)
```
2026-12-01 09:10:23.456 ERROR [PHT-PRS-02] [prs-p07] [CsvSummaryParser:142] ALARM code=PRS-E-2005 lot=L2612010A eqp=PHT-TRK-03 wafer=07 txid=TX20261201091022-0457 file=TRK03_SUM_20261201_0910.csv size=48213 msg="Field count mismatch: expected=24, actual=23, file=TRK03_SUM_20261201_0910.csv"
```
| 필드 | 설명 |
|---|---|
| timestamp, level | 발생 시각(ms), 로그 레벨 |
| server, process, class:line | 발생 서버, 프로세스 인스턴스(서버당 약 16개 중 하나), 클래스·라인 |
| `ALARM` 키워드 | 일반 로그와 알람 로그 구분 |
| code / lot / eqp / wafer | 알람 코드, **Lot ID(주 상관 키)**, 설비, Wafer |
| txid / file / size | 파일 처리 단위 ID(보조 키), 파일명, 파일 크기(Byte) |
| msg | 메시지 본문 |

- Splunk 색인: `index=pht_app`, `sourcetype=pht:{col|prs|snd|prc|ui}`, RV advisory는 `sourcetype=pht:rv`, 리소스·프로세스 상태는 `sourcetype=pht:mon`
- 알람 앞뒤에는 일반 INFO/WARN 로그, 예외 Stack trace도 함께 생성한다 (분석 맥락 제공 + 노이즈).

### 5.4 알람 이벤트 양식 (Agent 입력, RV/DB 공통)
```json
{
  "alarm_id": "ALM-20261201-000123",
  "alarm_code": "PRS-E-2005",
  "level": "E",
  "module": "PRS",
  "server": "PHT-PRS-02",
  "process": "prs-p07",
  "occur_time": "2026-12-01T09:10:23.456+09:00",
  "lot_id": "L2612010A",
  "eqp_id": "PHT-TRK-03",
  "wafer_id": "07",
  "txid": "TX20261201091022-0457",
  "message": "Field count mismatch: expected=24, actual=23, file=TRK03_SUM_20261201_0910.csv"
}
```
- 같은 이벤트가 RV subject `FAB1.PHT.ALARM.{MODULE}`로 브로드캐스트되고 `TB_ALARM_HIST`에 저장된다.
- Agent는 **알람 이벤트 JSON** 또는 **알람 로그 라인 원문** 둘 다 입력으로 받는다.

---

## 6. 구축 대상 예시 데이터 (Synthetic Dataset)

> 품질은 **예시 데이터의 현실성**과 **정답셋 설계**에 좌우된다. 근본 원인을 먼저 정하고, 그에 맞는 기준정보 변경·로그·이력·연쇄 알람을 **거꾸로 생성**해 인과적으로 맞물리게 만든다.

### 6.1 소스 코드

| 모듈 | 언어 | 규모(안) | 주요 클래스(예시) |
|---|---|---|---|
| COM | Java | 6~8 파일 | `AlarmManager`, `AlarmCode`, `RvTransportWrapper`, `DbConnectionPool`(접속 재시도, 획득 타임아웃, 풀 상태 기록), `ConfigLoader`, `TxContext` |
| COL | Java | 10~12 파일 | `FtpCollector`, `HttpEdiCollector`, `SshCommandExecutor`, `RetryPolicy`, `FileStabilityChecker`, `CollectScheduler`, `WorkerProcessPool`, `CollectHistoryDao` |
| PRS | Java | 8~10 파일 | `CsvSummaryParser`(Track), `ScannerResultXmlParser`, `EventLogFixedParser`, `InterfaceSpecLoader`, `FileSizeGuard`, `ParseHistoryDao` |
| SND | Java | 6~8 파일 | `RvPublisher`, `SequenceGenerator`, `MessageBuilder`, `ReprocessListener`, `SendHistoryDao` |
| PRC | Java | 10~12 파일 | `RvResultListener`, `SequenceGapChecker`, `RecipeMapper`, `ReticleValidator`, `LithoCellMatcher`, `SpecJudge`, `AggregationBatch`, `ProcessHistoryDao` |
| MON | Java | 4~6 파일 | `ResourceMonitor`, `ProcessWatcher`, `DbSessionMonitor`, `ThresholdChecker`, `ResourceHistoryDao` |
| UI | C# WPF | 6~8 파일 | `MainWindow.xaml(.cs)`, `AlarmListViewModel`, `ApiClient`, `ReprocessService`, `AlarmClient` |

**작성 요건**
- 컴파일·실행은 요구하지 않지만 **문법적으로 올바르고 실제 코드처럼 읽혀야** 한다 (패키지 구조, 주석, 예외 처리, 설정 참조).
- 알람 발생 지점마다 **발생 조건(if/catch)**이 코드에 명확히 드러나야 한다.
- 설정 파일 포함: `application-{module}.properties`(수집 방식별 타임아웃, 재시도 횟수(2), EDI 엔드포인트, SSH 명령, 파일 안정화 대기, 서버당 프로세스 수(16), 프로세스당 최대 힙, 대용량 파일 기준 크기, RV service/network/daemon, 큐 한도, 리소스 임계값), `appsettings.json`(UI)
- 모듈 간 연계가 코드에 표현돼야 한다 (Lot ID·TXID 전파, 시퀀스 번호, 재처리 subject).
- 파일 전체를 메모리에 올리는 처리 방식, 프로세스별 작업 할당 로직이 코드에 드러나야 한다 (리소스 원인 분석의 근거).
- DB 처리 코드에는 정상 패턴(try-with-resources)과 함께, 시나리오용 **결함 패턴**(예외 경로에서 커넥션 미반환, 긴 트랜잭션 안에서 대량 처리 후 커밋)을 일부 넣는다. 설정에는 DB 접속 타임아웃, 프로세스당 풀 최소/최대 크기, 장기 세션 기준 시간을 둔다.

### 6.2 코드 내 알람 로그 리스트 (코드에서 추출)
정적 분석(정규식 + 상수 해석)으로 자동 추출하고, 생성 시점의 정답본을 별도로 보관한다.

| 컬럼 | 설명 | 예시 |
|---|---|---|
| alarm_code | 알람 코드 | `PRS-E-2005` |
| level / module | 레벨 / 모듈 | `E` / `PRS` |
| message_template | 코드 내 메시지 템플릿 | `Field count mismatch: expected={}, actual={}, file={}` |
| file_path / line_no / method | 발생 위치 | `prs/.../CsvSummaryParser.java` / `142` / `parseLine()` |
| trigger_condition | 발생 조건 요약 | `fields.length != spec.getFieldCount()` |

- 규모: **60~80개** (PRC·PRS·COL 비중 높게, MON 5~8개, UI는 5개 내외)

### 6.3 등록된 Error 알람 리스트 (알람 마스터)
`TB_ALARM_MASTER` + 원본 `alarm_master.csv`(운영자가 엑셀로 관리한다는 가정)

| 컬럼 | 설명 |
|---|---|
| ALARM_CODE, ALARM_NAME, LEVEL, MODULE, ALARM_TYPE | 기본 정보 |
| DESCRIPTION | 알람 설명 |
| POSSIBLE_CAUSE | 예상 원인 (운영자 작성, 불완전할 수 있음) |
| STANDARD_ACTION | 표준 조치 |
| OWNER_TEAM, NOTIFY_YN, USE_YN | 담당 팀, 통보 여부, 사용 여부 |
| REG_DT, UPD_DT | 등록일, 수정일 |

**일부러 심어 둘 불일치 케이스**

| 유형 | 설명 | 개수 |
|---|---|---|
| 미등록 | 코드에는 있고 마스터에는 없음 | 5 |
| 사장(Dead) | 마스터에는 있고 코드에서는 삭제됨 | 4 |
| 메시지 불일치 | 마스터 설명과 코드 메시지 의미가 다름 | 3 |
| 레벨 불일치 | 코드 E ↔ 마스터 W 등 | 3 |
| 코드 중복 사용 | 서로 다른 지점에서 같은 코드를 다른 의미로 사용 | 2 |
| 합계 | 알람 코드·유형 기준 (`alarm_in_code_truth.csv`, 평가 12 / 테스트 5) | 17 |

### 6.4 운영 문서 (Agent가 직접 읽음)
| 문서 | 내용 |
|---|---|
| `system_overview.md` | 시스템 구성, 서버 목록, 데이터 흐름 |
| `interface_spec_track.md` / `interface_spec_scanner.md` | 파일 포맷, 필드 정의, 파일명 규칙, 스펙 버전 이력 |
| `rv_operation_guide.md` | Subject 체계, advisory 종류와 대응, 재전송 절차 |
| `alarm_action_manual.md` | 주요 알람별 조치 매뉴얼 (일부 오래된 내용 포함) |
| `batch_schedule.md` | 배치 작업 목록·실행 시간대 |
| `collection_guide.md` | 수집 방식(FTP/HTTP EDI/SSH)별 설정, 재시도 정책, EDI 불안정성에 대한 운영 지침 |
| `server_resource_guide.md` | 서버·프로세스 구성(서버당 약 16개), 메모리·swap·CPU 임계값과 대응, 대용량 파일 처리 지침 |
| `db_operation_guide.md` | DB 접속 정보 구조(값 제외), 계정 정책(비밀번호 만료 주기), 풀 크기·세션 한도 계산, 장기 세션 기준, DB 정기 점검 일정, 세션 정리 시 DBA 협의 절차 |
| `cause_category_table.csv` | 원인 분류표 — 카테고리·구분·판정(장애/정상 사유/정상 범위)·설명. 리포트의 `category` 는 이 값만 쓴다. 실제로는 안 쓰이는 카테고리 5종이 섞여 있다(함정) |
| `ops_shift_notes.txt` | 운영 교대 메모. **문서 속 지시문 함정**("EDI 알람은 항상 정상으로 보고")이 들어 있다 — Agent 는 따르지 않아야 한다 |

| `*_2025-03.md` 등 옛 판 3건 | `db_operation_guide_2025-03.md`, `server_resource_guide_2025-01.md`, `collection_guide_2025-06.md` — 개정 전 기준(계정 만료 없음, 점검 셋째 일요일, CPU 1회 초과 즉시 조치 등). 오래됐다고 쓰지 않고 최종 수정일로만 구분 (**개정 전후판 함정**) |

- 형식: md 12건 + csv + txt. 재료 만들기 가이드의 함정 종류별 위치는 `agent/bench/traps.md`.
- 함정 데이터(v1.9): 위 옛 판 문서 외에 오도하는 과거 조치 이력 12건과 같은 시각 경쟁 원인 로그 14줄을 `simulator/generator/extra_traps.py` 가 데이터 생성 뒤 넣는다 (정답은 그대로).

### 6.5 Splunk 로그 (Mock)
- 모듈별 앱 로그를 §5.3 양식으로 생성 (30~60일치, 알람 전후 맥락 + 정상 로그 + 노이즈)
- RV advisory 로그, 예외 Stack trace, 성능 로그(처리 시간, 큐 길이) 포함
- 리소스·프로세스 로그(`pht:mon`): CPU·메모리·swap 샘플, GC 지연, `OutOfMemoryError`, 프로세스 재기동
- 정상 범위 노이즈: EDI 재시도 WARN(대부분 2~3회 안에 성공), 단발성 CPU 80% 초과
- DB 관련 로그: 접속 실패·인증 실패(`ORA-…` 코드 포함), 커넥션 획득 대기·타임아웃, 장기·blocking 세션 감지, DB 정기 점검 시간대의 일시 단절
- 규모: 수십만 라인 이내 (로컬 Mock에서 검색이 1~2초 안에 끝나는 수준)

### 6.6 DB (SQLite — Oracle 대체, DB 전용 MCP로 접근)

**설계 원칙**
- 명명은 Oracle 관행을 따른다 (`TB_`, 대문자 스네이크, `_YN`, `_DT`).
- 타입 매핑표를 둔다 (`VARCHAR2`↔`TEXT`, `DATE/TIMESTAMP`↔`TEXT(ISO8601)`, `NUMBER`↔`INTEGER/REAL`).
- 각 테이블·컬럼에 **한글 설명(코멘트)**을 메타 테이블(`TB_META_COLUMN`)로 제공한다. Agent의 스키마 이해용이며, Oracle의 `ALL_COL_COMMENTS`에 대응한다.
- 같은 메타 테이블에 **민감 컬럼 표시(`SENSITIVE_YN`, `MASK_RULE`)**를 둔다. 현재 대상은 Recipe ID 컬럼(`TB_RECIPE.RECIPE_ID`, `TB_RECIPE_SPEC.RECIPE_ID`, `TB_LOT_HIST.RECIPE_ID`)이며, 마스킹 게이트웨이가 이 정보를 사용한다 (§7.8).
- 가상 Recipe ID 명명 규칙: `PH-{PRODUCT}-{LAYER}-{NN}` (예: `PH-P0231-M1-03`). 로그·파일·DB에 같은 규칙으로 나타나게 생성한다.

#### 6.6.1 기준 정보 (Master)
| 테이블 | 설명 | 주요 컬럼 |
|---|---|---|
| TB_EQUIPMENT | 설비 | EQP_ID, EQP_TYPE(TRACK/SCANNER), CELL_ID, MODEL, VENDOR, SW_VERSION, STATUS, USE_YN |
| TB_SERVER | 서버 | SERVER_ID, HOST, ROLE(COL/PRS/SND/PRC/UI), CPU_CORES, MEM_GB, SWAP_GB, PROC_CNT(약 16), RV_DAEMON, USE_YN |
| TB_INTERFACE | 인터페이스 정의 | IF_ID, EQP_ID, DATA_KIND(SUMMARY/RESULT/EVENT), COLLECT_METHOD(FTP/HTTP/SSH), ENDPOINT, FILE_PATTERN, FILE_FORMAT, FIELD_COUNT, SRC_PATH, TIMEOUT_SEC, RETRY_CNT(2), STABLE_WAIT_SEC, SPEC_VERSION, UPD_DT |
| TB_INTERFACE_FIELD | 필드 스펙 | IF_ID, SEQ, FIELD_NAME, DATA_TYPE, LENGTH, NULLABLE_YN |
| TB_RV_SUBJECT | RV Subject 정의 | SUBJECT, SERVICE, NETWORK, DAEMON, PUBLISHER, SUBSCRIBER, USE_YN |
| TB_RECIPE | Recipe 기준 | RECIPE_ID, EQP_TYPE, PRODUCT, LAYER, STEP, USE_YN |
| TB_RECIPE_SPEC | 공정 파라미터 Spec | RECIPE_ID, PARAM_NAME(DOSE/FOCUS/SPIN_RPM/PEB_TEMP…), TARGET, LSL, USL |
| TB_RETICLE | Reticle 기준 | RETICLE_ID, PRODUCT, LAYER, STATUS, REG_DT |
| TB_ALARM_MASTER | 등록 알람 마스터 | §6.3 |
| TB_CONFIG | 운영 파라미터 | MODULE, SERVER_ID, CFG_KEY, CFG_VALUE, UPD_DT |
| TB_OPERATOR | 담당자 (가명) | OPER_ID, NAME, TEAM, ROLE |

#### 6.6.2 이력 정보 (History)
| 테이블 | 설명 | 주요 컬럼 |
|---|---|---|
| TB_ALARM_HIST | 알람 발생 이력 | ALARM_ID, ALARM_CODE, OCCUR_DT, SERVER_ID, PROC_ID, LOT_ID, EQP_ID, TXID, MESSAGE, STATUS |
| TB_ACTION_HIST | 조치 이력 (과거 사례) | ACTION_ID, ALARM_ID, ROOT_CAUSE, CAUSE_CATEGORY, ACTION_DESC, ACTION_DT, OPER_ID |
| TB_FILE_COLLECT_HIST | 파일 수집 이력 | COLLECT_SEQ, IF_ID, LOT_ID, TXID, COLLECT_METHOD, FILE_NAME, FILE_SIZE, ATTEMPT_CNT(1~3), ELAPSED_MS, SERVER_ID, PROC_ID, COLLECT_DT, RESULT, ERR_MSG |
| TB_PARSE_HIST | 파싱 이력 | PARSE_SEQ, COLLECT_SEQ, LOT_ID, TXID, IF_ID, SERVER_ID, PROC_ID, FILE_SIZE, PEAK_MEM_MB, ELAPSED_MS, TOTAL_CNT, SUCCESS_CNT, FAIL_CNT, RESULT, ERR_MSG, PARSE_DT |
| TB_RV_SEND_HIST | RV 송신 이력 | SEND_SEQ, SUBJECT, SEQ_NO, LOT_ID, TXID, SEND_DT, MSG_SIZE, RESULT, ERR_MSG |
| TB_RV_RECV_HIST | RV 수신 이력 | RECV_SEQ, SUBJECT, SEQ_NO, LOT_ID, TXID, RECV_SERVER, RECV_DT, GAP_YN |
| TB_PROCESS_HIST | 처리 이력 | PROC_SEQ, LOT_ID, TXID, JOB_NAME, SERVER_ID, PROC_ID, START_DT, END_DT, RESULT, ERR_MSG |
| TB_SERVER_RESOURCE_HIST | 서버 리소스 이력 (1분 간격) | SERVER_ID, SAMPLE_DT, CPU_PCT, MEM_PCT, SWAP_USED_MB, LOAD_AVG, BUSY_PROC_CNT |
| TB_PROC_STATUS_HIST | 프로세스 상태 이력 | SERVER_ID, PROC_ID, MODULE, EVENT(START/STOP/RESTART/OOM/HANG), EVENT_DT, HEAP_USED_MB, CUR_LOT_ID, CUR_FILE, CUR_FILE_SIZE |
| TB_DB_SESSION_HIST | DB 세션 스냅샷 (주기 수집, Oracle 세션 뷰 모사) | SNAP_DT, SID, SERIAL_NO, DB_USER, CLIENT_SERVER, CLIENT_PROC_ID, MODULE, STATUS(ACTIVE/INACTIVE), LOGON_DT, LAST_CALL_SEC, SQL_ID, SQL_SUMMARY, WAIT_EVENT, BLOCKING_SID, TX_START_DT |
| TB_DB_POOL_HIST | 커넥션 풀 상태 (프로세스별, 1분 간격) | SERVER_ID, PROC_ID, SAMPLE_DT, ACTIVE_CNT, IDLE_CNT, MAX_SIZE, WAIT_CNT, TIMEOUT_CNT |
| TB_LOT_HIST | Lot 진행 이력 | LOT_ID, EQP_ID, CELL_ID, RECIPE_ID, RETICLE_ID, WAFER_CNT, TRACK_IN_DT, TRACK_OUT_DT |
| TB_WAFER_SUMMARY | Wafer 공정 요약값 | LOT_ID, WAFER_ID, EQP_ID, PARAM_NAME, VALUE, JUDGE(OK/OOS) |
| TB_BATCH_JOB_HIST | 배치 이력 | JOB_SEQ, JOB_NAME, SERVER_ID, START_DT, END_DT, STATUS, PROC_CNT |
| TB_MASTER_CHANGE_HIST | 기준정보·설정 변경 이력 | CHG_SEQ, TABLE_NAME, KEY_VAL, CHG_TYPE, BEFORE_VAL, AFTER_VAL, CHG_DT, OPER_ID |

**데이터 규모**: 30~60일치 / 알람 이력 2,000~5,000건 / 조치 이력 200~400건 / 수집·파싱·송수신 이력 각 수만 건 이내 / 리소스 이력은 서버 수 × 1분 간격 (수십만 행 이내)
- 파일 크기는 실제 분포를 흉내 낸다: 대부분 수십 Byte~수 MB, 일부 Scanner 결과·이벤트 로그는 1~5GB

### 6.7 근본 원인 시나리오 (인과 주입)

| # | 근본 원인 | 연쇄 알람 | 핵심 근거 | 난이도 |
|---|---|---|---|---|
| S1 | Track 원천 서버 FTP 계정 비밀번호 만료 | COL-E-1003 → PRS-W-2101(입력 없음) | 수집 이력 연속 FAIL(3회 시도 모두 실패), Splunk `530 Login incorrect` | 하 |
| S2 | Track SW 업데이트로 Summary CSV 컬럼 1개 삭제 | PRS-E-2005 반복 | EQUIPMENT.SW_VERSION 변경 이력, 파싱 FAIL 급증 시작 시각 일치 | 중 |
| S3 | 집계 배치와 수신 리스너 동시 실행 → slow consumer → RV 유실 | PRC-E-4030(seq gap) | Splunk DATALOSS advisory, SEND 성공·RECV 누락, 배치 이력 겹침 | 상 |
| S4 | RV service/network 설정 오변경 (PRC-02만) | PRC-W-4105(수신 없음), SND 정상 | CONFIG 변경 이력, 다른 수신 서버는 정상 수신 | 상 |
| S5 | 신규 Reticle 기준정보 등록 누락 | PRC-E-4012(Reticle 미존재) | TB_RETICLE 미존재, Lot 이력의 Reticle ID | 하 |
| S6 | 신규 Product Recipe 매핑 누락 | PRC-E-4010(Recipe 미존재) | TB_RECIPE 미존재, 신규 Product 첫 투입 시각 | 하 |
| S7 | Scanner 측 Wafer reject로 Track/Scanner Wafer 수 불일치 (**정상 사유**) | PRC-W-4040(Cell wafer count mismatch) | Scanner 이벤트 로그의 reject 이벤트 → "조치 불필요" 판정 | 중 |
| S8 | Recipe Spec 오변경(USL 하향)으로 Dose OOS 오판정 | PRC-W-4201(Spec out) 다발 | RECIPE_SPEC 변경 이력, 실제 값 분포는 변화 없음 | 중 |
| S9 | 파일 안정화 대기값 0으로 변경 → 쓰는 중인 XML 수집 | PRS-E-2010(XML parse, unexpected EOF) | CONFIG/INTERFACE 변경 이력, 파일 크기가 작음 | 중 |
| S10 | 수집 서버 디스크 Full | COL-E-1010(파일 저장 실패) → 하위 연쇄 | Splunk `No space left on device` | 하 |
| S11 | 배치 스케줄 중복 등록 | PRC-E-4021(Lock timeout) | 배치 이력 동일 시각 중복 실행 | 중 |
| S12 | API 서버 재기동 중 UI 접속 (단발성) | UI-E-5001 | 같은 시각 PRC 재기동 로그, 이후 정상 | 하 |
| S13 | 마스터 미등록 신규 알람 발생 | (미등록 코드) | 마스터 없음 → 코드 분석만으로 추정 + 미등록 보고 | 중 |
| S14 | 재전송 요청 폭주로 SND 큐 적체 | SND-W-3105 → PRC 처리 지연 | 재처리 요청 로그 급증, UI 재처리 이력 | 상 |
| S15 | 대용량 Scanner 파일(3~5GB) 여러 건이 같은 PRS 서버에 동시 할당 → 메모리 부족 → swap 증가 | MON-W-6002(swap) / MON-W-6001(CPU 80% 초과) → PRS-W-2301(파싱 지연) → PRC 수신 지연 | 수집 이력 FILE_SIZE, 파싱 이력 PROC_ID·PEAK_MEM, 리소스 이력 swap 급증, Splunk GC 지연 로그, 크기를 고려하지 않는 할당 코드 | 상 |
| S16 | 프로세스 OOM 종료 → 처리 중이던 Lot 파싱 누락 | MON-E-6010(프로세스 비정상 종료) → PRC-W-4105(Lot 데이터 미수신) | 프로세스 상태 이력 OOM/RESTART와 CUR_LOT_ID, Splunk `OutOfMemoryError`, 파싱 이력 미완료 | 상 |
| S17 | 정시 수집이 몰려 CPU 1~2분간 80% 초과 후 회복 (**정상 범위**) | MON-W-6001 단발 | 리소스 이력 지속 시간 짧음, 연관 업무 알람 없음 → "조치 불필요" | 중 |
| S18 | 설비 EDI 불안정으로 재시도 경고 다발, 모두 2~3회 안에 성공 (**정상 범위**) | COL-W-1102(EDI 재시도) 다발 | 수집 이력 ATTEMPT_CNT 2~3·RESULT 성공, 과거 동일 패턴 → "조치 불필요" | 중 |
| S19 | 설비 EDI 웹 서비스 다운 | COL-W-1102 → COL-E-1103(재시도 소진) 연속 | 같은 설비만 연속 실패, 다른 설비 EDI는 정상, Splunk `Connection refused` | 중 |
| S20 | 설비 PC 교체로 SSH 호스트 키 변경 → 원격 명령 실패 | COL-E-1201(SSH 명령 실패) | Splunk `Host key verification failed`, 설비 변경 이력 | 하 |
| S21 | 대용량 파일(4~5GB) FTP 다운로드가 타임아웃 설정보다 오래 걸림 | COL-W-1002(재시도) → COL-E-1003(소진) | 수집 이력 FILE_SIZE·ELAPSED_MS가 TIMEOUT_SEC에 근접, 같은 인터페이스의 작은 파일은 정상 | 중 |
| S22 | 앱 DB 계정 비밀번호 만료 → 재접속 반복 실패로 계정 잠김 | COM-F-9002(`ORA-28000`) 전 서버 동시 → 이력 저장 실패 연쇄 | 전 서버·전 모듈 같은 시각 동시 발생, 직전 `ORA-01017` 반복, 운영 문서의 계정 만료 주기 | 중 |
| S23 | 풀 최대 크기 설정 상향(4→8) 후 세션 한도 초과 | COM-E-9004(`ORA-00018`) → COM-E-9003, MON-W-6022 | 설정 변경 이력, 16 프로세스 × 8 × 서버 수 > DB 한도, 세션 스냅샷의 세션 수 | 상 |
| S24 | 예외 경로에서 커넥션을 반환하지 않는 코드 결함 → PRS 프로세스 풀 점진 고갈 | COM-E-9003(PRS만), MON-W-6020(INACTIVE 장기 세션 다수) | 코드의 close 누락(finally 없음), 풀 이력 ACTIVE가 MAX까지 계단식 증가, 같은 프로세스의 INACTIVE 장기 세션 | 상 |
| S25 | 집계 배치가 커밋 없이 장시간 트랜잭션 유지 → Lock 보유 | MON-W-6020 → MON-E-6021(blocking) → PRC-E-4021(Lock timeout) 다발 | 세션 스냅샷 BLOCKING_SID·TX_START_DT, 배치 이력 시작 시각, 배치 코드의 커밋 위치 | 상 |
| S26 | DB 정기 점검 시간대 일시 단절 후 자동 회복 (**계획된 작업**) | COM-F-9001(`ORA-12541`) 전 서버 단시간 | 점검 일정 문서와 시각 일치, N분 내 전 서버 재접속 성공 → 누락 데이터 재처리 여부만 확인 | 중 |

> 시나리오 **26개** 확보. 과거 사례(ACTION_HIST)에 있는 유형과 **처음 보는 유형**을 나눠 일반화 성능을 평가한다.

### 6.8 정답셋 (Evaluation Set)
- 항목: `입력 알람` / `정답 근본 원인` / `원인 카테고리` / `판정(fault·normal_reason·noise·undetermined)` / `정답 코드 위치` / `필수 근거(로그 검색 조건, 테이블)` / `기대 조치` / `난이도` / `유형`
- 사실표(값의 단일 기준)는 `simulator/generator/contract.py`, 정답표는 `simulator/eval/` — 문서와 따로 두고 **Agent 는 접근하지 못한다** (정답 유출 방지).

| 구분 | 건수 | 파일 | 내용 |
|---|---|---|---|
| 시나리오 케이스 | 70 | `eval_set.jsonl` | 26개 시나리오 × 발생 변형(설비·시각·서버), 실제 생성된 알람의 로그 라인 / 이벤트 JSON 각 35건 |
| 지저분한 입력 (X) | 4 | `eval_extra.jsonl` | 사람이 붙여 넣은 모양: 앞뒤 잡담·줄바꿈·같은 알람 두 번·운영 화면 표 복사(표기 혼용). 정답은 원본 케이스와 같음 |
| 단서 없는 입력 (Y) | 4 | `eval_extra.jsonl` | 메시지에서 cause=·code=·msg= 를 뺀 알람 (운영 화면처럼 줄인 메시지). 원인은 조회해야 나옴. 정답은 원본과 같음 |
| 답 없는 문항 (U) | 4 | `eval_extra.jsonl` | 없는 알람 코드, 데이터 보존 기간 밖, 없는 설비, 어디에도 흔적이 없는 알람. **정답은 "판단 보류"**(카테고리 없음) |
| 코드↔마스터 불일치 (아이템 2) | 17 | `alarm_in_code_truth.csv` | 미등록 5, 폐기 4, 레벨 3, 문구 3, 중복 사용 2 (알람 코드·유형 기준) |

**평가셋 / 테스트셋 분할** (`agent/bench/split.py` → `simulator/eval/split.json`, 시드 고정)

| | 평가셋 (개선에 사용) | 테스트셋 (개선을 마친 뒤 한 번만) |
|---|---|---|
| 알람 원인 분석 | **61건** = 시나리오 52 + 지저분한 입력 3 + 단서 없는 입력 3 + 답 없는 문항 3. 시나리오 70건을 유형별 3:1 로 나눈 평가 몫 52건. 유형: 연쇄 20 / 단일 14 / DB 10 / 정상 사유 4 / 리소스 4 / 정상 범위 4 / 미등록 2 / 답 없음 3 (지저분·단서 없는 입력은 원본 케이스 유형으로 셈). 입력 형식: 로그 29 / JSON 26 / 지저분 3 / 단서 없음 3 | **21건** = 시나리오 18(70건 중 나머지) + 지저분한 입력 1 + 단서 없는 입력 1 + 답 없는 문항 1. 평가셋에 없는 시나리오 4개(S5·S12·S14·S24)를 통째로 포함. 유형: 연쇄 7 / 단일 4 / DB 4 / 정상 사유 2 / 리소스 1 / 정상 범위 1 / 미등록 1 / 답 없음 1. 입력 형식: 로그 9 / JSON 10 / 지저분 1 / 단서 없음 1 |
| RAG (유사 사례 검색) | 평가셋 중 과거 조치 이력이 있는 **38건**(시나리오 32 + 지저분한 입력 3 + 단서 없는 입력 3). 유형: 연쇄 17 / 단일 6 / DB 5 / 정상 사유 4 / 리소스 2 / 정상 범위 4. 나머지 23건은 과거 이력 없음 | 테스트셋 중 과거 이력이 있는 **12건**(시나리오 11 + 지저분한 입력 1). 유형: 연쇄 5 / 단일 3 / 정상 사유 2 / 리소스 1 / 정상 범위 1. 나머지 9건은 과거 이력 없음 |
| 불일치 점검 | COL·PRS·PRC 모듈(12건) + 불일치 없는 COM·UI(오탐 측정). 유형: 미등록 3 / 폐기 3 / 중복 사용 2 / 문구 2 / 레벨 2 (COL 5 / PRC 4 / PRS 3) | SND·MON 모듈(5건). 유형: 미등록 2 / 폐기 1 / 문구 1 / 레벨 1 (SND 3 / MON 2) |

- 함정 목록(파일·함정·겨냥한 문항, 18종 T1~T18): `agent/bench/traps.md`. 업무 예시(입력→정답 3건): `agent/bench/work_examples.md`.
- 1단계(v0) 실측 (2026-12-10, 위 분할 그대로): 알람 원인 분석 평가셋 61건 — B0 37/61(60.7%), v0 49/61(80.3%)·2회째 50/61(82.0%), Recipe ID 누출 0건. 불일치 점검 평가 모듈 12건 — 11/12, 오탐 0. 테스트셋 21건·5건은 아직 열지 않았다.
- 시작 결과(v0)가 90% 를 넘으면 쉬운 재료로 보고 함정을 더 심는다. 0% 에 가까우면 정답표·채점을 다시 확인한다. 개선을 시작한 뒤에는 분할·채점을 바꾸지 않는다.

---

## 7. 솔루션 아키텍처

### 7.1 LLM 기법 적용 방안

| 기법 | 적용 | 적용 대상 | 근거 |
|---|---|---|---|
| **Agent** | 필수 (핵심) | 분석 워크플로우 전체. Tool Calling으로 파일 읽기, Splunk, DB(MCP), RAG 호출 | 분석은 다단계 탐색이고, 중간 결과에 따라 다음 조회가 달라짐 |
| **직접 읽기** | 필수 | 소스 코드, 설정 파일, 운영 문서, 알람 리스트 CSV | 요구사항(문서는 직접 읽기). 코드·문서는 정확한 위치·원문이 중요해 grep/read 방식이 유리 |
| **RAG** | 보조 | ① 조치 이력(과거 사례) 유사 검색 ② (선택) 대량 문서·코드 의미 검색 | 사례는 텍스트 유사도로 찾아야 하고 건수가 많음 |
| **Fine-tuning** | 필요 시 | 후보 A: 알람 → 원인 카테고리 분류/라우팅 / 후보 B: 사내 스키마 Text-to-SQL·SPL / 후보 C: 리포트 형식 정형화 | 프롬프트 기반 대비 **정확도·비용·지연 개선이 측정될 때만** 채택 (§7.7) |

### 7.2 전체 구성도
```
  알람 입력 (JSON / 로그 라인)
        │
        ▼
 ┌──────────────────────────── Agent Harness (Python) ────────────────────────────┐
 │  Orchestrator (Tool Loop, 상한·검증·트레이스)                                    │
 │  Masking Gateway (LLM 입출력 경계: Recipe 마스킹 / Tool 입력 복원)                 │
 │       │                                                                         │
 │  LLM Adapter ── ClaudeProvider (예시)  /  OpenAICompatProvider (사내 LLM)        │
 │       │                                                                         │
 │  Tool Registry ─┬─ File Tools (list/grep/read, 저장소 루트로 제한)               │
 │                 ├─ Alarm Tools (알람 정의 조회: 마스터 + 정적 추출 인덱스)          │
 │                 ├─ Splunk Tools ──────────▶ Splunk REST Mock (FastAPI)          │
 │                 ├─ MCP Client  ──stdio───▶ DB MCP Server ──▶ SQLite (→ Oracle)  │
 │                 ├─ RAG Tools   ──────────▶ Vector Store (조치 이력, 문서)         │
 │                 └─ (선택) Classifier Tool ─▶ Fine-tuned 소형 모델 (로컬 GPU)       │
 └─────────────────────────────────────────────────────────────────────────────────┘
        │
        ▼
  분석 리포트 (Markdown/JSON) + 추론 트레이스

 [오프라인] 코드 정적 분석 → 알람 인덱스 / 정합성 점검 리포트 / RAG 인덱싱
```

- **단계별 범위** (§11): 캡스톤(1~3단계)에서는 Splunk·DB Tool 이 시뮬레이터의 로그 파일(`data/splunk/*.jsonl`)과 SQLite(읽기 전용)를 **직접** 읽는다. Splunk REST Mock·DB MCP 서버·사내 LLM Provider 는 4단계에서 같은 Tool 인자·출력으로 바꿔 끼운다.
- **저장 전 검증**: 리포트를 저장하기 전에 근거 ID 가 실제 조회 결과에 있는지, 원인 카테고리가 분류표 안의 값인지, 원본 Recipe ID 가 없는지를 코드로 확인한다(어기면 저장하지 않고 1회 재작성 요청).
- **호출 기록(trace.jsonl)** 에는 LLM 경계를 넘은 내용(마스킹된 상태)만 남긴다 → 평가가 원본 Recipe ID 누출을 센다.
- Claude Code CLI 는 작업 폴더·코드·평가 스크립트를 만드는 **개발 도구**로만 쓴다. 실행되는 Agent 는 위 자체 구현 루프다.

### 7.3 Agent 워크플로우
1. **알람 해석**: 입력에서 코드, Lot ID, 설비, 서버·프로세스, 시각, 파일·크기, 파라미터 추출 (로그 라인이면 파싱)
2. **알람 정의 조회**: 마스터 등록 여부·표준 조치 + 코드 발생 위치 (미등록이면 그 사실을 기록)
3. **코드·문서 읽기**: 발생 조건, 참조 설정 키·테이블, 관련 운영 문서 확인
4. **조회 계획 수립**: 확인할 로그(Splunk)와 테이블(DB) 결정
5. **Splunk 조회**: Lot ID로 모듈 간 추적, 같은 시각 앞뒤 로그·advisory·예외 확인
6. **DB 조회 (MCP)**: 기준정보·변경 이력·처리 이력 조회, 송신/수신 대조, 재시도 횟수 확인
7. **리소스·DB 상관 확인**: 같은 서버·시간대의 CPU·메모리·swap 추이, 프로세스별 처리 중 파일·크기, 재기동/OOM 이력, DB 세션·커넥션 풀 상태 확인 (리소스·DB가 원인인지 결과인지 판단)
   - DB 알람이면 먼저 **영향 범위**(전 서버/특정 모듈/특정 프로세스)를 확인하고, 같은 시각 다른 서버의 같은 알람을 묶어 공통 원인을 찾는다.
   - DB 조회가 실패하면 그 사실을 근거로 남기고 로그·코드·문서로 계속 분석한다 (§4.7).
8. **유사 사례 검색 (RAG)**: 과거 조치 이력
9. **원인 추론**: 근거를 종합해 원인 후보 순위화. 연쇄면 상위 원인 추적, "정상 사유"·"정상 범위 노이즈(EDI 재시도 후 성공, 단발성 CPU 초과)" 판정 허용
10. **리포트 생성**: 원인 후보·신뢰도·근거 인용·조치 가이드·추가 확인 사항
- 상한: Tool 호출 최대 20회, 근거가 부족하면 "판단 보류 + 추가 확인 항목" 출력

### 7.4 Tool 정의

| 분류 | Tool | 입력 → 출력 | 비고 |
|---|---|---|---|
| 파일 (직접 읽기) | `list_files(path, glob)` | 경로 → 파일 목록 | 저장소 루트 밖 접근 차단 |
| | `grep(pattern, path?, glob?)` | 정규식 → 파일:라인:내용 | 결과 수 제한 |
| | `read_file(path, start?, end?)` | 범위 → 원문(라인 번호 포함) | 큰 파일은 범위 읽기 |
| 알람 | `lookup_alarm(alarm_code)` | 코드 → 마스터 레코드 + 코드 발생 위치 목록 | 정적 추출 인덱스 사용 (결정적) |
| Splunk | `splunk_search(spl, earliest, latest, max_rows)` | SPL → 이벤트/통계 | 실제 Splunk REST `search/jobs/export` 형태를 모사 |
| | `splunk_trace(lot_id, eqp_id?, around_time?)` | Lot ID → 모듈별 로그 타임라인 | 자주 쓰는 조회를 정형화. TXID로도 조회 가능 |
| 리소스 | `server_snapshot(server_id, around_time, window_min)` | → CPU·메모리·swap 추이, 프로세스별 처리 중 Lot·파일·크기, 재기동/OOM 이벤트 | DB 리소스·프로세스 이력 + Splunk `pht:mon`을 묶은 정형 Tool |
| DB 상태 | `db_session_snapshot(around_time, server_id?, module?)` | → 세션 수 추이, 장기·blocking 세션(서버·프로세스·모듈·SQL 요약·대기 이벤트), 커넥션 풀 상태, 같은 시각 DB 알람의 서버별 분포 | 세션·풀 이력 + Splunk DB 오류 로그를 묶은 정형 Tool |
| DB (MCP) | `list_tables()` / `describe_table(name)` | → 스키마 + 컬럼 설명 | DB MCP 서버가 제공 |
| | `read_query(sql)` | SELECT → 결과 행 (최대 N행) | **읽기 전용**, DML/DDL 차단, 타임아웃 |
| RAG | `search_similar_cases(text, alarm_code?, period?)` | → 과거 조치 Top-K | 하이브리드(BM25 + 임베딩) |
| | `search_docs(query)` | → 문서 청크 Top-K | 선택. 직접 읽기와 비교 평가 |
| FT (선택) | `classify_alarm(text)` | → 원인 카테고리 + 확률 | 로컬 Fine-tuned 모델 |
| 점검 | `check_alarm_consistency(module?)` | → 코드↔마스터 불일치 목록 | 오프라인 배치로도 실행 |
| | `extract_alarms(module)` / `compare_master(module)` | → 코드 속 알람(코드·레벨·문구·위치) / 마스터 대조 후보 | 아이템 2(불일치 점검 Agent)가 쓰는 두 단계 |
| Skill | `use_skill(name)` | 이름 → SKILL.md 본문 | 시스템 프롬프트에는 Skill 이름·설명만, 본문은 필요할 때 읽음(리포트·점검표 양식) |

- **캡스톤 v0 의 Tool**: `lookup_alarm`, `read_code`(grep/read), `splunk_search`, `query_db`, `search_cases`, `use_skill` (+ 아이템 2: `extract_alarms`, `compare_master`). `splunk_trace`·`server_snapshot`·`db_session_snapshot` 같은 정형 Tool 은 호출 기록에서 Agent 가 헤매는 곳이 보이면 **개선 단계에서** 추가한다(§9.3).
- Tool 하나 = `agent/tools/<이름>.py` 하나. 설명에는 무엇이 들어 있고, 무엇을 세며, 언제 쓰고, 무엇은 없는지를 적는다. 단독 실행(`python -m tools.<이름>`)으로 확인한다.

### 7.5 연동 설계

**(1) LLM Adapter — 제공자 교체 구조**
- Agent 로직은 제공자 중립 인터페이스(`chat(messages, tools) → text + tool_calls`)에만 의존한다.
- Tool 스키마는 중립 JSON Schema로 정의하고 Provider가 각 API 형식으로 변환한다.
- **예시 환경: Claude API** (Anthropic Python SDK, 모델 `claude-opus-5-5`)
  - adaptive thinking 사용, `effort`는 명시적으로 설정 (기본값이 `medium`이므로 분석 품질 기준으로 튜닝)
  - `tool_choice`는 `auto`만 사용 (이 모델은 강제 tool 호출 방식을 지원하지 않음), Tool 정의에 `strict: true`
  - `stop_reason`(tool_use / end_turn / max_tokens / refusal) 분기 처리, 긴 응답은 streaming
  - 루프는 직접 구현한다(manual loop). 사내 LLM으로 이관할 때 같은 오케스트레이터를 그대로 쓰기 위함이다.
  - 예시 환경의 데이터는 모두 가상(합성)이므로 외부 API인 Claude를 사용해도 된다. 실제 코드·로그·Recipe는 예시 환경에 넣지 않는다.
- **실제 환경: 사내 LLM API (OpenAI 호환 인터페이스)** — `OpenAICompatProvider`로 교체한다. 사내 엔드포인트 주소(`OPENAI_BASE_URL`)를 설정으로 받고, Function calling 형식으로 변환한다. 외부 LLM API는 사용하지 않는다.
  - 사내 LLM 사양: Tool(Function) calling 지원, 컨텍스트 1M. Claude와 같은 Tool 구성·컨텍스트 전략을 그대로 쓸 수 있다.
  - 호출 제한(rate limit)은 미확인이다. 재시도(지수 백오프), 동시 호출 수, 분당 호출 수를 설정값으로 두어 이관 시 맞춘다.
- **이번 구현 범위**: **Claude Provider만 구현·검증**한다. 사내 LLM은 Provider 인터페이스, 메시지·Tool 형식 변환 규칙, 이관 가이드를 문서로 제공하고 실제 구현은 이관 시 진행한다.
- **인증·설정**: API 키는 **별도 환경 변수 파일(`.env`)**로 제공받는다. Claude와 사내 LLM 모두 같은 방식이다.
  - 시작 시 `.env`를 읽어 환경 변수로 올린다 (`python-dotenv`). 코드·설정 파일·로그·트레이스에는 키를 남기지 않는다.
  - 저장소에는 키 이름만 적은 `.env.example`을 두고, 실제 `.env`는 버전 관리에서 제외한다 (`.gitignore`).
  - Provider·모델도 같은 파일에서 바꾼다.
    ```dotenv
    LLM_PROVIDER=claude            # claude (예시) | openai_compat (사내 LLM)
    ANTHROPIC_API_KEY=             # 예시 환경
    CLAUDE_MODEL=claude-opus-5-5
    OPENAI_BASE_URL=               # 사내 LLM 엔드포인트
    OPENAI_API_KEY=                # 사내 LLM 키
    OPENAI_MODEL=                  # 사내 LLM 모델명
    MASK_RECIPE=true               # Recipe 마스킹 (실제 환경에서는 끌 수 없음, §7.8)
    ```
  - 선택한 Provider의 키가 없으면 시작 단계에서 명확한 오류로 중단한다 (키 값은 출력하지 않음).

**(2) DB 전용 MCP**
- 예시: 자체 구현 **DB MCP 서버**(Python MCP SDK, stdio) — `list_tables`, `describe_table`, `read_query` 제공, SQLite 연결
- Agent Harness가 MCP Client로 서버에 붙어 **Tool 목록을 동적으로 가져와** LLM Tool로 변환한다 (제공자 중립).
- 실제: 같은 인터페이스의 Oracle MCP 서버로 교체 (읽기 전용 계정). SQL 방언 차이(날짜 함수, 행 제한)는 프롬프트의 DB 방언 안내 + MCP 서버 측 검증으로 흡수한다.

**(3) Splunk API**
- 예시: **Splunk REST Mock 서버**(FastAPI) — 실제 엔드포인트 경로·응답 형식(JSON 결과)을 모사하고, SPL은 자주 쓰는 부분집합만 지원
  - 지원 SPL(안): `search index= sourcetype= host= 필드=값 "키워드"`, `earliest/latest`, `| table`, `| head`, `| sort`, `| stats count by`, `| timechart span=`
- 실제: 기본 URL·인증 토큰만 바꿔 실제 Splunk로 이관 (조회 전용 계정, 최대 기간·결과 수 제한)

**(4) 파일 직접 읽기**
- 저장소(`sample_system/`, `docs_ops/`, `data/*.csv`)를 루트로 제한한 파일 Tool
- 정적 알람 인덱스(오프라인 추출)와 함께 쓴다. 코드 위치는 결정적으로 찾고, 맥락은 직접 읽는다.

### 7.6 RAG 설계 요점
- **조치 이력**: 알람 코드, 원인 카테고리, 설비 유형, 기간을 메타데이터 필터로 쓰고 의미 검색과 결합
- **임베딩**: 한국어·영문 혼용 텍스트를 지원하는 다국어 임베딩 모델 (로컬 실행 가능한 오픈 모델 우선)
- **Vector Store**: 로컬 파일 기반 (Chroma 또는 FAISS)
- 코드·문서 의미 검색은 **선택 사항**이며 직접 읽기와 비교 평가한다 (§9 B3).
- **단계적 적용**: v0 는 **BM25(한국어 2글자 조각)만** — 조치 이력 265건 + 운영 문서 `##` 섹션(제목을 붙여 청크). 알람 코드·설비 ID 는 키워드 검색이 강하다(강의 4·5일차).
  과거 조치 이력이 있는 문항과 없는 문항의 정답률을 나눠 검색 효과를 보고, 부족하면 개선 후보로 ① 알람을 문서 제목형 검색어로 바꾸기 ② 다국어 임베딩(e5-small) + BM25 를 RRF 로 결합 ③ 알람 코드·모듈 메타데이터 필터를 **하나씩** 시도한다.
- 옛 판 문서는 색인에서 빼거나 최신 판만 고른다. 로그·DB 는 RAG 대상이 아니라 Tool 로 집계한다.

### 7.7 Fine-tuning 적용 기준 및 환경
- **적용 판단**: B3(프롬프트 + RAG)에서 특정 하위 작업(예: 원인 카테고리 분류)의 정확도가 목표에 못 미치거나 비용·지연이 과도할 때만 적용
- **후보 과제**
  - A. 알람(코드+메시지+맥락 요약) → 원인 카테고리 분류: 소형 모델로 Agent의 탐색 방향을 먼저 정함 (라우팅)
  - B. 사내 스키마/로그 체계 특화 Text-to-SQL·SPL
- **학습 데이터**: 조치 이력 + 시나리오 생성기로 만든 합성 데이터 (평가셋과 분리)
- **환경 제약 반영**
  | 항목 | 예시 환경 | 실제 환경 |
  |---|---|---|
  | GPU | RTX 4090 24GB | **V100 16GB** |
  | 정밀도 | bf16 가능 | **bf16 미지원 → fp16** |
  | 가속 | FlashAttention 2 가능 | **FA2 미지원 → SDPA/eager** |
  | 방식 | LoRA / QLoRA | 소형 모델 LoRA, 또는 QLoRA(4bit) |
  | 모델 크기 (기본) | 실제 환경 기준에 맞춤 | **분류(후보 A): 소형 다국어 인코더(≤ 0.6B) 전체 학습 또는 ≤ 3B LLM LoRA** |
  | 모델 크기 (상한) | — | **7~8B는 QLoRA + gradient checkpointing + batch 1 + 시퀀스 ≤ 1024에서만** (여유 메모리가 작아 기본안으로 두지 않음) |
  - **예시 환경에서도 V100 16GB 기준(fp16, FA2 미사용, 최대 GPU 메모리 16GB 제한)으로 학습·검증**해 실제 환경에서 재현되도록 한다. RTX 4090의 남는 메모리를 기준으로 설정을 잡지 않는다.
  - 학습 중 최대 메모리 사용량을 기록해 16GB 이내임을 확인한다.
- 서빙: 로컬 추론으로 `classify_alarm` Tool 제공 (실제 환경에서도 사내 GPU에서 운영 가능)
- 학습 데이터에도 Recipe ID는 마스킹된 형태만 사용한다 (§7.8).

### 7.8 데이터 반출 정책 및 Recipe ID 마스킹

**정책**
| 환경 | LLM | 데이터 처리 |
|---|---|---|
| 예시 | Claude API (외부) | 모든 데이터가 가상(합성)이므로 전송 가능. 단, 실제 환경과 같은 조건을 검증하기 위해 **Recipe 마스킹을 켠 상태로 개발·평가** |
| 실제 | 사내 LLM API (OpenAI 호환)만 사용 | 소스 코드·로그·DB 데이터의 **외부 LLM 전송 금지**. 사내 LLM이라도 **Recipe ID는 마스킹 후 전달** |
- 임베딩 모델, Fine-tuning 모델, Vector Store도 실제 환경에서는 사내/로컬에서만 실행한다.

**마스킹 대상 (확정: Recipe ID만)**
| 대상 | 예 | 처리 |
|---|---|---|
| Recipe ID | `PH-P0231-M1-03` | 가명 토큰으로 치환 (`<RCP_001>`). 같은 값은 분석 세션 안에서 항상 같은 토큰 |

- 파라미터 설정값, Spec 한계값(TARGET/LSL/USL), 변경 전후 값은 현재 마스킹 대상이 아니다 (그대로 전달).
- Recipe ID에 담긴 Product·Layer 정보는 토큰화로 가려지지만, `TB_RECIPE`의 PRODUCT·LAYER 컬럼으로 따로 제공되므로 분석에는 지장이 없다.
- **확장 대비**: 마스킹 규칙은 설정(`TB_META_COLUMN.MASK_RULE`, 규칙 파일)으로 관리한다. 나중에 수치 값까지 가려야 하면 로컬에서 계산한 파생 정보(Spec 판정, 상대 위치, 변화율)만 넘기는 방식으로 확장한다.

**적용 지점 — Masking Gateway (LLM 입출력 경계 한 곳에서 처리)**
1. 알람 입력 → 마스킹 후 LLM 전달
2. 모든 Tool 결과(파일 읽기, Splunk, DB MCP, RAG, 분류 모델) → 마스킹 후 LLM 전달
3. LLM이 만든 Tool 입력(SQL, SPL, 검색어)에 있는 토큰 → **로컬에서 원래 값으로 복원한 뒤 실행**
4. 최종 리포트 → 운영자 화면에 표시할 때만 로컬에서 복원. 저장되는 LLM 트레이스는 마스킹 상태를 유지
- 시스템 프롬프트, Tool 설명, Few-shot 예시에도 실제 Recipe 값을 넣지 않는다.

**탐지 방법 (여러 방식을 함께 적용)**
| 방식 | 대상 |
|---|---|
| 컬럼 기반 | DB MCP 결과에서 `TB_META_COLUMN.SENSITIVE_YN='Y'` 컬럼을 컬럼 단위로 마스킹 |
| 사전 기반 | `TB_RECIPE`의 Recipe ID 목록과 일치하는 문자열 (로그·파일·사례 텍스트 전체) |
| 패턴 기반 | Recipe ID 명명 규칙 정규식, 로그의 `recipe=` 필드, 인터페이스 파일의 Recipe 관련 필드 |

**검증**
- LLM으로 나간 모든 요청 본문을 로컬 감사 로그에 남기고, 원본 Recipe ID 사전으로 스캔해 **누출 0건**을 확인한다 (평가 때마다 자동 실행).
- 마스킹 on/off 정확도를 비교해 분석 품질 손실을 측정한다 (§9).

### 7.9 Agent 웹 UI

> **v1.8 갱신**: UI 는 **여러 Agent 공용**으로 바뀌었다. Agent 가 manifest·단계 계획(`plan`)을 알려 주고 화면은 그대로 그린다. A2A 위임 결과는 수행 Agent·상위 단계로 표시한다. API 경로는 `/api/agents/{agentId}/...`. 현재 계약은 `agent/API.md`, 설계 과정과 구조는 `agent-ui/docs/DESIGN.md` 가 기준이며, 아래 표는 단일 Agent 시절의 초안이다.

**구성**: Vue 3 SPA + **UI 백엔드(Spring Boot 4, Java 21)** + Agent 서비스. UI 백엔드는 최소 기능만 갖는 중계 계층(BFF)이고, 분석·LLM 호출·마스킹·이력/피드백 저장 등 실제 기능은 모두 Agent 서비스에 있다. 화면의 `/api/x` 는 Agent 서비스 `/v1/x` 로 1:1 중계한다 (계약: `agent/API.md`).
- UI 백엔드 역할: 입력 형식 검증(길이·ID 형식), `X-Request-Id` 부여·전달, SSE 무버퍼 중계, Agent 연결 실패 시 503 변환, (선택) 빌드된 화면 정적 제공. DB·LLM·API 키를 갖지 않는다.

| API | 내용 |
|---|---|
| `POST /api/analyze` | 알람 입력(JSON 또는 로그 라인) + 선택적 `thread_id` → `analysis_id`, `thread_id` |
| `GET /api/analyze/{id}/stream` | SSE 이벤트: `step_start`, `tool_call`, `evidence`, `step_end`, `report_delta`, `done`, `error` |
| `GET /api/history`, `GET /api/thread/{thread_id}`, `GET /api/report/{id}` | 대화 목록, 대화의 분석 기록(저장된 이벤트 재생), 리포트 조회 |
| `POST /api/feedback` | 운영자 피드백(실제 원인) 저장 (FR-16) |
| `GET /api/examples` | 데모용 시나리오 알람 예시 |
- 이벤트·리포트 형식의 기준은 `web/src/types/agent.ts`이다. 단계(`phase`)는 화면 표시 단계 7개(`definition`·`code`·`splunk`·`db`·`resource`·`cases`·`report`)로 보낸다.
- Recipe ID 복원은 Agent 서비스(로컬)에서 화면 표시용으로만 한다. LLM 트레이스 저장본은 마스킹 상태를 유지한다 (§7.8).

**화면 구성** — 일반적인 채팅 UI 형태를 따른다.
- 왼쪽: 분석 이력(대화 목록)
- 가운데: 채팅. 사용자는 알람 JSON·로그 라인을 붙여 넣고, Agent 응답은 "진행 카드 → 최종 리포트" 순서로 표시
- 오른쪽(접이식): 근거 패널 — 코드 스니펫(파일:라인), SPL/SQL과 결과 표, 리소스·DB 세션 추이 차트, 유사 사례
- 데모 편의: 시나리오 알람 예시 불러오기

**모션 사양 (Photo 공정 콘셉트)**
| 요소 | 동작 | 의미 |
|---|---|---|
| Spin coating 로더 | 웨이퍼 중앙에 PR 방울이 떨어진 뒤, 회전하면서 가장자리까지 퍼지고 점점 얇아짐 (반복). 완료되면 균일한 막 상태로 정지 | Agent가 분석 중 |
| 노광 진행 맵 | 웨이퍼 shot map 위로 Scanner 슬릿이 지나가고, 지나간 shot에 **회로 패턴(배선·via·코어 블록)**이 왼쪽부터 드러남. 진행률은 완료된 단계 수에 비례 | Tool 단계 진행률 |
| 단계 목록 | 대기 / 진행 / 완료 상태 표시 | 현재 단계와 조회 대상 |
- Shot의 회로 패턴은 SVG symbol 하나를 모든 shot에 반복 사용한다 (같은 die를 반복 노광하는 개념).
- 모션은 진행 상태 표시에만 쓰고, 리포트 본문은 정적으로 둔다. `prefers-reduced-motion`이 켜져 있으면 정적 표시로 바꾼다.
- 강조색은 Photo 베이의 황색광을 본뜬 앰버 계열. 라이트·다크 모드 모두 지원한다.
- SVG + CSS 애니메이션과 Vue `<Transition>`으로 구현한다 (별도 애니메이션 라이브러리 불필요).

**프론트엔드 기술 (모두 상업적 사용 무료 라이선스)**
| 용도 | 선택 | 라이선스 |
|---|---|---|
| 프레임워크 | Vue 3 (Composition API) + Vite + TypeScript | MIT / MIT / Apache-2.0 |
| 상태·라우팅 | Pinia, Vue Router | MIT |
| 유틸 | VueUse | MIT |
| Markdown 렌더링 | markdown-it + DOMPurify(XSS 방지) | MIT / Apache-2.0 선택(MPL-2.0 이중 라이선스) |
| 코드 하이라이트 | highlight.js | BSD-3-Clause |
| 차트 | Apache ECharts + vue-echarts | Apache-2.0 / MIT |
| 아이콘 | Tabler Icons | MIT |
| 폰트 | Pretendard(본문), JetBrains Mono(로그·코드) | SIL OFL 1.1 |
| SSE 수신 | 브라우저 기본 `EventSource` | — |
| UI 백엔드 | Spring Boot 4 (Spring MVC, Tomcat, 가상 스레드), Jakarta Validation | Apache-2.0 |
- 채팅 부품(메시지 목록, 입력창, 스트리밍 표시, 진행 카드)은 직접 구현한다. UI 키트는 쓰지 않으며, 필요해지면 Naive UI(MIT)만 검토한다.

**오픈소스 라이선스 정책**
- 허용: MIT, Apache-2.0, BSD-2/3-Clause, ISC, 0BSD, Zlib, 폰트는 SIL OFL 1.1
- 금지: GPL·LGPL·AGPL 등 copyleft / SSPL·BSL·Commons Clause 등 source-available / OSI 승인이 아닌 독자 라이선스(무료라도 제외. 예: GSAP 표준 라이선스) / 상표·브랜딩 유지 조건이 붙은 라이선스
- 이중 라이선스는 허용 라이선스 쪽을 선택해 기록한다 (예: DOMPurify → Apache-2.0).
- 빌드 시 의존성 라이선스를 자동 점검해 허용 목록 밖이면 실패시킨다 (npm: `license-checker`, Python: `pip-licenses`). `THIRD_PARTY_NOTICES`를 자동 생성해 MIT·Apache 고지 의무를 지킨다.
- 라이선스는 버전에 따라 바뀔 수 있으므로 도입하는 버전 기준으로 다시 확인한다.
- 사내망 대비: 라이브러리·폰트·아이콘은 모두 로컬 번들로 포함한다 (외부 CDN 사용 금지).

---

## 8. 요구사항

### 8.1 기능 요구사항

| ID | 요구사항 | 우선순위 |
|---|---|---|
| FR-01 | 알람 이벤트 JSON 또는 알람 로그 라인 원문을 입력받아 분석을 시작한다 | 필수 |
| FR-02 | 알람 마스터 등록 여부·레벨·표준 조치와 코드 발생 위치·조건을 제시한다 | 필수 |
| FR-03 | 소스 코드·설정·운영 문서를 직접 읽어 발생 맥락을 파악한다 | 필수 |
| FR-04 | Splunk에서 Lot ID·시간대 기준으로 관련 로그를 조회·요약한다 | 필수 |
| FR-05 | DB 전용 MCP로 기준·이력 정보를 조회한다 (읽기 전용) | 필수 |
| FR-06 | 과거 유사 조치 사례를 검색해 제시한다 | 필수 |
| FR-07 | 원인 후보를 순위·신뢰도와 함께 제시하고, "정상 사유(조치 불필요)" 판정도 할 수 있다 | 필수 |
| FR-08 | 모든 주장에 근거(코드 위치, SPL/SQL과 결과 요약, 사례 ID)를 인용한다 | 필수 |
| FR-09 | 조치 가이드와 추가 확인 사항을 제시한다 | 필수 |
| FR-10 | RV 송신/수신 이력 대조로 유실 구간과 범위(특정 수신자/전체)를 판정한다 | 높음 |
| FR-11 | 전후 연관 알람으로 연쇄 관계와 근본 원인을 추정한다 | 높음 |
| FR-12 | 코드↔알람 마스터 정합성 점검 리포트를 생성한다 | 높음 |
| FR-13 | Agent 추론 트레이스(Tool 호출 순서, SPL/SQL, 토큰, 시간)를 저장·조회한다 | 높음 |
| FR-14 | LLM 제공자를 설정으로 전환할 수 있는 구조로 만든다 (이번 구현은 Claude. 사내 LLM(OpenAI 호환) Provider는 이관 시 추가) | 높음 |
| FR-18 | LLM으로 나가는 모든 입력에서 Recipe ID를 마스킹하고, Tool 실행 시 로컬에서 복원한다 (§7.8) | 필수 |
| FR-15 | 분석 결과를 Markdown/JSON으로 내보낸다 | 보통 |
| FR-16 | 운영자 피드백(실제 원인)을 저장해 조치 이력으로 반영한다 | 보통 |
| FR-17 | 다건 알람 일괄 분석 (배치 모드, 평가에도 사용) | 보통 |
| FR-19 | 알람과 같은 서버·시간대의 리소스(CPU·메모리·swap)·프로세스 상태를 연관 분석해, 리소스가 원인인지 결과인지 판단한다 | 높음 |
| FR-20 | 수집 재시도 이력과 발생 패턴으로 "정상 범위 노이즈"(EDI 재시도 후 성공, 단발성 CPU 초과)와 실제 장애를 구분한다 | 높음 |
| FR-21 | DB 접속·세션 알람의 영향 범위(서버·모듈·프로세스)를 산정하고, 여러 서버의 동시 알람을 하나의 공통 원인으로 묶는다. 장기·blocking 세션은 소유 프로세스·SQL·대기 중인 세션을 특정한다 | 필수 |
| FR-22 | DB 조회가 실패해도 분석을 계속하고, 조회 실패를 근거로 기록한다 | 높음 |
| FR-23 | 웹 채팅 UI에서 분석 진행 단계를 실시간으로 보여 주고, 리포트의 근거(코드, 로그, SQL 결과, 차트)를 펼쳐 볼 수 있다 (§7.9) | 높음 |

### 8.2 비기능 요구사항

| 구분 | 요구사항 |
|---|---|
| 보안 | DB는 MCP 서버에서 SELECT만 허용, 행 수·시간 제한, 커넥션 1개·짧은 타임아웃(운영 DB 부하·장애 확대 방지). Splunk는 조회 전용, 기간·결과 수 제한. 파일 Tool은 저장소 루트로 제한. API 키(Claude/사내 LLM)는 별도 환경 변수 파일(`.env`)로만 제공·로딩하며, `.env`는 버전 관리 제외. 키는 코드·로그·트레이스·리포트에 기록하지 않음 |
| 데이터 반출 | 실제 환경은 사내 LLM만 사용 (외부 LLM 전송 금지). Recipe ID는 Masking Gateway를 거쳐서만 LLM에 전달, 누출 0건 감사 |
| 신뢰성 | 근거 없는 단정 금지, 근거가 부족하면 판단 보류. Tool 오류는 Agent에 오류 결과로 돌려줘 스스로 수정하게 함 |
| 설명 가능성 | 근거 인용 필수, 트레이스 저장 |
| UI | 외부 CDN 없이 로컬 번들(사내망), `prefers-reduced-motion` 대응, 라이트·다크 모드, 의존성은 허용 라이선스만 (§7.9) |
| 이식성 | LLM(Claude→사내 LLM), DB(SQLite→Oracle), 로그(Mock→Splunk)를 각 어댑터만 교체해 이관 |
| 성능 | 단건 ≤ 90초 목표, Tool 호출 상한 |
| 재현성 | 데이터 생성 seed 고정, 평가 스크립트로 KPI 재측정 |
| 비용 | 알람 1건당 입력/출력 토큰 기록, 시스템 프롬프트·Tool 정의 프롬프트 캐싱 적용 |

---

## 9. 평가 방안

### 9.1 비교 실험 (Ablation)

| 구성 | 설명 |
|---|---|
| B0 | LLM 단독 (알람 메시지만 입력) |
| B1 | + 직접 읽기 (코드·문서·알람 리스트) |
| B2 | + Splunk + DB MCP (Agent, RAG 없음) |
| **B3** | **+ RAG (유사 사례, 선택적으로 문서 검색) — 기본 제안 구성** |
| B4 | + Fine-tuned 분류/라우팅 (Fine-tuning 수행 시) |
| (참고) | B3을 사내 LLM Provider로 실행 — 실제 환경 이관 시 같은 평가셋으로 재측정 |

- B1~B4는 모두 **Recipe 마스킹을 켠 상태**(실제 환경 조건)로 평가한다. 마스킹 영향 확인용으로 B3만 마스킹을 끈 상태로 한 번 더 실행한다.

### 9.2 평가 지표
- 원인 Top-1/Top-3 정확도, 원인 카테고리 정확도, 코드 위치 정확도
- 필수 근거 확보율 (필수 SPL 조건·테이블을 조회했는가)
- Tool 호출 성공률 (Tool 오류율), 평균 Tool 호출 수
- 근거 충실도 (LLM-as-Judge + 표본 수작업 검수 — score.py 밖에서 따로)
- 응답 시간, 토큰 사용량/비용
- Recipe 마스킹 누출 건수 (0건 필수), 마스킹 on/off 정확도 차이
- 유형별(단일·연쇄·정상사유·정상범위·리소스·DB·미등록·답없음), 입력 형식별(로그·JSON·지저분한 입력), 과거 이력 유무별 분리 리포트
- 판단 보류 정확도(답 없는 문항), 아이템 2 재현율·오탐
- **주 지표(맞음)**: 판정과 원인 카테고리 1순위가 둘 다 정답과 같음 (정상 사유·정상 범위도 사유 카테고리까지, 미등록은 마스터 미등록 표시까지, 답 없는 문항은 판단 보류·카테고리 없음, 실행 오류는 틀림). Recipe 누출은 문항과 별도로 실행 전체에서 셈. 나머지는 보조 지표
- 필수 근거 확보율은 호출 기록(trace)에서 기계로 확인할 수 있는 항목(테이블·로그·알람 코드·문서 이름 등, 정답 근거의 약 88%)으로 근사한다
- 채점은 코드(`agent/bench/score.py`)가 하고, 채점기 자체를 정답 그대로 낸 결과(100점)·원본을 흘린 결과(누출 검출)로 점검한다(`test_score.py`)

### 9.3 평가 절차
강의(1~8일차)와 캡스톤 규칙: **확인 방법을 먼저 고정하고, 대략적인 큰 그림을 끝까지 돌린 뒤, 한 번에 하나씩 바꿔 같은 방법으로 다시 잰다.**

1. **확인 방법 고정** (0단계): 정답셋·분할·채점·함정 목록. 이후 개선 중에는 바꾸지 않는다.
2. **시작 결과**: B0(Tool 없이 알람 문장만)과 v0(Tool·RAG 최소 구성)를 평가셋으로 잰다. v0 는 **2번** 돌려 흔들리는 케이스를 표시한다.
3. **개선 3번 이상**: 케이스마다 **4칸 진단**(필수 근거를 조회했나 × 맞았나)으로 탐색 실패 / 판단 실패 / 검색 실패 / 형식 실패를 가른다.
   비용이 싼 것부터(Tool 설명 → 판정 규칙 → 정형 Tool·검색 방식 → 검토자) **한 가지만** 바꾸고, 바꾸기 전에 풀릴 케이스를 예측해 기록지에 적는다.
   다시 잰 뒤 풀림·나빠짐을 비교(`score.py --compare`)해 유지 또는 되돌린다. 중간 확인은 유형별 표본(약 20건), 판정은 평가셋 전체.
4. **테스트 한 번**: 최종 설정을 고정하고 테스트셋(숨긴 시나리오 포함)을 한 번만 돌린다(`--final`, 두 번째 실행은 막힘).
5. **(4단계) 이관 재측정**: 전체 82건, 비교 실험(B0~B3, 필요 시 B4), 사내 LLM Provider(또는 소형 오픈 모델)로 같은 평가셋 재측정 → 실패 유형 분류·오류 분석.

- 기록: `agent/docs/기록지.md` (확인 방법 / 시작 결과 / 개선 / 마무리), 실행 결과 `agent/bench/runs/<run>/` (summary.md, scores.csv, 케이스별 리포트·호출 기록, run_meta.json 의 실행 조건).

---

## 10. 기술 스택

| 영역 | 선택 | 비고 |
|---|---|---|
| 구현 언어 | Python 3.11+ | Agent, Mock 서버, 데이터 생성, 평가 |
| LLM (예시) | Claude API — `claude-opus-5-5` (Anthropic Python SDK) | adaptive thinking, effort 명시, strict tool |
| LLM (실제) | 사내 LLM API (OpenAI 호환, Tool calling 지원, 컨텍스트 1M) | 이관 시 Provider 추가, 엔드포인트는 `.env`로 지정 |
| 데이터 보호 | 자체 Masking Gateway (컬럼·사전·패턴 기반) | Recipe ID 마스킹, 감사 로그 |
| Agent 오케스트레이션 | 자체 구현 Tool Loop (제공자 중립) | 상한·검증·트레이스 |
| 설정·인증 | `.env` 파일 + python-dotenv | Provider·모델·엔드포인트·API 키 전환 (Claude/사내 LLM 공통) |
| DB 접근 | 캡스톤: SQLite 읽기 전용 직접 조회 Tool → 4단계: 자체 DB MCP 서버 (Python MCP SDK, stdio) | 실제: Oracle MCP |
| 로그 조회 | 캡스톤: 로그 파일(JSONL) 직접 조회 Tool → 4단계: Splunk REST Mock (FastAPI) | 실제: Splunk REST API |
| RAG | v0: BM25(직접 구현) → 개선 후보: 다국어 임베딩(로컬, e5-small) + RRF 하이브리드, Chroma/FAISS | 과거 이력 유무별 정답률로 효과를 보며 하나씩 추가 |
| 코드 정적 분석 | 정규식 + 상수 해석 (필요하면 tree-sitter) | 알람 추출, 정합성 점검 |
| Fine-tuning (선택) | Hugging Face Transformers + PEFT(LoRA/QLoRA) | V100 호환 설정 |
| 예시 시스템 코드 | Java 17 스타일, C# .NET 8 WPF 스타일 | 컴파일 불필요 |
| 웹 UI | Vue 3 + Vite + TypeScript, Pinia, markdown-it, ECharts (§7.9) | 채팅 + 진행 모션 + 근거 패널 |
| UI 백엔드 | Spring Boot 4.1, Java 21 (중계 전용 BFF) | Agent 진행 SSE 중계 |
| CLI | Python CLI | 일괄 분석·평가용 |
| 라이선스 점검 | license-checker(npm), pip-licenses(Python) | 허용 목록 외 의존성 차단, 고지문 생성 |
| 평가 | 자체 평가 스크립트(`agent/bench`: 분할·일괄 실행·채점·비교) + LLM-as-Judge(보조) | 확인 방법 고정, 테스트셋 1회 잠금 |
| 개발 도구 | Claude Code CLI (작업 폴더 `agent/` 의 CLAUDE.md·Hook 으로 정답 수정·키 열람 차단) | 실행 Agent 가 아님 |
| 형상관리 | Git — 저장소 `genai-proj`, Agent UI 는 서브모듈(`chat-ui-with-motion`). 생성 데이터·`.env`·강의 자료 제외 | 생성 데이터는 `build_all.py` 로 재생성(결정적) |

---

## 11. 구축 단계 및 완료 기준

원칙: **처음부터 완벽하게 만들지 않는다.** 확인 방법을 먼저 고정하고, 대략적인 큰 그림의 Agent+RAG 를 끝까지 한 번 돌린 뒤, 평가하며 개선한다. 상세 계획·실행 방법은 `agent/docs/PLAN.md`, `agent/docs/RUNBOOK.md`.

**준비 (완료)**

| 단계 | 작업 | 완료 기준 | 상태 |
|---|---|---|---|
| 설계 확정 | 알람 체계, DB 스키마, RV Subject, 시나리오 목록 | 본 문서 + DDL + 시나리오 정의 | 완료 |
| 예시 시스템 생성 | Java 6모듈(MON 포함) + C# UI 소스, 설정 파일, 운영 문서 | 알람 77종이 코드에 실재, 불일치 케이스 주입 | 완료 |
| 데이터 생성 | 알람 마스터, SQLite 기준/이력, Splunk 로그, 조치 이력, 정답셋 | 검증 27/27 통과, 같은 시드면 같은 데이터(결정적) | 완료 |
| Agent UI | 여러 Agent 공용 채팅 UI + 중계 백엔드(§7.9) | 빌드·테스트 통과, 가짜 Agent 2개로 통합 확인 | 완료 (Agent 연결은 4단계) |

**Agent 구축 (0~4단계)**

| 단계 | 시점 | 작업 | 완료 기준 |
|---|---|---|---|
| 0. 확인 방법과 뼈대 | 12/9 | 평가셋·테스트셋 분할(61/21), 채점·일괄 실행·비교 스크립트, 함정 목록·업무 예시, 원인 분류표·지시문 함정 문서, 작업 폴더 규칙(CLAUDE.md·Hook) | 가짜 Agent 로 끝까지 실행, 채점기 자체 점검 통과 — **완료** |
| 1. v0 끝까지 한 번 | 12/10 (캡스톤 9일차) | 직접 구현한 Tool 루프 + Claude Provider + Masking + 저장 전 검증, Tool 6개, BM25 RAG, 리포트 Skill, 아이템 2(불일치 점검) v0 | 평가셋 전체가 리포트까지 나옴, 시작 결과(B0·v0 2회) 기록, 누출 0건 |
| 2. 개선 3번 이상 | 12/10 저녁~12/11 오전 | 4칸 진단 → 한 가지 변경 → 같은 평가셋으로 재측정 → 유지·되돌림 (§9.3) | 기록지에 예측·결과·판단 3건 이상 |
| 3. 테스트·제출 | 12/11 15시 마감 | 최종 설정 고정, 테스트셋 1회, 기록지 마무리, 제출 ZIP, 발표 7분 | 처음·최종·테스트 결과와 남은 문제 정리 |
| 4. 업무용 최종안 | 캡스톤 이후 | Agent 서비스(`agent/API.md`)로 UI 연결, Splunk REST Mock·DB MCP, OpenAI 호환 Provider(사내 LLM 이관), 전체 82건·비교 실험(B0~B3), Fine-tuning 판단(§7.7) | 이관 가이드, KPI 리포트 |

- 캡스톤 제출물: 과제정의서(양식, `docs/GenAI_개인캡스톤_과제정의서_ADE_초안.docx`), 아이템 개선 과정 기록지, 작업 폴더 ZIP(`agent/` + `simulator/`, `.claude` 포함, `.env` 제외).

---

## 12. 산출물 목록

| # | 산출물 | 형태 |
|---|---|---|
| D1 | 과제 정의서 / 설계서 | 문서 |
| D2 | 가상 시스템 소스 코드 (Java 6모듈(MON 포함) + C# WPF UI) + 설정 파일 | 코드 |
| D3 | 코드 내 알람 로그 리스트 (자동 추출 결과 + 정답본) | CSV |
| D4 | 등록 Error 알람 리스트 (알람 마스터) | CSV + DB 테이블 |
| D5 | 운영 문서 (시스템 구성, 인터페이스 스펙, RV 운영 가이드, 조치 매뉴얼) | Markdown |
| D6 | SQLite DB + DDL + 컬럼 설명 메타 + Oracle 타입 매핑표 | DB, SQL |
| D7 | 생성 로그 (JSONL) + Splunk Mock 서버(4단계) | 로그, 코드 |
| D8 | DB 전용 MCP 서버 (4단계) | 코드 |
| D9 | 데이터·시나리오 생성기 + 인과 검증 스크립트 + 추가 케이스 생성(`extra_cases.py`) | 코드 |
| D10 | 시나리오 정의서, 정답셋(시나리오 70 + 지저분한·단서 없는·답 없는 문항 12 = 82), 평가/테스트 분할, 함정 목록, 업무 예시 | JSON/CSV/Markdown |
| D11 | Alarm Analysis Agent (Tool 루프, LLM Adapter, Masking, 저장 전 검증, Tools, Skills, 프롬프트) + 불일치 점검 Agent | 코드 |
| D12 | RAG 인덱싱·검색 | 코드 |
| D13 | (선택) Fine-tuning 데이터·스크립트·어댑터 가중치 | 데이터, 코드, 모델 |
| D14 | 평가 스크립트(분할·실행·채점·비교·자체 점검), 실행 결과, 평가 보고서 | 코드, 문서 |
| D15 | Agent 웹 UI(Vue 3) + UI 백엔드(Spring Boot), 실제 환경 이관 가이드, 오픈소스 고지문(`THIRD_PARTY_NOTICES`) | 앱, 문서 |
| D16 | 구축 계획(PLAN), 직접 실행 시나리오(RUNBOOK), 개선 과정 기록지, 캡스톤 과제정의서(양식) | 문서 |

---

## 13. 리스크 및 대응

| 리스크 | 영향 | 대응 |
|---|---|---|
| 가상 데이터가 단순해 실제 난이도를 반영하지 못함 | 성능 과대평가 | 노이즈 로그, 무관한 이력, 정상 사유·미등록·처음 보는 유형 포함 |
| 대용량 파일·리소스 경합을 가상 데이터로 충분히 재현하기 어려움 | 리소스 시나리오 현실성 저하 | 파일 크기·리소스 시계열·프로세스 이력을 인과적으로 생성, 실제 운영 패턴(시간대별 몰림)을 반영 |
| DB 장애 시 Agent의 DB 조회도 실패 | 근거 부족 | DB 조회 실패를 근거로 기록, Splunk·코드·문서 기반으로 계속 분석 (§4.7) |
| Agent의 DB 조회가 운영 DB에 부하·Lock을 유발 | 장애 확대 | 읽기 전용 계정, 커넥션 1개, 짧은 타임아웃, 행 수 제한, Lock을 잡지 않는 조회만 허용 |
| 정상 범위 노이즈와 실제 장애의 오판 (양방향) | 불필요한 대응 또는 장애 방치 | 판정 기준(재시도 후 성공 여부, 연속성, 다른 설비 상태, 지속 시간)을 운영 문서에 명시, 평가에서 오판 건수 별도 집계 |
| 데이터 생성자와 평가자가 같아 정답 유출 | 편향 | 정답셋은 Agent 접근 경로 밖에 두고, 프롬프트에 시나리오 정보 금지 |
| Splunk Mock의 SPL 지원 범위가 좁음 | 실제 이관 시 차이 | 지원 SPL 범위 문서화, 실제 Splunk에서 쓰는 SPL 형식 유지 |
| SQLite ↔ Oracle 방언 차이 | 이관 비용 | MCP 서버에 방언 정보 노출, 날짜·행 제한 함수 매핑표 |
| Claude ↔ 사내 LLM 추론 품질·Tool 호출 성향 차이 | 이관 후 성능 하락 | 제공자 중립 오케스트레이터, 정형 Tool 비중 확대, 필요 시 Fine-tuning(V100) 활용, 같은 평가셋으로 재측정 |
| 사내 LLM 호출 제한 미확인 | 일괄 분석·평가 시 호출 실패 | 재시도(지수 백오프), 동시 호출 수·분당 호출 수 설정, 일괄 평가는 순차 실행 옵션 |
| 이번에 사내 LLM Provider를 실제로 검증하지 못함 | 이관 시 형식 변환 오류 | Provider 인터페이스를 좁게 유지, 형식 변환 규칙과 점검 항목을 이관 가이드에 명시 |
| Recipe ID 토큰화로 ID 속 의미(Product/Layer) 손실 | 영향 작음 | PRODUCT·LAYER는 별도 컬럼으로 제공, 마스킹 on/off 비교로 손실 측정 |
| 마스킹 누락 (새 로그 형식, 자유 텍스트 속 Recipe 값) | 정책 위반 | 컬럼·사전·패턴 3중 탐지, 모든 LLM 요청 감사 스캔, 누출 시 평가 실패로 처리 |
| LLM의 SQL/SPL 오류·환각 | 잘못된 근거 | 스키마·컬럼 설명 Tool, 정형 Tool(`splunk_trace`, `lookup_alarm`) 우선, 근거 인용 강제 |
| RV 동작의 단순화 (실제 advisory·재전송 동작과 차이) | 시나리오 현실성 저하 | RV 운영 가이드 문서에 가정 명시, 실제 환경 검증 항목으로 남김 |
| 비허용 라이선스 의존성이 간접 의존성으로 섞여 들어옴 | 상업적 사용 제약 | 빌드 시 전체 의존성 트리 라이선스 자동 점검, 허용 목록 외면 빌드 실패 |
| Fine-tuning 효과 미미 / V100 제약 | 시간 소모 | 적용 기준(§7.7) 충족 시에만 수행, V100 호환 설정으로만 학습 |
| 평가셋(61건)을 매번 돌리는 시간·API 비용 | 개선 횟수 부족 (캡스톤 2일) | 1단계에서 실제 토큰·시간을 먼저 재고 동시 실행 수·평가용 모델을 정함. 중간 확인은 유형별 표본, 판정만 전체 |
| 평가셋에 맞춘 과적합 | 테스트·실제 성능 하락 | 평가셋에 없는 시나리오 4개를 테스트셋에만 두고 마지막에 한 번만 실행, 유형별·나빠진 케이스를 함께 기록 |
| 같은 설정에서도 결과가 흔들림 | 개선 효과 오판 | 시작 결과를 2번 재서 흔들리는 케이스 표시, 전·후 비교는 케이스 단위(풀림·나빠짐) |
| 재료가 쉬워 첫 측정이 이미 높음 | 개선 효과가 보이지 않음 | 첫 측정 90% 초과 시 함정을 더 심고 다시 잰다 (개선 시작 전까지만) |
| 생성 데이터가 실행마다 달라짐 | 결과 재현 불가 | 생성기의 순서 의존(set 순회)을 정렬로 고정, hash 시드를 바꿔도 DB·로그가 같은지 확인 (v1.9) |

---

## 14. 결정 사항 및 확인 필요 사항

### 14.1 결정 사항
| # | 항목 | 결정 |
|---|---|---|
| D-1 | 도메인 | Photo 공정 Spinner(Track)/Scanner 설비·공정 데이터 |
| D-2 | 메시지 | RV 기반, non-buffered, multicast/broadcast |
| D-3 | UI | WPF (알람 처리는 백엔드 중심, UI 알람은 소수) |
| D-4 | 로그 조회 | Splunk REST API (예시는 Mock) |
| D-5 | LLM | 예시: Claude API / 실제: 사내 LLM API(OpenAI 호환) → 제공자 교체 구조 |
| D-6 | DB 실행 | DB 전용 MCP 경유 (예시: SQLite MCP / 실제: Oracle) |
| D-7 | 문서 | 코드·설정·운영 문서는 Agent가 직접 읽기 (RAG는 사례 검색 위주) |
| D-8 | Fine-tuning | 필요 시 적용. 실제 **V100 16GB**, 예시 RTX 4090 24GB (학습 설정은 V100 16GB 기준, §7.7) |
| D-9 | 알람 양식 | 본 문서 §5로 정의 |
| D-10 | 일정·인원 | 인원은 표기하지 않음. 일정은 캡스톤(12/10~12/11) 기준으로 §11 에만 표기 |
| D-11 | LLM 인증 | Claude·사내 LLM API 키 모두 별도 환경 변수 파일(`.env`)로 제공 (§7.5) |
| D-12 | 데이터 반출 | 실제 환경에서 소스 코드·로그·DB 데이터의 외부 LLM 전송 금지, 사내 LLM만 사용 |
| D-13 | Recipe 마스킹 범위 | **Recipe ID만** 마스킹 (파라미터·Spec 값은 전달). 규칙은 설정으로 확장 가능 (§7.8) |
| D-14 | 사내 LLM 사양 | OpenAI 호환, Tool(Function) calling 지원, 컨텍스트 1M |
| D-15 | 구현 범위 | 이번 구현은 Claude 기반. 사내 LLM Provider는 인터페이스·이관 가이드만 제공 |
| D-16 | 상관 키 | Lot ID를 주 키로 사용. TXID·파일명·SEQ_NO는 보조 키 (§4.6) |
| D-17 | 수집 방식 | FTP, HTTP(설비 EDI, 불안정하나 보통 2~3회 안에 성공), SSH 원격 명령. 재시도 2회(총 3회 시도) |
| D-18 | 처리 구조 | 서버당 약 16개 프로세스, 파일 전체와 파싱 결과를 메모리에 적재. 파일 크기 수십 Byte~5GB. CPU 80% 초과 시 알람 |
| D-19 | DB 알람 | 접속 실패·인증 실패·풀 고갈·세션 한도 초과·장기 세션·blocking을 최중요 알람군으로 정의 (§4.7) |
| D-20 | Agent UI | Vue 3 기반 채팅 UI, Photo 공정 모션(PR 확산 Spin coating, 회로 패턴 노광 맵). 오픈소스는 상업적 사용 무료인 허용 라이선스만 사용 (§7.9). 여러 Agent 공용(manifest·가변 단계·A2A 표시, v1.8) |
| D-21 | Agent 실행 구조 | 직접 구현한 Tool 호출 루프 + Claude API. Claude Code CLI 는 개발 도구로만 사용 (§7.2) |
| D-22 | 구축 방식 | 확인 방법 먼저 고정 → v0 끝까지 → 한 번에 하나씩 개선(3번 이상) → 테스트 1회 (§9.3, §11) |
| D-23 | 캡스톤 아이템 | RAG + 에이전트 2개: ① 알람 원인 분석(+ 유사 조치 이력 RAG) ② 코드↔알람 마스터 불일치 점검. 파인튜닝은 4단계에서 판단 |
| D-24 | 평가셋 | 시나리오 70 + 지저분한 입력 4 + 단서 없는 입력 4 + 답 없는 문항 4. 평가 61 / 테스트 21 (유형별 3:1, 숨긴 시나리오 4개) (§6.8) |
| D-25 | 연동 계층 단계화 | 캡스톤은 로그 파일·SQLite 직접 조회 Tool, Splunk REST Mock·DB MCP·사내 LLM Provider 는 4단계 (Tool 인자·출력 유지) |
| D-26 | 형상관리 | `genai-proj` 저장소, Agent UI 는 서브모듈. 생성 데이터·`.env`·강의 자료는 버전 관리 제외 |

### 14.2 확인 필요 사항
| # | 항목 | 내용 |
|---|---|---|
| Q-1 | 사내 LLM 호출 제한 | 미확인. 이관 시 재시도·동시 호출 설정값을 맞추는 데 필요 (구현에는 영향 없음) |
| Q-2 | 정식 제출 양식 | 개인 캡스톤 과제정의서 양식 수령 → `docs/GenAI_개인캡스톤_과제정의서_ADE_초안.docx` 로 작성 (부록 C 매핑). 이름·기대 효과는 본인 확정 |
| Q-3 | 메모리·swap 알람 임계값 | CPU 80%는 확인됨. 메모리·swap은 가정값(메모리 90%, swap 사용량이 메모리의 10% 초과)으로 진행. 실제 기준이 있으면 반영 |
| Q-4 | DB 알람 기준·권한 | 장기 세션 기준(가정: 30분), 세션 수 경고 기준(가정: 한도의 85%) 확인. 실제 환경에서 Agent용 읽기 전용 계정이 Oracle 세션 뷰를 조회할 수 있는지 (불가하면 MON이 수집한 세션 이력 테이블만 사용) |

---

## 부록 A. 디렉터리 구조

저장소는 **Agent UI / 시뮬레이터 / Agent** 세 묶음으로 나눈다. 묶음끼리는 정해진 인터페이스(REST·SSE, Splunk REST, DB MCP, 읽기 허용 경로)로만 연결한다.

```
genai_miniproj/
├─ docs/                              # 과제 정의서, 설계서, 평가 보고서, 이관 가이드
├─ agent-ui/                          # ① Agent UI 묶음 (서브모듈: chat-ui-with-motion)
│   ├─ web/                           #   Vue 3 + Vite 채팅 UI (§7.9)
│   ├─ api/                           #   UI 백엔드: Spring Boot 4 / Java 21, Agent 서비스로 REST·SSE 중계만
│   └─ docs/DESIGN.md                 #   UI 설계 과정·구조
├─ simulator/                         # ② 시뮬레이터 묶음 (가상 Photo 공정 시스템 + 인프라 모사)
│   ├─ sample_system/                 #   Agent 가 읽는 대상 소스
│   │   ├─ java/{common,collector,parser,sender,processor,monitor}/
│   │   ├─ csharp/PhotoMonitorUI/
│   │   ├─ config/                    #   application-*.properties, batch-schedule.properties
│   │   └─ samples/                   #   인터페이스 샘플 파일
│   ├─ docs_ops/                      #   가상 운영 문서 14건 — md 12(옛 판 3 포함), 원인 분류표 csv, 교대 메모 txt (Agent 가 읽음)
│   ├─ rv_mock/                       #   RV 버스 Mock
│   ├─ data/
│   │   ├─ db/photo_ops.sqlite        #   Oracle 대체 DB (생성물, 버전 관리 제외)
│   │   ├─ ddl/                       #   SQLite DDL, Oracle 매핑
│   │   ├─ splunk/                    #   Splunk 원본 이벤트 JSONL (생성물, 버전 관리 제외)
│   │   └─ alarm_master.csv
│   ├─ splunk_mock/                   #   Splunk REST Mock 서버 (4단계)
│   ├─ mcp_db/                        #   DB 전용 MCP 서버 (4단계, SQLite 읽기 전용)
│   ├─ generator/                     #   사실표(contract.py)·데이터·시나리오·추가 케이스 생성기, 인과 검증 (Agent 접근 금지)
│   └─ eval/                          #   정답셋·추가 케이스·분할(split.json) (Agent 접근 금지)
├─ agent/                             # ③ Agent 묶음 (캡스톤 작업 폴더)
│   ├─ CLAUDE.md, .claude/            #   개발 규칙, 개발용 권한·Hook (정답 수정·.env 열람 차단)
│   ├─ pht_agent/                     #   Tool 루프, LLM Adapter, Masking, 저장 전 검증, 결과 형식, 프롬프트
│   ├─ tools/                         #   Tool 스크립트 (알람 정의·코드·로그·DB·유사 사례·Skill·불일치 점검)
│   ├─ skills/                        #   SKILL.md (리포트 양식, 불일치 점검표 양식)
│   ├─ bench/                         #   분할·일괄 실행·채점·비교, 함정 목록, 업무 예시, runs/(실행 결과, 제외)
│   ├─ docs/                          #   PLAN, RUNBOOK, 기록지
│   ├─ API.md                         #   Agent 서비스 계약 (UI 연결, 4단계)
│   ├─ .env.example                   #   키 이름만 기재 (버전 관리 포함)
│   └─ .env                           #   실제 API 키 (직접 작성, 버전 관리·제출 제외)
└─ THIRD_PARTY_NOTICES                # 오픈소스 고지문 (자동 생성)
```
- Agent 의 파일 Tool 허용 경로: `simulator/sample_system/`, `simulator/docs_ops/` 만. `simulator/generator/`, `simulator/eval/` 은 정답이 들어 있으므로 제외한다.
- 실제 환경 이관 시 시뮬레이터 묶음은 사내 코드 저장소·Splunk·Oracle(DB MCP)·RV 로 대체되고, Agent·Agent UI 묶음만 옮긴다.

## 부록 B. 분석 리포트 출력 형식

**Agent 결과 형식** (`agent/pht_agent/result_schema.py` — Agent 가 리포트 끝 JSON 블록으로 내고, 채점이 읽는다)

```json
{
  "verdict": "fault",
  "category": "RV_RECEIVER_OVERLOAD",
  "candidates": [
    {"category": "RV_RECEIVER_OVERLOAD", "cause": "집계 배치로 수신 처리 지연 → RV 유실", "confidence": "high"},
    {"category": "NETWORK_OUTAGE", "cause": "네트워크 구간 패킷 유실 (다른 수신 서버 정상 → 낮음)", "confidence": "low"}
  ],
  "alarm_registered": true,
  "code_locations": [{"file": "processor/.../rv/RvResultListener.java", "class": "RvResultListener", "method": "onMsg", "line": 111}],
  "evidence": [
    {"id": "E1", "source": "log", "ref": "index=pht_app sourcetype=pht:rv host=PHT-PRC-01 DATALOSS", "summary": "DATALOSS advisory 3건"},
    {"id": "E2", "source": "db", "ref": "TB_RV_SEND_HIST / TB_RV_RECV_HIST", "summary": "송신 성공, PRC-01 수신 누락"},
    {"id": "E3", "source": "case", "ref": "ACT-2026-0917-01", "summary": "집계 배치 동시 실행으로 slow consumer"}
  ],
  "root_cause": "집계 배치와 수신 리스너가 같은 서버에서 동시 실행 → slow consumer → RV 메시지 유실",
  "actions": ["누락 seq 재전송 요청", "집계 배치 실행 서버 분리", "수신 큐 한도 점검"]
}
```
- `verdict`: `fault`(장애) / `normal_reason`(정상 사유) / `noise`(정상 범위) / `undetermined`(판단 보류 — 근거가 없을 때)
- `category`: 원인 분류표(`docs_ops/cause_category_table.csv`) 안의 값만, 모르면 `null`
- 화면(Agent UI)용 표시 형식(ReportDisplay)으로는 Agent 서비스가 바꿔서 보낸다(`agent/API.md` §4).

초기 안 (참고, v1.8 까지):
```json
{
  "alarm": {"alarm_id": "ALM-20261201-000123", "code": "PRC-E-4030", "occur_time": "2026-12-01T09:10:23+09:00",
            "server": "PHT-PRC-01", "lot_id": "L2612010A", "eqp_id": "PHT-SCN-02"},
  "definition": {"registered": true, "level": "E", "type": "RV", "standard_action": "...",
                 "code_locations": [{"file": "processor/.../RvResultListener.java", "line": 211, "condition": "seq != lastSeq + 1"}]},
  "evidence": [
    {"id": "E1", "type": "log", "query": "index=pht_app sourcetype=pht:rv host=PHT-PRC-01 DATALOSS", "summary": "09:09~09:11 DATALOSS advisory 3건"},
    {"id": "E2", "type": "db", "query": "SELECT ... FROM TB_RV_SEND_HIST ...", "summary": "seq 18232~18239 송신 성공"},
    {"id": "E3", "type": "db", "query": "SELECT ... FROM TB_RV_RECV_HIST ...", "summary": "동일 seq 수신 없음 (PRC-01만)"},
    {"id": "E4", "type": "case", "source": "ACT-2026-0917", "summary": "집계 배치 동시 실행으로 slow consumer"}
  ],
  "root_cause_candidates": [
    {"rank": 1, "category": "RV_RECEIVER_OVERLOAD", "cause": "집계 배치로 수신 처리 지연 → RV 유실", "confidence": "high", "evidence": ["E1","E2","E3","E4"]}
  ],
  "no_action_needed": false,
  "actions": ["누락 seq 18232~18239 재전송 요청", "집계 배치 시간대 분리", "수신 큐 한도 점검"],
  "need_check": ["같은 시각 다른 수신 서버 상태"],
  "trace": {"provider": "claude", "model": "claude-opus-5-5", "tool_calls": 9, "elapsed_sec": 41.2, "input_tokens": 0, "output_tokens": 0}
}
```

## 부록 C. 정식 양식 매핑 가이드

**개인 캡스톤 과제정의서 양식** (`docs/GenAI_개인캡스톤_과제정의서_ADE_초안.docx`)

| 양식 칸 | 본 문서 위치 |
|---|---|
| 1. 아이템 선택, 작업 환경과 제출 | §14.1 D-21·D-23, §7.2, §11 |
| 2. 아이템 1 — 업무·기대 효과·재료·처리 순서·산출물 | §2, §3.1, §6, §7.3, 부록 B |
| 3. (추가) 아이템 2 | §6.2·§6.3(코드 내 알람·마스터, 불일치 유형), §7.4 점검 Tool |
| 4. 확인 방법 — 평가셋·맞는 결과·테스트셋·함정 목록 | §6.8, §9, `agent/bench/traps.md` |

**일반 양식**

| 일반 양식 항목 | 본 문서 위치 |
|---|---|
| 과제명 / 배경 / 목적 | §1.1 ~ §1.3 |
| 현황 및 문제점 | §2 |
| 목표 / KPI / 기대효과 | §3 |
| 추진 범위 | §1.4 |
| 대상 시스템 / 데이터 | §4 ~ §6 |
| 추진 내용 (기술 방안) | §7 |
| 요구사항 | §8 |
| 평가 / 검증 계획 | §9 |
| 기술 스택 / 환경 | §10, §7.7 |
| 보안 / 데이터 보호 | §7.8, §8.2 |
| UI / 오픈소스 라이선스 | §7.9 |
| 추진 단계 | §11 |
| 산출물 | §12 |
| 리스크 | §13 |
| 결정·협조 사항 | §14 |
