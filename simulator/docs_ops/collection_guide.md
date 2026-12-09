# 수집(COL) 운영 가이드

최종 수정: 2026-09-08, 작성: 운영팀(가명)

## 1. 수집 담당과 주기

| IF | 수집 서버 | 방식 | 원천 | 주기 |
|---|---|---|---|---|
| TRK_SUM | PHT-COL-01 | FTP | `trk-src.fab1.local` (trkftp) | 1분 폴링 (파일은 5분마다 생성) |
| TRK_EDI | PHT-COL-01 | HTTP EDI | 설비 PC `trk0n-eqp.fab1.local:8081` | Lot 종료 확인 시 Lot 단위 |
| TRK_EVT | PHT-COL-01 | SSH | 설비 PC (phtcol) | 매시 정각, 직전 1시간 |
| SCN_RES | PHT-COL-02 | FTP | `scn-src.fab1.local` (scnftp) | 1분 폴링 |
| SCN_EVT | PHT-COL-02 | FTP | `scn-src.fab1.local` (scnftp) | 매시 정각, 직전 1시간 |

- 각 COL 서버는 16 워커(col-p01~p16)로 수집한다. 인터페이스·설비 조합은 해시로 워커에 고정 배정된다.
- 수집 파일은 `local.store.path` (`/data/pht/collect`) 아래 `{IF}/{yyyymmdd}/` 에 저장된 뒤 PRS 로 넘어간다.
- 수집 결과는 TB_FILE_COLLECT_HIST 에 기록 (ATTEMPT_CNT 1~3, ELAPSED_MS, RESULT, ERR_MSG).

## 2. 설정 키 (application-col.properties)

| 키 | 값 | 설명 |
|---|---|---|
| collect.retry.count | 2 | 재시도 횟수 (최초 1회 제외) |
| collect.retry.backoff.ms | 3000 | 재시도 간 대기 |
| ftp.timeout.sec | 120 | FTP 기본 타임아웃 |
| ftp.large.timeout.sec | 600 | 대용량 FTP 기본 타임아웃 |
| ftp.passive | true | FTP passive 모드 |
| file.stable.wait.sec | 30 | 파일 안정화 대기 기본값 |
| edi.timeout.sec | 10 | EDI HTTP 타임아웃 |
| edi.endpoint.template | `http://{eqpHost}:8081/edi/v1/lots/{lotId}/params` | EDI 주소 |
| ssh.timeout.sec | 300 | SSH 명령 타임아웃 |
| ssh.user | phtcol | SSH 계정 |
| ssh.cmd.trk.event | `/opt/eqp/bin/export_evt.sh --hour {hour}` | Track 이벤트 추출 명령 |
| local.store.path | /data/pht/collect | 로컬 저장 경로 |

- 설정 파일 값은 **기본값**이다. 인터페이스별 타임아웃·재시도·안정화 대기는 DB `TB_INTERFACE` 값이 우선한다.

## 3. 인터페이스별 기준 (TB_INTERFACE)

| IF | COLLECT_METHOD | FORMAT | TIMEOUT_SEC | RETRY_CNT | STABLE_WAIT_SEC | SPEC_VERSION |
|---|---|---|---|---|---|---|
| TRK_SUM | FTP | CSV | 120 | 2 | 30 | TRK-SUM-2.3 |
| TRK_EDI | HTTP | JSON | 10 | 2 | 0 (해당 없음) | TRK-EDI-1.1 |
| TRK_EVT | SSH | FIXED | 300 | 2 | 30 | TRK-EVT-1.4 |
| SCN_RES | FTP | XML | 600 | 2 | 30 | SCN-RES-4.2 |
| SCN_EVT | FTP | XML | 1800 | 2 | 30 | SCN-EVT-2.0 |

- TB_INTERFACE 는 설비별 행(IF_ID 예: `TRK01_SUM`, `SCN03_EVT`)으로 관리되며 같은 IF 종류는 같은 값을 쓴다.
- 값 변경 시 TB_MASTER_CHANGE_HIST 에 기록하고 다음 수집 주기부터 적용된다.

## 4. 재시도 정책

- **최초 1회 + 재시도 2회 = 총 3회** 시도. 재시도 사이 3초 대기.
- 재시도할 때마다 W 알람, 3회 모두 실패하면 E 알람.

| 방식 | 재시도 W | 소진 E | 비고 |
|---|---|---|---|
| FTP | COL-W-1002 | COL-E-1003 | cause 에 FTP 응답(예: `530 Login incorrect`, `421`) 포함 |
| HTTP EDI | COL-W-1102 | COL-E-1103 | 타임아웃·연결 거부·5xx |
| SSH | - | COL-E-1201 / COL-W-1202 / COL-E-1203 | 명령 실패 / 타임아웃 / 인증 실패 |

