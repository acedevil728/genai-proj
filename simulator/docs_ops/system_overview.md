# Photo 공정 데이터 수집·처리 시스템 개요

최종 수정: 2026-10-02, 작성: 운영팀(가명)

## 1. 시스템 목적

- FAB1 Photo 공정(Track·Scanner) 설비가 남기는 공정 데이터를 수집·파싱해 RV 로 발행하고, 수신 측에서 기준정보 매핑·Spec 판정 후 DB 에 저장한다.
- 저장된 데이터는 공정 모니터링, Spec Out 통보, 시간·일 단위 집계에 쓰인다.
- 운영자는 WPF 모니터링 UI 로 처리 현황·알람을 조회하고 수동 재처리를 요청한다.

## 2. 모듈 구성

| 모듈 | 이름 | 언어 | 역할 | 알람 대역 |
|---|---|---|---|---|
| COL | File Collector | Java | FTP 다운로드, 설비 HTTP(EDI) 호출, SSH 원격 명령으로 원천 데이터 수집. 재시도·파일 안정화 확인, 수집 이력 기록 | 1xxx |
| PRS | Parser | Java | CSV / XML / 고정길이 로그를 인터페이스 스펙(TB_INTERFACE, TB_INTERFACE_FIELD)대로 파싱·검증 | 2xxx |
| SND | RV Publisher | Java | 파싱 결과를 RV subject 로 발행, subject 별 SEQ_NO 부여, 송신 이력 기록, 재전송 요청 처리 | 3xxx |
| PRC | Data Processor | Java | RV 구독 → 시퀀스 검증 → Recipe/Reticle/Cell 매핑 → Spec 판정 → 저장, 집계 배치, UI 용 REST API | 4xxx |
| UI | Monitoring UI | C# (WPF) | 처리 현황·알람 조회, 수동 재처리 요청 (운영자 PC: OPS-PC-01~03) | 5xxx |
| MON | Resource Monitor | Java | 서버 CPU·메모리·swap, 워커 프로세스 상태(기동/종료/OOM/재기동/hang), DB 세션 감시 | 6xxx |
| COM | Common Library | Java | 알람 발생(AlarmManager), RV Transport 래퍼, DB 커넥션 풀, 설정 로딩, 로깅 | 9xxx |

- 알람 코드 형식: `{모듈}-{레벨}-{번호}` (레벨 F/E/W/I). 예) `COL-E-1003`
- COL·PRS·SND·PRC 는 서버당 16개 워커 프로세스로 동작한다. 작업(파일/Lot)은 워커에 나뉘어 할당된다.

## 3. 데이터 흐름

```
[Track/Scanner 원천 FTP 서버]   [Track 설비 PC (EDI/SSH)]
          │ CSV / XML                 │ JSON / 고정길이 LOG
          ▼                           ▼
     [COL 수집]  PHT-COL-01 (Track 계열) / PHT-COL-02 (Scanner 계열)
          │  로컬 저장: /data/pht/collect
          ▼
     [PRS 파싱]  PHT-PRS-01 / PHT-PRS-02
          │  파싱 결과 DB 저장 (TXID 단위)
          ▼
     [SND 발행]  PHT-SND-01  ══ RV (service 7500, multicast ;239.10.21.1) ══▶
          │       FAB1.PHT.{TRK|SCN}.{SUMMARY|RESULT|EVENT}
          ▼
     [PRC 수신·처리]  PHT-PRC-01 (PRIMARY: 수신·처리) / PHT-PRC-02 (STANDBY: 수신 이력·seq 검사만)
          │  기준정보 매핑 → Spec 판정 → 저장 → 집계 배치
          ▼
       [Oracle DB  PHTOPS]  ◀── [MON 리소스·세션 감시]
          ▲
     [PrcApiServer PHT-PRC-01:8090] ◀── [WPF UI (OPS-PC-01~03)]

모든 모듈 앱 로그·알람 → Splunk (index=pht_app)
모든 모듈 알람 → RV FAB1.PHT.ALARM.{MODULE} 브로드캐스트 + TB_ALARM_HIST 저장
```

