# 배치 작업 일정

최종 수정: 2026-05-12, 작성: 운영팀(가명)

## 1. 배치 목록

| 작업 | 서버 | 주기 | cron | 평균 소요 | 내용 | 영향 테이블 |
|---|---|---|---|---|---|---|
| AGG_HOURLY | PHT-PRC-02 | 매시 05분 | `5 * * * *` | 약 6분 | 직전 1시간 Wafer 판정 결과를 설비·Recipe·파라미터별로 시간 집계 | 읽기: TB_WAFER_SUMMARY, TB_LOT_HIST / 쓰기: TB_AGG_HOURLY |
| AGG_DAILY | PHT-PRC-02 | 매일 06:30 | `30 6 * * *` | 약 25분 | 전일 1일치 일 집계 (설비·Product·Layer·파라미터별 평균·OOS 건수) | 읽기: TB_AGG_HOURLY, TB_WAFER_SUMMARY, TB_LOT_HIST / 쓰기: TB_AGG_DAILY |
| PURGE_TMP | PHT-PRC-02 | 매일 03:00 | `0 3 * * *` | 약 3분 | 처리용 임시·작업 데이터 중 7일 경과분 삭제 | TB_PRC_WORK_TMP |
| RESOURCE_ROLLUP | PHT-MON-01 | 매시 10분 | `10 * * * *` | 약 2분 | 1분 간격 리소스 샘플을 시간 단위로 요약 (평균·최대) | 읽기: TB_SERVER_RESOURCE_HIST / 쓰기: TB_SERVER_RESOURCE_HOURLY |
| SPEC_SYNC | PHT-PRC-01 | 매일 05:00 | `0 5 * * *` | 약 4분 | 기준정보 시스템의 Recipe·Spec·Reticle 을 동기화 | TB_RECIPE, TB_RECIPE_SPEC, TB_RETICLE (변경분은 TB_MASTER_CHANGE_HIST 기록) |

- 시간 기준은 서버 로컬 시각(KST).
- 실행 결과는 TB_BATCH_JOB_HIST 에 기록된다 (JOB_NAME, SERVER_ID, START_DT, END_DT, STATUS, PROC_CNT).
- 집계 배치 실패 시 PRC-E-4020 알람이 발생한다.

## 2. 배치 등록·변경

- 배치 등록은 TB_CONFIG 의 `batch.{JOB}.cron` 키로 관리한다.

| CFG_KEY | MODULE | SERVER_ID | CFG_VALUE |
|---|---|---|---|
| batch.AGG_HOURLY.cron | PRC | PHT-PRC-02 | `5 * * * *` |
| batch.AGG_DAILY.cron | PRC | PHT-PRC-02 | `30 6 * * *` |
| batch.PURGE_TMP.cron | PRC | PHT-PRC-02 | `0 3 * * *` |
| batch.RESOURCE_ROLLUP.cron | MON | PHT-MON-01 | `10 * * * *` |
| batch.SPEC_SYNC.cron | PRC | PHT-PRC-01 | `0 5 * * *` |

- 변경 시 TB_CONFIG 수정 → 해당 서버 배치 스케줄러가 5분 안에 다시 읽는다. 변경 내역은 TB_MASTER_CHANGE_HIST 에 남긴다.
- 주기 변경은 운영팀 리뷰 후 반영한다.

## 3. 집계 배치 실행 서버

- AGG_HOURLY / AGG_DAILY 는 수신 리스너 부하를 피하려고 **PRC-02 에서만** 실행한다. `agg.batch.server` 설정으로 지정 (현재 값 `PHT-PRC-02`).
- PHT-PRC-01 은 PRIMARY(`prc.role=PRIMARY`)로 RV 수신 후 매핑·판정·저장을 처리하는 서버이고, PHT-PRC-02 는 STANDBY(수신 이력·seq 검사만)라 배치를 맡는다.
- 각 PRC 서버의 배치 모듈은 기동 시 `agg.batch.server` 값과 자기 서버 ID 를 비교해 같을 때만 집계 배치를 수행한다.
- PRC-02 장기 점검 등으로 실행 서버를 옮길 때는 `agg.batch.server` 를 바꾸고 해당 서버의 `batch.{JOB}.cron` 을 등록한다.

## 4. AGG_DAILY 처리 범위

- 기본: **전일 1일치** (D-1 00:00:00 ~ 23:59:59).
- 재집계(backfill): 기간을 지정해 수동 실행할 수 있다.

```
# PHT-PRC-02 에서 실행
/opt/pht/prc/bin/run_batch.sh AGG_DAILY --from 2026-04-01 --to 2026-04-07
```
- 기간이 길면 소요 시간이 늘어나므로 업무 시간을 피해 실행하고, 1회 7일 이내를 권장한다.
- 재집계는 지정 기간의 TB_AGG_DAILY 데이터를 지우고 다시 쌓는다.
- AGG_HOURLY 도 같은 방식으로 `--from/--to` (시간 단위, `yyyy-MM-dd HH`) 지정이 가능하다.

## 5. 시간대별 작업 일정

| 시각 | 작업 | 비고 |
|---|---|---|
| 매시 00분 | (수집) TRK_EVT / SCN_EVT 시간 수집 시작 | COL-01, COL-02 부하 |
| 매시 05분 | AGG_HOURLY | PRC-02 |
| 매시 10분 | RESOURCE_ROLLUP | MON-01 |
| 03:00 | PURGE_TMP | PRC-02 |
| 05:00 | SPEC_SYNC | PRC-01, 기준정보 캐시는 5분 안에 갱신 |
| 06:30 | AGG_DAILY | PRC-02, 06:30~07:00 경 |

- DB 정기 점검(매월 첫째 일요일 02:00~02:10)과 겹치는 배치는 없다.

## 6. 실패 시 조치

1. TB_BATCH_JOB_HIST 에서 STATUS, 소요 시간 확인.
2. Splunk `index=pht_app sourcetype=pht:prc "Aggregation batch"` 로 시작·종료·커밋 로그 확인.
3. 원인(DB 오류 등) 해소 후 같은 기간으로 재실행.
4. SPEC_SYNC 실패 시 기준정보가 갱신되지 않아 PRC-E-4010 / PRC-E-4202 가 늘어날 수 있다. 기준정보 담당과 함께 원천 상태를 확인한 뒤 수동 실행한다.

## 7. 배치 이력 조회 예

```sql
SELECT JOB_NAME, SERVER_ID, START_DT, END_DT,
       ROUND((END_DT - START_DT) * 1440, 1) AS ELAPSED_MIN, STATUS, PROC_CNT
  FROM TB_BATCH_JOB_HIST
 WHERE START_DT >= TRUNC(SYSDATE) - 7
 ORDER BY START_DT DESC;
```
