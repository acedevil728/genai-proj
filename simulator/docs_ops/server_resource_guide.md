# 서버 리소스 운영 가이드

최종 수정: 2026-08-19, 작성: 운영팀(가명)

## 1. 서버·프로세스 구성

| 서버 | 역할 | 코어 | 메모리 | swap | 워커 | 프로세스 ID |
|---|---|---|---|---|---|---|
| PHT-COL-01 | COL | 16 | 64GB | 16GB | 16 | col-p01 ~ col-p16 |
| PHT-COL-02 | COL | 16 | 64GB | 16GB | 16 | col-p01 ~ col-p16 |
| PHT-PRS-01 | PRS | 32 | 128GB | 32GB | 16 | prs-p01 ~ prs-p16 |
| PHT-PRS-02 | PRS | 32 | 128GB | 32GB | 16 | prs-p01 ~ prs-p16 |
| PHT-SND-01 | SND | 16 | 64GB | 16GB | 16 | snd-p01 ~ snd-p16 |
| PHT-PRC-01 | PRC | 32 | 128GB | 32GB | 16 | prc-p01 ~ prc-p16 |
| PHT-PRC-02 | PRC | 32 | 128GB | 32GB | 16 | prc-p01 ~ prc-p16 |
| PHT-MON-01 | MON | 8 | 32GB | 8GB | 2 | mon-agent, mon-db |

- 워커 수 `process.count=16`, 워커당 최대 힙 `process.max.heap.mb=12288` (**12GB**).
- 프로세스 ID 는 서버 안에서만 유일하다. 알람·이력을 볼 때 항상 **서버 ID + 프로세스 ID** 로 식별한다.
- `mon-agent` 는 모든 서버에서 리소스를 샘플링한다. `mon-db` 는 PHT-MON-01 에서만 DB 세션을 감시한다.
- 워커 상태 변화(START/STOP/RESTART/OOM/HANG)는 TB_PROC_STATUS_HIST 에 기록된다 (HEAP_USED_MB, CUR_LOT_ID, CUR_FILE, CUR_FILE_SIZE 포함).

## 2. 임계값 (application-mon.properties)

| 항목 | 키 | 값 | 알람 |
|---|---|---|---|
| 샘플 간격 | sample.interval.sec | 60초 | - |
| CPU | cpu.warn.pct / cpu.warn.consecutive | **80% 연속 2회** (1분 샘플) | MON-W-6001 |
| 메모리 | mem.warn.pct | 90% | MON-W-6003 |
| swap | swap.warn.pct | **메모리 대비 10%** | MON-W-6002 |
| 프로세스 hang | hang.sec | 300초 heartbeat 없음 | MON-W-6012 |
| GC pause | gc.pause.warn.ms | 5000ms (5초) | 경고 로그 |

swap 임계값 환산:

| 서버 | 메모리 | swap 경고 기준 |
|---|---|---|
| COL / SND | 64GB | 약 6.4GB (6,554MB) |
| PRS / PRC | 128GB | 약 12.8GB (13,107MB) |
| MON | 32GB | 약 3.2GB (3,277MB) |

- 리소스 샘플은 TB_SERVER_RESOURCE_HIST (SERVER_ID, SAMPLE_DT, CPU_PCT, MEM_PCT, SWAP_USED_MB, LOAD_AVG, BUSY_PROC_CNT) 에 1분 간격으로 쌓인다.
- Splunk: `index=pht_app sourcetype=pht:mon "Resource sample"`.

## 3. 판단 기준

### CPU
- 정시 수집(매시 00분), 집계 배치 등으로 **1~3분 이내 CPU 초과 후 회복**은 정상 범위다. 조치 불필요.
- 1회 샘플만 80% 를 넘는 경우는 알람 자체가 나지 않는다.
- 다음이면 확인한다:
  - **10분 이상 지속**
  - 같은 서버에서 **처리 지연 알람 동반** (PRS-W-2301 파싱 지연, PRC-W-4032 advisory, PRC-W-4105 미수신 등)
  - 특정 시간대에 매일 반복되며 점점 길어짐
- 확인: BUSY_PROC_CNT, 같은 시간 처리 중이던 파일(TB_PROC_STATUS_HIST.CUR_FILE), 배치 실행 여부(TB_BATCH_JOB_HIST).