- 상관 키: **LOT_ID** (모든 로그·이력·RV 메시지에 포함). 보조 키: `EQP_ID`+파일명, `TXID`(파일 1건 처리 단위, 예 `TX20260915091022-0457`), `SEQ_NO`(RV 메시지 단위).

## 4. 서버 목록

| 서버 ID | 역할 | IP | CPU 코어 | 메모리(GB) | swap(GB) | 워커 프로세스 수 | RV daemon |
|---|---|---|---|---|---|---|---|
| PHT-COL-01 | COL (Track 계열 수집) | 10.10.21.11 | 16 | 64 | 16 | 16 | tcp:7500 |
| PHT-COL-02 | COL (Scanner 계열 수집) | 10.10.21.12 | 16 | 64 | 16 | 16 | tcp:7500 |
| PHT-PRS-01 | PRS | 10.10.21.21 | 32 | 128 | 32 | 16 | tcp:7500 |
| PHT-PRS-02 | PRS | 10.10.21.22 | 32 | 128 | 32 | 16 | tcp:7500 |
| PHT-SND-01 | SND | 10.10.21.31 | 16 | 64 | 16 | 16 | tcp:7500 |
| PHT-PRC-01 | PRC PRIMARY (+ UI 용 API 서버) | 10.10.21.41 | 32 | 128 | 32 | 16 | tcp:7500 |
| PHT-PRC-02 | PRC STANDBY (+ 집계 배치) | 10.10.21.42 | 32 | 128 | 32 | 16 | tcp:7500 |
| PHT-MON-01 | MON | 10.10.21.51 | 8 | 32 | 8 | 2 | tcp:7500 |

- PRC 역할(`prc.role`): PHT-PRC-01 = PRIMARY (RV 수신 + 기준정보 매핑·판정·저장), PHT-PRC-02 = STANDBY (같은 subject 를 multicast 로 수신해 수신 이력·seq 검사만 수행, 집계 배치 실행). PRC-01 장애 시 `prc.role` 변경으로 수동 전환. 상세는 `rv_operation_guide.md`.
- 워커 프로세스 ID: `{모듈 소문자}-p01` ~ `-p16` (예: `col-p01`, `prs-p07`, `prc-p16`).
- MON: 각 서버에 `mon-agent`, PHT-MON-01 에 `mon-db`(DB 세션 감시) 가 추가로 동작.
- 서버 리소스 기준은 `server_resource_guide.md` 참고.

## 5. 설비·Litho Cell

| Cell | Track (Coater/Developer) | Scanner (노광기) |
|---|---|---|
| LC01 | PHT-TRK-01 | PHT-SCN-01 |
| LC02 | PHT-TRK-02 | PHT-SCN-02 |
| LC03 | PHT-TRK-03 | PHT-SCN-03 |
| LC04 | PHT-TRK-04 | PHT-SCN-04 |

| 구분 | 벤더 | 모델 | 기준 SW |
|---|---|---|---|
| Track | VENDOR_A | TRK-MODEL-X | 5.2.x |
| Scanner | VENDOR_B | SCN-MODEL-K | 3.8.x |

- 같은 Lot 이 Track(코팅) → Scanner(노광) → Track(PEB·현상) 순서로 Cell 안에서 이동한다.
- 운영 Product: P0231, P0418, P0522, P0607 / Layer: CT, M1, V1, M2
- Recipe ID 규칙: `PH-{PRODUCT}-{LAYER}-{NN}` (예: `PH-P0231-M1-03`). Recipe ID 는 민감 정보로 분류되어 외부 반출 시 마스킹한다.

## 6. 원천 시스템 및 수집 담당

| 구분 | 원천 | 수집 방식 | 수집 서버 |
|---|---|---|---|
| Track Summary (TRK_SUM) | `trk-src.fab1.local` (FTP, 계정 trkftp) | FTP / CSV | PHT-COL-01 |
| Track 파라미터 (TRK_EDI) | Track 설비 PC (HTTP 8081) | HTTP EDI / JSON | PHT-COL-01 |
| Track 이벤트 (TRK_EVT) | Track 설비 PC (SSH, 계정 phtcol) | SSH 원격 명령 / 고정길이 | PHT-COL-01 |
| Scanner 결과 (SCN_RES) | `scn-src.fab1.local` (FTP, 계정 scnftp) | FTP / XML | PHT-COL-02 |
| Scanner 이벤트 (SCN_EVT) | `scn-src.fab1.local` (FTP, 계정 scnftp) | FTP / XML (대용량) | PHT-COL-02 |

