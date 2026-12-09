# 운영 문서·샘플 파일 작성 규칙 (docs_ops/, sample_system/samples/)

가상 시스템의 **운영 문서**를 Markdown 으로 작성한다. Agent 가 알람 분석 중 직접 읽는 문서이며, 실제 사내 위키처럼 써야 한다.
모든 내용은 가상이다. 공통 계약 `generator/contract.py` 의 값(서버, 설비, 설정, 임계값, 배치, 알람 코드)과 **반드시 일치**해야 한다.

- **시나리오 정답을 문서에 쓰지 않는다.** 문서는 평소 운영 지식(구성, 기준, 절차)만 담는다. "S1", "시나리오" 같은 표현 금지.
- 문체: 한국어, 간결한 사내 위키체. 표와 목록 위주. 문서 맨 위에 `최종 수정: YYYY-MM-DD, 작성: 운영팀(가명)`.
- 일부 문서는 **최신화가 덜 된 내용**을 의도적으로 포함한다 (아래 "오래된 내용" 참고). 오래된 내용임을 문서에서 밝히지 않는다.

## 문서 목록과 필수 내용

### 1. `docs_ops/system_overview.md` (최종 수정 2026-10-02)
- 시스템 목적, 모듈(COL/PRS/SND/PRC/MON/UI/COM)과 역할, 데이터 흐름도(텍스트), 서버 목록(contract.SERVERS: ID·역할·IP·코어·메모리·swap·프로세스 수), 설비·Cell(contract.CELLS), 원천 FTP 서버, 수집 담당(COL-01=Track, COL-02=Scanner), API 서버(PRC-01:8090), Splunk index/sourcetype(§5.3), DB(Oracle, 서비스 PHTOPS, 계정 PHT_APP).

### 2. `docs_ops/interface_spec_track.md` (최종 수정 2026-03-05)
- 인터페이스: TRK_SUM(FTP, CSV, 5분마다 Lot 종료 시 생성), TRK_EDI(HTTP JSON, Lot 단위), TRK_EVT(SSH 원격 명령으로 시간당 이벤트 고정길이 로그 추출)
- 파일명 규칙: contract.FILE_PATTERNS
- **TRK_SUM CSV 24필드 (순서 고정, 헤더 1행)**:
  `LOT_ID, WAFER_ID, SLOT_NO, EQP_ID, RECIPE_ID, PRODUCT, LAYER, STEP_ID, COAT_START_DT, COAT_END_DT, SPIN_RPM, PR_DISPENSE_ML, SOFT_BAKE_TEMP, SOFT_BAKE_SEC, PEB_TEMP, PEB_SEC, DEV_TIME_SEC, HP_TEMP_MAX, CUP_EXH_PRESSURE, CHAMBER_TEMP, CHAMBER_HUMIDITY, FILM_THICK, FILM_UNIFORMITY, RESULT_CODE`
  각 필드 타입·단위·NULL 허용 표 작성 (FILM_THICK 단위 Å, SPIN_RPM rpm, 온도 ℃ 등)
- 스펙 버전 이력: 2.1(2024-02, 22필드) → 2.2(2025-01, CHAMBER_HUMIDITY 추가, 23필드) → **2.3(2026-03-02, FILM_UNIFORMITY 추가, 24필드)** 까지만 기재 (이후 변경은 문서에 없음 = 오래된 문서)
- TRK_EDI JSON 예시 (lotId, eqpId, params{...}), TRK_EVT 고정길이 12필드 레이아웃 (시각 14, 설비 10, 이벤트코드 6, Lot 10, Wafer 2, ... 합계 길이 명시)
- 설비 SW 버전 기준: VENDOR_A TRK-MODEL-X SW 5.2.x

### 3. `docs_ops/interface_spec_scanner.md` (최종 수정 2026-06-11)
- SCN_RES(FTP, XML, Lot 단위, 수백 KB~수 MB), SCN_EVT(FTP, 시간당 이벤트 XML, **100MB~5GB**)
- SCN_RES XML 구조: `<ScannerResult schemaVersion="4.2">` → `<Lot id product layer recipe reticle eqp startTime endTime>` → `<Wafer id slot>` 하위 `Dose, FocusOffset, Leveling, AlignResult, OverlayX, OverlayY, ShotCount, Status`(Status: PROCESSED / REJECTED)
- 스키마 버전: 4.1, 4.2 지원 (4.3 언급 없음 = 오래된 문서). 설비 SW 3.8.x 기준
- Wafer reject: Scanner 가 Alignment 실패 등으로 웨이퍼를 노광하지 않고 반출하면 `Status=REJECTED` 로 기록되고 SCN_EVT 에 `WAFER_REJECT` 이벤트가 남는다. 이 경우 Track Summary 와 웨이퍼 수가 다를 수 있다.