### 메모리·swap
- 메모리 90% 초과 또는 swap 경고가 나면 해당 서버 워커별 힙 사용량과 처리 중 파일 크기를 본다.
- swap 이 늘면 처리 지연 → GC 지연 → hang·OOM 순으로 이어지기 쉽다. swap 경고는 단발이라도 원인 파일을 확인한다.

## 4. 대용량 파일과 PRS 메모리

- PRS 워커는 **파일 전체를 메모리에 올린 뒤 파싱**하고, 파싱 결과도 메모리에 보관했다가 저장한다. 1GB 파일이면 힙 사용량이 파일 크기의 수 배까지 오른다.
- PRS 서버 메모리는 128GB 이고 워커 16개 × 최대 힙 12GB 를 모두 쓰면 물리 메모리를 넘는다. 평소에는 대부분 워커가 작은 파일만 처리해서 문제가 없다.
- **1GB 이상 파일 여러 건이 같은 서버에 몰리면** 메모리 부족 → swap 사용 → 처리 지연, 심하면 워커 OOM.
- 현재 파일 할당은 **라운드로빈**(`assign.strategy=ROUND_ROBIN`)이며 **파일 크기를 고려하지 않는다.** 수집 완료 파일은 PRS-01·PRS-02 로 번갈아 넘어가고 각 서버 안에서도 워커에 순서대로 배정된다.
- 운영 지침: **서버당 대용량(1GB 이상) 동시 처리 2건 이하 권장.** SCN_EVT 재수집·재처리를 여러 건 할 때는 한 번에 몰아서 넣지 말고 앞 건이 끝난 뒤 넣는다.
- 1GB 초과 파일은 PRS-W-2040 경고가 난다 (`large.file.bytes=1073741824`). 경고 자체는 조치 대상이 아니고 같은 서버 동시 건수를 확인하는 신호로 쓴다.

동시 대용량 처리 확인:
```sql
SELECT SERVER_ID, PROC_ID, EVENT, EVENT_DT, HEAP_USED_MB, CUR_LOT_ID, CUR_FILE,
       ROUND(CUR_FILE_SIZE / 1024 / 1024 / 1024, 2) AS FILE_GB
  FROM TB_PROC_STATUS_HIST
 WHERE SERVER_ID LIKE 'PHT-PRS-%'
   AND CUR_FILE_SIZE >= 1073741824
   AND EVENT_DT BETWEEN :from AND :to
 ORDER BY SERVER_ID, EVENT_DT;
```

## 5. 프로세스 비정상 종료·OOM

1. MON ProcessWatcher 가 종료를 감지하면 MON-E-6010 (exit, reason, curLot, curFile) 을 낸다. OOM 이면 직전에 PRS-E-2302 가 남는다.
2. ProcessWatcher 가 **자동 재기동**한다 (MON-W-6011, 같은 프로세스 ID 로 기동).
3. **처리 중이던 Lot 은 자동으로 다시 처리되지 않는다.** TB_PROC_STATUS_HIST 의 OOM/STOP 행 `CUR_LOT_ID`, `CUR_FILE` 을 확인해 재처리한다.
4. 같은 서버에서 재기동이 반복되면 동시 대용량 처리 여부(4장)를 먼저 확인한다.

```sql
SELECT SERVER_ID, PROC_ID, EVENT, EVENT_DT, HEAP_USED_MB, CUR_LOT_ID, CUR_FILE, CUR_FILE_SIZE
  FROM TB_PROC_STATUS_HIST
 WHERE EVENT IN ('OOM', 'STOP', 'RESTART', 'HANG')
   AND EVENT_DT >= SYSDATE - 1
 ORDER BY EVENT_DT;
```

## 6. hang

- heartbeat 가 300초 없으면 MON-W-6012. 자동 재기동하지 않는다.
- 조치: `jstack {pid} > /data/pht/dump/{proc}_{yyyymmddhhmi}.txt` 로 thread dump 확보 → 운영 담당 확인 후 재기동.
- DB Lock 대기로 멈춘 경우가 있으므로 같은 시간 TB_DB_SESSION_HIST 의 blocking 세션도 확인한다.

## 7. 수동 점검 명령

| 목적 | 명령 |
|---|---|
| CPU·메모리 | `top -b -n 1 | head -30`, `free -g` |
| swap 사용 프로세스 | `grep VmSwap /proc/*/status | sort -k2 -n | tail` |
| 워커 목록 | `ps -ef | grep pht- | grep -v grep` |
| 디스크 | `df -h /data` |