- 인터페이스 상세: `interface_spec_track.md`, `interface_spec_scanner.md`
- 수집 설정·재시도 정책: `collection_guide.md`

## 7. API 서버

- PrcApiServer: **PHT-PRC-01 : 8090** (`api.port=8090`). UI 의 조회·재처리 요청을 받는다.
- PHT-PRC-01 재기동 시 UI 가 일시적으로 API 에 연결하지 못한다 (UI-E-5001 발생 가능).

## 8. Splunk 로그

| 항목 | 값 |
|---|---|
| index | `pht_app` |
| sourcetype | `pht:col`, `pht:prs`, `pht:snd`, `pht:prc`, `pht:ui` |
| RV advisory | `sourcetype=pht:rv` |
| 리소스·프로세스 상태 | `sourcetype=pht:mon` |

앱 로그 양식 (logback 패턴 `%d %-5level [서버] [프로세스] [클래스:라인] 메시지`):
```
2026-09-15 09:10:23.456 ERROR [PHT-PRS-02] [prs-p07] [CsvSummaryParser:142] ALARM code=PRS-E-2005 lot=L2609150A eqp=PHT-TRK-03 wafer=07 txid=TX20260915091022-0457 file=TRK03_SUM_20260915_0910.csv size=48213 msg="..."
```
- 알람 라인은 `ALARM` 키워드와 `code=`, `lot=`, `eqp=`, `txid=` 등 키-값을 포함한다.
- 검색 예: `index=pht_app sourcetype=pht:prs "ALARM" lot=L2609150A`

## 9. DB

| 항목 | 값 |
|---|---|
| DBMS | Oracle (RAC) |
| 서비스명 | PHTOPS |
| 접속 URL | `jdbc:oracle:thin:@//phtdb-scan.fab1.local:1521/PHTOPS` |
| 앱 계정 | PHT_APP (COL/PRS/SND/PRC/MON) |
| 조회 계정 | PHT_RO (운영 조회·분석용, 읽기 전용) |

- 주요 기준정보: TB_EQUIPMENT, TB_SERVER, TB_INTERFACE, TB_INTERFACE_FIELD, TB_RV_SUBJECT, TB_RECIPE, TB_RECIPE_SPEC, TB_RETICLE, TB_ALARM_MASTER, TB_CONFIG
- 주요 이력: TB_ALARM_HIST, TB_ACTION_HIST, TB_FILE_COLLECT_HIST, TB_PARSE_HIST, TB_RV_SEND_HIST, TB_RV_RECV_HIST, TB_PROCESS_HIST, TB_SERVER_RESOURCE_HIST, TB_PROC_STATUS_HIST, TB_DB_SESSION_HIST, TB_DB_POOL_HIST, TB_LOT_HIST, TB_WAFER_SUMMARY, TB_BATCH_JOB_HIST, TB_MASTER_CHANGE_HIST
- 계정·풀·점검 일정: `db_operation_guide.md`

## 10. 관련 문서

| 문서 | 내용 |
|---|---|
| interface_spec_track.md | Track 인터페이스 (TRK_SUM / TRK_EDI / TRK_EVT) |
| interface_spec_scanner.md | Scanner 인터페이스 (SCN_RES / SCN_EVT) |
| rv_operation_guide.md | RV subject, advisory, 재전송 절차 |
| alarm_action_manual.md | 알람별 확인·조치 |
| batch_schedule.md | 배치 작업 일정 |
| collection_guide.md | 수집 설정, 재시도, EDI 운영 지침 |
| server_resource_guide.md | 서버 리소스 임계값과 판단 기준 |
| db_operation_guide.md | DB 계정·세션·정기 점검 |