### 4. `docs_ops/rv_operation_guide.md` (최종 수정 2026-07-20)
- contract.RV_SUBJECTS 표, service/network/daemon, 메시지 필드(LOT_ID, TXID, SEQ_NO, ...)
- non-buffered 특성: 송신 성공 ≠ 수신 보장, multicast 로 PRC-01·PRC-02 둘 다 수신(Lot 해시로 처리 서버 분담, 수신 이력은 둘 다 기록)
- advisory 종류와 의미: `_RV.ERROR.SYSTEM.DATALOSS.INBOUND.BCAST`, `_RV.WARN.SYSTEM.CLIENT.SLOWCONSUMER`, `_RV.INFO.SYSTEM.HOST.STATUS` 등, 수신 큐 한도(`rv.pending.msg.limit`=200)
- 수신 처리가 늦어지는 원인 예시(수신 서버 CPU 부하, DB 지연)와 확인 방법 (TB_RV_SEND_HIST 와 TB_RV_RECV_HIST 대조 SQL 예시)
- 재전송 절차: UI 재처리 → `FAB1.PHT.CTRL.REPROCESS` → SND 재발행. **재전송 요청은 한 번에 Lot 50건 이하로 나눠서** (대량 요청 시 송신 큐 적체)

### 5. `docs_ops/alarm_action_manual.md` (최종 수정 2025-09-30)
- 주요 알람 30개 내외: 코드, 의미, 확인 순서, 조치. contract.ALARMS 의 master 정보를 참고하되 운영자 노하우 문장으로.
- **오래된 내용 포함**(문서에서 오래됐다고 밝히지 말 것):
  - 수집 재시도 횟수를 "재시도 1회"로 기재 (현재는 2회)
  - EDI 타임아웃 5초로 기재 (현재 10초)
  - Dead 알람 `COL-E-1004`, `PRS-W-2008` 항목이 남아 있음
  - 폐기된 서버 `PHT-PRC-03` 언급
  - DB 알람(COM-F-9001/9002, COM-E-9003/9004, MON-W-6020~6022)은 간단히만 있음 (상세는 db_operation_guide 참조)
- 미등록 알람(contract 에서 master=None)은 넣지 않는다.

### 6. `docs_ops/batch_schedule.md` (최종 수정 2026-05-12)
- contract.BATCHES 표 (작업, 서버, 주기, 평균 소요, 내용, 영향 테이블)
- "AGG_HOURLY / AGG_DAILY 는 수신 리스너 부하를 피하려고 **PRC-02 에서만** 실행한다. `agg.batch.server` 설정으로 지정" 문장 포함
- "배치 등록은 TB_CONFIG 의 `batch.{JOB}.cron` 키로 관리" + 중복 등록 시 동시 실행 방지 장치가 없다는 사실은 **쓰지 않는다**
- AGG_DAILY 는 기본 전일 1일치 처리, 재집계(backfill) 시 기간 지정 가능

