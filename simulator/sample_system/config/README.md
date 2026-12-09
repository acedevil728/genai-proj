# 설정 파일 (sample_system/config)

Photo 공정 모니터링 시스템 백엔드(Java) 모듈 설정이다.

## 파일 구성

| 파일 | 대상 | 내용 |
|---|---|---|
| `application-common.properties` | 전 모듈 | DB 접속·커넥션 풀, RV service/network/daemon, 알람 subject·중복 억제 간격, 워커 프로세스 수·힙 |
| `application-col.properties` | COL | 재시도 횟수·간격, FTP/EDI/SSH 기본 타임아웃, 파일 안정화 대기, 로컬 저장 경로 |
| `application-prs.properties` | PRS | 대용량 파일 기준, 파싱 지연 기준, 워커 할당 방식, 지원 Scanner schemaVersion |
| `application-snd.properties` | SND | RV 메시지 최대 크기, 발행 지연 기준, 송신 큐 경고 기준, 시퀀스 저장 경로 |
| `application-prc.properties` | PRC | 무수신 경고 기준, 집계 배치 서버·커밋 단위, Lock 대기, UI용 API 포트 |
| `application-mon.properties` | MON | 리소스 샘플 주기·임계값·재알람 간격, 프로세스 hang/GC 기준, DB 세션 모니터 기준 |
| `batch-schedule.properties` | PRC, MON | 배치 job 별 cron(Quartz 형식)·실행 서버 |
| `logback.xml` | 전 모듈 | 로그 패턴 (`common/src/main/resources` 에서 관리) |

UI(WPF) 설정은 이 폴더가 아니라 `sample_system/csharp/PhotoMonitorUI/appsettings.json` 에 있다
(API 주소 `http://PHT-PRC-01:8090`, 타임아웃, 갱신 주기, 재처리 최대 Lot 수).

## 값의 우선순위

`ConfigLoader` 는 아래 순서로 읽고, 뒤에 읽은 값이 앞의 값을 덮어쓴다.

1. `application-common.properties`
2. `application-{module}.properties`
3. DB `TB_CONFIG` — `MODULE`, `SERVER_ID` 가 자기 모듈·서버와 일치하는 행 (`CFG_KEY`, `CFG_VALUE`)

서버별 예외 값(특정 서버만 풀 크기를 늘리는 경우 등)은 파일을 서버마다 따로 두지 않고 **`TB_CONFIG` 에만** 넣는다.
따라서 실제 동작 값을 확인할 때는 파일과 함께 `TB_CONFIG` 와 변경 이력(`TB_MASTER_CHANGE_HIST`)을 같이 봐야 한다.

## 인터페이스별 값은 DB TB_INTERFACE

수집·파싱 동작 중 인터페이스(설비 × 데이터 종류)마다 다른 값은 설정 파일이 아니라 DB `TB_INTERFACE` 에서 읽는다.

| 항목 | TB_INTERFACE 컬럼 | 파일 기본값 키 |
|---|---|---|
| 타임아웃(초) | `TIMEOUT_SEC` | `ftp.timeout.sec`, `ftp.large.timeout.sec`, `edi.timeout.sec`, `ssh.timeout.sec` |
| 재시도 횟수 | `RETRY_CNT` | `collect.retry.count` |
| 파일 안정화 대기(초) | `STABLE_WAIT_SEC` | `file.stable.wait.sec` |
| 필드 수 | `FIELD_COUNT` (+ `TB_INTERFACE_FIELD`) | - |
| 스펙 버전 | `SPEC_VERSION` | - |

- 파일의 값은 `TB_INTERFACE` 컬럼이 비어 있을 때만 쓰는 **기본값**이다.
- 예: `file.stable.wait.sec=30` 이어도 해당 인터페이스의 `STABLE_WAIT_SEC` 가 0 이면 그 인터페이스는 0 으로 동작한다.
- 인터페이스 값 변경은 `TB_INTERFACE.UPD_DT` 와 `TB_MASTER_CHANGE_HIST` 로 추적한다.

## 기타

- `db.password` 는 파일에 평문으로 두지 않고 서버 환경변수 `PHT_DB_PASSWORD` 로 주입한다.
- 각 파일 상단의 `배포 기준` 날짜는 해당 파일이 마지막으로 운영 서버에 배포된 날짜이다.
- 설정 변경 후에는 해당 모듈 프로세스를 재기동해야 반영된다.