- 재수집: UI [수집 이력] → 파일 선택 → [재수집] 또는 다음 주기 자동 재시도(원천에 파일이 남아 있는 경우).

## 5. EDI 운영 지침

- 설비 EDI 는 원래 불안정하다. **COL-W-1102 는 일상적으로 발생**하며, 3회 안에 성공하면 조치하지 않는다.
- **같은 설비에서 COL-E-1103 이 30분 이상 연속**이면 설비 EDI 서비스 장애로 보고 설비 담당에게 **EDI 서비스 점검을 요청**한다.
- **단발성 COL-E-1103** 은 다음 주기 재수집 결과를 확인한다 (재수집 성공 시 조치 불필요).
- 여러 설비에서 동시에 실패하면 설비 문제가 아니라 COL-01 서버·네트워크 쪽을 먼저 본다.
- 확인 SQL (설비별 최근 2시간 EDI 결과):
```sql
SELECT SUBSTR(IF_ID, 1, 5) AS EQP, RESULT, COUNT(*) AS CNT, MAX(ATTEMPT_CNT) AS MAX_ATTEMPT
  FROM TB_FILE_COLLECT_HIST
 WHERE COLLECT_METHOD = 'HTTP' AND COLLECT_DT >= SYSDATE - 2/24
 GROUP BY SUBSTR(IF_ID, 1, 5), RESULT
 ORDER BY 1, 2;
```

## 6. 대용량 파일 수집

- SCN_EVT 는 시간당 **100MB ~ 5GB**. FTP 전송 속도는 **평균 3~4MB/s** 를 기준으로 타임아웃을 산정한다.
  - 5GB ÷ 3MB/s ≈ 1,700초 → TIMEOUT_SEC = 1800
  - SCN_RES 는 수 MB 수준이나 원천 서버 부하를 고려해 600초
- 전송 중 끊기면 로컬 크기 ≠ 원격 크기로 COL-W-1011(부분 다운로드) 후 재수집한다.
- 대용량 수집이 길어져 다음 주기와 겹치면 해당 주기를 건너뛴다 (COL-W-1301).

### 파일 안정화 대기 (STABLE_WAIT_SEC)

- 원천 서버가 **파일을 아직 쓰는 중인지** 확인하는 용도. 크기를 확인하고 STABLE_WAIT_SEC 만큼 기다린 뒤 다시 확인해 같으면 수집한다.
- 크기가 계속 변하면 COL-W-1020 을 내고 다음 주기에 다시 본다.
- 기본 30초. **0 으로 두면 안 된다** (확인 없이 쓰는 중인 파일을 가져가 잘린 파일이 파싱될 수 있음).

## 7. SSH 수집

- JSch 사용, `StrictHostKeyChecking=yes`. COL-01 의 `~phtcol/.ssh/known_hosts` 에 등록된 호스트 키만 허용한다.
- 원격 명령은 설비 PC 의 임시 디렉터리에 추출·압축 파일을 만든 뒤 COL 이 가져오고 원격 파일을 지운다. 설비 PC 임시 디렉터리가 차면 가져오기 실패로 보고된다.
- **설비 PC 교체·OS 재설치 시 known_hosts 갱신 절차**:
  1. 설비 담당이 교체 일정·대상 호스트 공유
  2. 보안팀에 호스트 키 변경 승인 요청
  3. 승인 후 COL-01 에서 `ssh-keyscan -t rsa trk0n-eqp.fab1.local` 로 새 키 확인 → 지문을 설비 담당과 대조
  4. known_hosts 의 기존 키 삭제 후 새 키 등록
  5. 다음 정시 수집 결과 확인
- 승인 없이 `StrictHostKeyChecking=no` 로 바꾸지 않는다.

## 8. 원천 FTP 계정

| 계정 | 원천 | 사용 서버 |
|---|---|---|
| trkftp | trk-src.fab1.local | PHT-COL-01 |
| scnftp | scn-src.fab1.local | PHT-COL-02 |

- 보안 정책상 비밀번호는 **180일마다** 원천 시스템 담당이 변경한다.
- 변경 시 COL 설정의 FTP 비밀번호(암호화 저장)를 **동시에 갱신**해야 한다. 갱신 후 다음 수집 주기 결과를 확인한다.
- 원천 시스템 담당이 변경 1주 전 운영팀에 일정을 공지한다.

## 9. 점검 체크리스트

| 항목 | 방법 |
|---|---|
| 로컬 디스크 | `df -h /data/pht/collect` (80% 이상이면 정리) |
| 수집 실패 현황 | TB_FILE_COLLECT_HIST RESULT='FAIL' 최근 1시간 |
| 원천 접속 | `ftp trk-src.fab1.local` / `curl -m 10 http://trk01-eqp.fab1.local:8081/edi/v1/health` |
| Splunk | `index=pht_app sourcetype=pht:col "ALARM"` |
