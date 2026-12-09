# SQLite ↔ Oracle 매핑

예시 환경은 SQLite, 실제 환경은 Oracle 이다. 테이블·컬럼 이름은 동일하게 유지한다.

| Oracle | SQLite | 비고 |
|---|---|---|
| VARCHAR2(n), CHAR(n) | TEXT | |
| NUMBER(p) | INTEGER | |
| NUMBER, NUMBER(p,s) | REAL | |
| DATE / TIMESTAMP | TEXT (`YYYY-MM-DD HH24:MI:SS`) | 문자열 비교로 기간 조건 가능 |
| `ALL_TAB_COMMENTS` / `ALL_COL_COMMENTS` | `TB_META_TABLE` / `TB_META_COLUMN` | 민감 컬럼 표시(SENSITIVE_YN, MASK_RULE) 포함 |

## 자주 쓰는 함수

| 용도 | Oracle | SQLite |
|---|---|---|
| 행 수 제한 | `FETCH FIRST n ROWS ONLY` | `LIMIT n` |
| 날짜 리터럴 | `TO_DATE('2026-12-01 09:00:00','YYYY-MM-DD HH24:MI:SS')` | `'2026-12-01 09:00:00'` |
| 분 더하기 | `dt + INTERVAL '10' MINUTE` | `datetime(dt, '+10 minutes')` |
| 시간 단위 절삭 | `TRUNC(dt, 'HH24')` | `strftime('%Y-%m-%d %H:00:00', dt)` |
| 날짜 차이(초) | `(b - a) * 86400` | `(julianday(b) - julianday(a)) * 86400` |
| 문자열 연결 | `a \|\| b` | `a \|\| b` |
| NULL 대체 | `NVL(a, b)` | `IFNULL(a, b)` |

## 세션 뷰

실제 환경에서 DB 세션은 `V$SESSION`, `V$TRANSACTION` 으로 조회하지만, Agent 용 읽기 전용 계정은 세션 뷰 권한이 없을 수 있다.
그래서 MON(DbSessionMonitor)이 5분마다 수집한 `TB_DB_SESSION_HIST`, `TB_DB_SESSION_STAT` 을 조회한다.
