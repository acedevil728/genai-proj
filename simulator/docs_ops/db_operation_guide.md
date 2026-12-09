# DB 운영 가이드

최종 수정: 2026-09-01, 작성: 운영팀(가명)

## 1. 접속 구조

| 항목 | 값 |
|---|---|
| DBMS | Oracle RAC (2 노드) |
| 서비스명 | PHTOPS |
| 접속 | SCAN 주소 경유 (`phtdb-scan.fab1.local:1521`), 서비스명으로 접속 |
| JDBC URL | `jdbc:oracle:thin:@//phtdb-scan.fab1.local:1521/PHTOPS` (`db.url`) |
| 앱 계정 | **PHT_APP** — COL / PRS / SND / PRC / MON 공통 |
| 조회 계정 | **PHT_RO** — 운영 조회·분석 전용 (SELECT 만) |
| 비밀번호 주입 | 설정 `db.password=${PHT_DB_PASSWORD}` (서버 환경변수, 각 서버 `/opt/pht/env/pht.env`) |

공통 커넥션 설정 (application-common.properties):

| 키 | 값 | 설명 |
|---|---|---|
| db.connect.timeout.ms | 5000 | 신규 접속 타임아웃 |
| db.pool.min | 2 | 프로세스당 최소 커넥션 |
| db.pool.max | 4 | 프로세스당 최대 커넥션 |
| db.pool.acquire.timeout.ms | 30000 | 풀에서 커넥션 얻기 대기 한도 (초과 시 COM-E-9003) |
| db.pool.reconnect.interval.ms | 10000 | 접속 실패 시 재접속 간격 |

- 각 워커 프로세스가 자기 커넥션 풀을 가진다. 풀 상태는 1분마다 `Pool status:` 로그와 TB_DB_POOL_HIST 에 남는다.

## 2. 계정 정책

| 항목 | PHT_APP | PHT_RO |
|---|---|---|
| 비밀번호 변경 주기 | **90일** | 90일 |
| 최근 변경 | **2026-08-27** | 2026-07-14 |
| 만료 후 동작 | 로그인 시 ORA-28001 (만료) | 동일 |
| 잠김 | 로그인 실패 **10회** 시 계정 잠김 (ORA-28000) | 동일 |

- 만료 전 DBA 가 운영팀에 공지한다 → 운영팀이 새 비밀번호로 **전 서버(COL 2, PRS 2, SND 1, PRC 2, MON 1) 설정을 갱신**하고 모듈을 순차 재기동한다.
- 설정 갱신은 전 서버를 같은 작업 시간에 진행하고, 갱신 후 서버별 `DB reconnected` 로그로 접속을 확인한다.
- 계정이 잠기면 PHT_APP 을 쓰는 모든 서버가 접속할 수 없다 (COM-F-9002).
- 잠김 해제는 DBA 가 한다 (`ALTER USER PHT_APP ACCOUNT UNLOCK`). 해제 전에 모든 서버의 비밀번호를 먼저 맞춘다.
- 인증 실패 시 풀은 `db.pool.reconnect.interval.ms`(10초) 간격으로 재접속을 시도한다.

## 3. 풀·세션 수 계산

| 항목 | 값 |
|---|---|
| DB 접속 모듈 서버 | 7대 (COL 2, PRS 2, SND 1, PRC 2) |
| 서버당 프로세스 | 16 |
| 프로세스당 풀 최대 | 4 |
| 최대 세션 | 7 × 16 × 4 = **448** |
| DB sessions 한도 | **600** |
| 세션 수 경고 (85%) | **510** (MON-W-6022) |
| 평시 (풀 최소 2) | 7 × 16 × 2 = 224 + MON·조회·DBA 세션 |

- 나머지 여유분은 MON(mon-db), PHT_RO 조회, DBA·백그라운드 세션용이다.
- **풀 최대값(`db.pool.max`)이나 프로세스 수(`process.count`)를 올릴 때는 이 계산을 다시 하고 DBA 승인을 받는다.** 예: 풀 최대 6 이면 7 × 16 × 6 = 672 로 한도 초과.
- 한도를 넘으면 신규 접속이 ORA-00018 / ORA-00020 으로 거부된다 (COM-E-9004).

## 4. 세션 감시 (MON DbSessionMonitor)

| 항목 | 키 | 값 |
|---|---|---|
| 점검 주기 | db.session.interval.sec | 300초 (5분) |
| 장기 세션 기준 | long.session.min | **30분** (LAST_CALL_ET ≥ 1800초) |
| 세션 수 경고 | session.warn.pct / db.session.limit | 85% / 600 |

- `mon-db`(PHT-MON-01) 가 5분마다 `V$SESSION`(GV$SESSION) 을 조회해 TB_DB_SESSION_HIST 에 저장한다.
- 알람:

| 코드 | 조건 | 확인 |
|---|---|---|
| MON-W-6020 | 장기 세션 (30분 이상 마지막 호출 후 경과) | CLIENT_SERVER / CLIENT_PROC_ID, STATUS, SQL_SUMMARY, TX_START_DT |
| MON-E-6021 | Blocking 세션 존재 | BLOCKING_SID 로 막는 세션과 대기 세션 수, 대기 중인 모듈의 Lock timeout(PRC-E-4021) |
| MON-W-6022 | 전체 세션 수 > 510 | 모듈·서버별 세션 수, 풀 설정 변경 이력 |