### 7. `docs_ops/collection_guide.md` (최종 수정 2026-09-08)
- 수집 방식별(FTP/HTTP EDI/SSH) 설정 키와 값(contract.CONFIG_KEYS col), 인터페이스별 타임아웃(TB_INTERFACE.TIMEOUT_SEC: TRK_SUM 120, TRK_EDI 10, TRK_EVT 300, SCN_RES 600, SCN_EVT 1800)
- 재시도 정책: 최초 1회 + 재시도 2회(총 3회), 재시도마다 W 알람, 소진 시 E 알람
- **EDI 운영 지침**: EDI 는 불안정해서 COL-W-1102 는 일상적으로 발생. 3회 안에 성공하면 조치 불필요. 같은 설비에서 COL-E-1103 이 30분 이상 연속이면 설비 EDI 서비스 점검 요청. 단발성 1103 은 다음 주기 재수집 확인
- 대용량 파일: SCN_EVT 는 시간당 100MB~5GB, FTP 전송 속도 평균 3~4MB/s 기준으로 타임아웃 산정. 파일 안정화 대기(`STABLE_WAIT_SEC` 기본 30초)는 원천 서버가 파일을 쓰는 중인지 확인하는 용도 — 0 으로 두면 안 됨
- SSH: `StrictHostKeyChecking=yes`, 설비 PC 교체·OS 재설치 시 known_hosts 갱신 절차(보안팀 승인 후 `ssh-keyscan`)
- 원천 FTP 계정(trkftp/scnftp) 비밀번호는 보안 정책상 **180일마다** 원천 시스템 담당이 변경, 변경 시 COL 설정(암호화 저장) 동시 갱신 필요

### 8. `docs_ops/server_resource_guide.md` (최종 수정 2026-08-19)
- 서버·프로세스 구성(서버당 16 워커, 힙 12GB), 프로세스 ID 규칙(col-p01…, prs-p01…)
- 임계값: CPU 80% 연속 2회(1분 샘플), 메모리 90%, swap 메모리 대비 10%, GC pause 5초
- 판단 기준: 정시 수집 등으로 **1~3분 이내 CPU 초과 후 회복**은 정상 범위(조치 불필요). 10분 이상 지속, 처리 지연 알람 동반 시 확인
- 대용량 파일: PRS 는 파일 전체를 메모리에 올려 파싱 → 1GB 이상 파일 여러 건이 같은 서버에 몰리면 메모리 부족·swap. 현재 할당은 라운드로빈(크기 미고려)이라는 사실과 "동시 대용량 처리 2건 이하 권장" 지침
- OOM 발생 시: ProcessWatcher 가 자동 재기동, 처리 중이던 Lot 은 재처리 필요(TB_PROC_STATUS_HIST.CUR_LOT_ID 확인)

### 9. `docs_ops/db_operation_guide.md` (최종 수정 2026-09-01)
- 접속 구조: Oracle RAC, 서비스 PHTOPS, scan 주소(값 제외 가능), 앱 계정 PHT_APP / 조회 계정 PHT_RO
- 계정 정책: **PHT_APP 비밀번호 변경 주기 90일, 최근 변경 2026-08-27**, 만료 후 로그인 실패 10회 시 계정 잠김(ORA-28000). 만료 전 DBA 공지 → 운영팀이 전 서버 설정 갱신
- 풀·세션 계산: 서버 7대(COL 2, PRS 2, SND 1, PRC 2) × 프로세스 16 × 풀 최대 4 = 448 ≤ DB sessions 한도 600. 경고 85%(510). **풀 최대값을 올릴 때는 이 계산을 다시 하고 DBA 승인 필요**
- 장기 세션 기준 30분, blocking 세션 감시(MON DbSessionMonitor, 5분 주기, TB_DB_SESSION_HIST)
- **DB 정기 점검: 매월 첫째 일요일 02:00~02:10** (RAC 노드 순차 재기동, 이 시간대 접속 실패 알람은 예상됨, 점검 후 실패 건 재처리)
- 세션 정리(kill) 는 반드시 DBA 협의 후 DBA 가 수행. 운영팀은 대상 SID·클라이언트·SQL 정보를 전달
- ORA 코드 표: 12541, 12170, 03113, 01017, 28000, 28001, 00018, 00020, 00054, 30006, 01722

## 샘플 파일 `sample_system/samples/` (작은 실제 예시)
- `TRK01_SUM_20261201_0910.csv` — 헤더 + 5행 (Lot L2612010A, 24필드, Recipe ID `PH-P0231-M1-03`)
- `SCN01_RES_L2612010A.xml` — schemaVersion 4.2, 웨이퍼 3장 (그중 1장 REJECTED 아님, 모두 PROCESSED)
- `TRK01_EVT_20261201_0900.log` — 고정길이 10줄
- `SCN01_EVT_20261201_0900.xml` — 이벤트 10개 정도의 축약본
- `TRK01_EDI_L2612010A.json`
- `README.md` — "실제 파일은 크기가 크므로 축약 샘플만 둔다" 설명