- INACTIVE 장기 세션은 대부분 풀의 유휴 커넥션이라 정상이다. **트랜잭션을 연 채(TX_START_DT 있음) 오래 유지되는 세션**, ACTIVE 상태로 오래 걸리는 세션을 주로 본다.

세션 스냅샷 조회 예:
```sql
SELECT SNAP_DT, SID, SERIAL_NO, CLIENT_SERVER, CLIENT_PROC_ID, MODULE, STATUS,
       LAST_CALL_SEC, SQL_SUMMARY, WAIT_EVENT, BLOCKING_SID, TX_START_DT
  FROM TB_DB_SESSION_HIST
 WHERE SNAP_DT BETWEEN :from AND :to
   AND (LAST_CALL_SEC >= 1800 OR BLOCKING_SID IS NOT NULL)
 ORDER BY SNAP_DT, LAST_CALL_SEC DESC;
```

모듈별 세션 수:
```sql
SELECT SNAP_DT, MODULE, CLIENT_SERVER, COUNT(*) AS SESS_CNT
  FROM TB_DB_SESSION_HIST
 WHERE SNAP_DT = (SELECT MAX(SNAP_DT) FROM TB_DB_SESSION_HIST)
 GROUP BY SNAP_DT, MODULE, CLIENT_SERVER
 ORDER BY SESS_CNT DESC;
```

## 5. 세션 정리(kill) 원칙

- 세션 kill 은 **반드시 DBA 협의 후 DBA 가 수행**한다. 운영팀은 직접 kill 하지 않는다.
- 운영팀이 DBA 에 전달할 정보: SID·SERIAL#, 클라이언트 서버·프로세스 ID, MODULE, 실행 SQL(SQL_ID·요약), 트랜잭션 시작 시각, 막고 있는 세션 수.
- kill 후 해당 프로세스의 처리 중 Lot 이 롤백되므로 재처리 대상을 확인한다.
- 앱 원인(커넥션 미반환 등)이 의심되면 해당 프로세스 재기동이 kill 보다 우선 검토 대상이다.

## 6. DB 정기 점검

- **매월 첫째 일요일 02:00 ~ 02:10**
- 작업: RAC 노드 순차 재기동 (패치·파라미터 반영)
- 이 시간대에는 접속 실패(COM-F-9001, ORA-12541 / ORA-03113 등)와 커넥션 획득 타임아웃 알람이 **예상된다.** 풀이 10초 간격으로 재접속하므로 점검이 끝나면 자동 회복된다.
- 점검 후 조치:
  1. 02:10 이후 COM-F-9001 이 멈췄는지 확인
  2. 02:00~02:15 사이 수집·파싱·처리 실패 건(TB_FILE_COLLECT_HIST, TB_PARSE_HIST, TB_PROCESS_HIST RESULT='FAIL') 조회
  3. 실패 건 재처리
- 점검 시간 외에 접속 실패가 나면 정기 점검과 무관하므로 즉시 DBA 에 연락한다.

## 7. ORA 오류 코드

| 코드 | 의미 | 앱 알람 | 대표 원인 / 조치 |
|---|---|---|---|
| ORA-12541 | TNS: 리스너 없음 | COM-F-9001 | 리스너 중단, 노드 재기동 → DBA |
| ORA-12170 | TNS: 접속 타임아웃 | COM-F-9001 | 네트워크 단절·방화벽 → 인프라팀 |
| ORA-03113 | 통신 채널 EOF | COM-F-9001 | 세션 도중 인스턴스 재기동·네트워크 끊김 |
| ORA-01017 | 사용자명/비밀번호 오류 | COM-F-9002 | 비밀번호 불일치 (변경 미반영) |
| ORA-28000 | 계정 잠김 | COM-F-9002 | 로그인 실패 10회 → DBA 잠김 해제 |
| ORA-28001 | 비밀번호 만료 | COM-F-9002 | 90일 경과 → 비밀번호 변경 |
| ORA-00018 | 최대 세션 수 초과 | COM-E-9004 | 세션 한도 600 초과 |
| ORA-00020 | 최대 프로세스 수 초과 | COM-E-9004 | 프로세스 한도 초과 |
| ORA-00054 | 리소스 사용 중 (NOWAIT) | PRC-E-4021 | Lock 경합 |
| ORA-30006 | 리소스 사용 중 (WAIT 시간 초과) | PRC-E-4021 | `FOR UPDATE WAIT` 대기 초과 (`lock.wait.timeout.sec`=60) |
| ORA-01722 | 숫자 변환 오류 | (SQL 오류로 각 모듈 저장 실패 알람) | 데이터 형식 문제, 원천 값 확인 |

## 8. 연락 체계

| 상황 | 연락 |
|---|---|
| 접속·인증·세션 한도 (F/E) | DBA (자동 통보) + 운영팀 당직 |
| 장기·blocking 세션 | DBA 와 협의 |
| 계정 비밀번호 변경 공지 | DBA → 운영팀 |
