# RV(Rendezvous) 운영 가이드

최종 수정: 2026-07-20, 작성: 운영팀(가명)

## 1. 접속 정보

| 항목 | 설정 키 | 값 |
|---|---|---|
| service | `rv.service` | 7500 |
| network | `rv.network` | `;239.10.21.1` (multicast) |
| daemon | `rv.daemon` | `tcp:7500` (각 서버 로컬 rvd) |
| 수신 큐 한도 | `rv.pending.msg.limit` | 200 |
| 최대 메시지 크기 | `rv.max.msg.bytes` (SND) | 8388608 (8MB) |
| 발행 지연 경고 | `rv.publish.warn.ms` (SND) | 2000 |
| 미수신 경고 | `rv.idle.warn.min` (PRC) | 20분 |

- 모든 서버(PHT-COL-01 ~ PHT-MON-01)에 rvd 가 떠 있고 앱은 로컬 daemon(`tcp:7500`)에 붙는다.
- rvd 재기동·네트워크 순단 시 앱이 재연결한다 (COM-W-9021). Transport 생성 자체가 실패하면 COM-E-9020.

## 2. Subject 목록 (TB_RV_SUBJECT)

| Subject | 발행 | 구독 | 내용 |
|---|---|---|---|
| FAB1.PHT.TRK.SUMMARY | SND | PRC | Track Summary (Wafer 단위 행 묶음, Lot 단위 메시지) |
| FAB1.PHT.SCN.RESULT | SND | PRC | Scanner Lot/Wafer 노광 결과 |
| FAB1.PHT.TRK.EVENT | SND | PRC | Track 이벤트 로그 |
| FAB1.PHT.SCN.EVENT | SND | PRC | Scanner 이벤트 (Event 요소만) |
| FAB1.PHT.CTRL.REPROCESS | UI/PRC | SND | 재처리·재전송 요청 |
| FAB1.PHT.ALARM.COL | COL | UI | COL 알람 브로드캐스트 |
| FAB1.PHT.ALARM.PRS | PRS | UI | PRS 알람 브로드캐스트 |
| FAB1.PHT.ALARM.SND | SND | UI | SND 알람 브로드캐스트 |
| FAB1.PHT.ALARM.PRC | PRC | UI | PRC 알람 브로드캐스트 |
| FAB1.PHT.ALARM.MON | MON | UI | MON 알람 브로드캐스트 |

- 알람 subject 접두어는 `alarm.subject.prefix=FAB1.PHT.ALARM`. 알람은 DB(TB_ALARM_HIST)에 먼저 저장되므로 브로드캐스트 실패(COM-W-9030)가 나도 이력은 남는다.

## 3. 메시지 필드

| 필드 | 타입 | 설명 |
|---|---|---|
| LOT_ID | string | Lot ID (주 상관 키) |
| TXID | string | 파일 1건 처리 단위 ID (`TX{yyyyMMddHHmmss}-{nnnn}`) |
| SEQ_NO | long | subject 별 일련번호 (SND SequenceGenerator 가 부여, 1씩 증가) |
| EQP_ID | string | 설비 ID |
| DATA_KIND | string | SUMMARY / RESULT / EVENT |
| IF_ID | string | TRK_SUM, SCN_RES 등 |
| SEND_DT | string | 송신 시각 (ms) |
| PART_NO / PART_CNT | int | 분할 전송 시 순번 / 전체 수 (분할 없으면 1/1) |
| RESEND_YN | string | 재전송 여부 (Y/N) |
| PAYLOAD | opaque | 파싱 결과 (Wafer/이벤트 목록) |

- LOT_ID 또는 TXID 가 비어 있으면 SND 가 발행하지 않는다 (SND-E-3020).
- 메시지가 8MB 를 넘으면 분할 발행한다 (SND-W-3002, 조치 불필요). 분할된 각 메시지도 SEQ_NO 를 하나씩 받는다.

## 4. RV 특성 (반드시 알고 있을 것)

- **non-buffered / 신뢰 전송 미보장**: SND 의 `send()` 가 성공(TB_RV_SEND_HIST.RESULT=OK)해도 수신을 보장하지 않는다. 수신 측 부하, daemon 연결, 네트워크 문제로 메시지가 **알림 없이 유실**될 수 있다.
- **multicast**: PHT-PRC-01, PHT-PRC-02 가 **같은 메시지를 둘 다 수신**한다.
  - PRC 서버 역할은 `prc.role` 설정(TB_CONFIG 서버별 값)으로 정한다.

  | 서버 | prc.role | 수행 내용 |
  |---|---|---|
  | PHT-PRC-01 | PRIMARY | 수신 + seq 검사 + 기준정보 매핑·Spec 판정·저장 (실처리) |
  | PHT-PRC-02 | STANDBY | 수신 + seq 검사 + 수신 이력 기록만 (처리하지 않음), 집계 배치 실행 서버 |

  - 수신 이력(TB_RV_RECV_HIST)은 **두 서버 모두** RECV_SERVER 별로 기록한다.
  - 시퀀스 검사도 서버별로 한다. 두 서버가 모든 메시지를 받으므로, TB_RV_SEND_HIST 를 기준으로 PRC-01·PRC-02 수신 이력을 대조하면 **한 수신 서버만 유실인지, 전체 유실인지** 구분할 수 있다. 한 서버만이면 그 서버의 수신 문제, 두 서버 모두면 송신 측·네트워크 문제를 먼저 본다.
  - PRC-01 장애 시 PRC-02 의 `prc.role` 을 PRIMARY 로 바꿔 **수동 전환**한다 (PRC-01 은 STANDBY 또는 중지). 전환 후 PRC-02 리스너 재기동 필요, 집계 배치 실행 서버(`agg.batch.server`)도 함께 검토한다.
- 수신 측은 `SEQ_NO != 직전+1` 이면 PRC-E-4030(gap), `SEQ_NO <= 직전` 이면 PRC-W-4031(중복) 을 낸다.

## 5. Advisory

RV daemon 이 내는 시스템 메시지다. 앱은 `_RV.>` 를 구독해 `RV advisory:` 로그를 남긴다 (Splunk `sourcetype=pht:rv`). PRC 는 DATALOSS·SLOWCONSUMER 수신 시 PRC-W-4032 를 낸다.

| Advisory | 의미 | 판단 |
|---|---|---|
| `_RV.ERROR.SYSTEM.DATALOSS.INBOUND.BCAST` | 수신 측에서 broadcast/multicast 메시지 유실 | 유실 확정. 해당 시간대 gap·미수신 Lot 확인 후 재전송 |
| `_RV.ERROR.SYSTEM.DATALOSS.OUTBOUND.BCAST` | 송신 측 daemon 에서 유실 | SND 서버·네트워크 확인 |
| `_RV.WARN.SYSTEM.CLIENT.SLOWCONSUMER` | 수신 앱이 메시지를 늦게 가져가 daemon 큐가 쌓임 | 유실 전조. 수신 서버 부하 확인 |
| `_RV.INFO.SYSTEM.HOST.STATUS` | daemon 상태 주기 보고 | 정상, 조치 불필요 |
| `_RV.WARN.SYSTEM.RVD.DISCONNECTED` / `_RV.INFO.SYSTEM.RVD.CONNECTED` | daemon 연결 끊김 / 복구 | 재연결 여부 확인 |

- 수신 리스너의 대기 메시지가 `rv.pending.msg.limit`(200)을 넘으면 slow consumer 로 판단되고, 이후 들어오는 메시지는 버려져 DATALOSS 가 난다.

## 6. 수신 처리가 늦어지는 원인

| 원인 | 확인 방법 |
|---|---|
| 수신 서버 CPU·메모리 부하 | TB_SERVER_RESOURCE_HIST (PHT-PRC-01/02), Splunk `sourcetype=pht:mon` |
| DB 응답 지연 (Lock 대기, 느린 SQL) | PRC 로그의 `Processed: ... elapsed=` 값, TB_DB_SESSION_HIST 의 장기·blocking 세션 |
| 기준정보 조회 실패 반복 | PRC-E-4010 / PRC-E-4012 다발 여부 |
| 대량 재전송 | SND 로그 `Reprocess request`, 송신 큐 크기 (`Send queue size=`) |

송신·수신 이력 대조 예 (최근 1시간, 한 서버라도 미수신인 메시지):
```sql
SELECT s.SUBJECT, s.SEQ_NO, s.LOT_ID, s.TXID, s.SEND_DT,
       r1.RECV_DT AS PRC01_RECV_DT,
       r2.RECV_DT AS PRC02_RECV_DT
  FROM TB_RV_SEND_HIST s
  LEFT JOIN TB_RV_RECV_HIST r1
         ON r1.SUBJECT = s.SUBJECT AND r1.SEQ_NO = s.SEQ_NO AND r1.RECV_SERVER = 'PHT-PRC-01'
  LEFT JOIN TB_RV_RECV_HIST r2
         ON r2.SUBJECT = s.SUBJECT AND r2.SEQ_NO = s.SEQ_NO AND r2.RECV_SERVER = 'PHT-PRC-02'
 WHERE s.SEND_DT >= SYSDATE - 1/24
   AND s.RESULT = 'OK'
   AND (r1.RECV_SEQ IS NULL OR r2.RECV_SEQ IS NULL)
 ORDER BY s.SUBJECT, s.SEQ_NO;
```

수신 지연(초) 추이:
```sql
SELECT r.RECV_SERVER, TO_CHAR(r.RECV_DT, 'YYYY-MM-DD HH24:MI') AS MIN_BUCKET,
       COUNT(*) AS CNT,
       ROUND(AVG((r.RECV_DT - s.SEND_DT) * 86400), 1) AS AVG_DELAY_SEC,
       SUM(CASE WHEN r.GAP_YN = 'Y' THEN 1 ELSE 0 END) AS GAP_CNT
  FROM TB_RV_RECV_HIST r
  JOIN TB_RV_SEND_HIST s ON s.SUBJECT = r.SUBJECT AND s.SEQ_NO = r.SEQ_NO
 WHERE r.RECV_DT >= SYSDATE - 1/24
 GROUP BY r.RECV_SERVER, TO_CHAR(r.RECV_DT, 'YYYY-MM-DD HH24:MI')
 ORDER BY 2, 1;
```

## 7. 재전송 절차

1. 대상 확인: 위 대조 SQL 또는 PRC-E-4030 알람의 `expected`~`actual` 범위로 누락 SEQ_NO·LOT_ID 를 뽑는다.
2. UI → [처리 현황] → Lot 선택 → [재처리 요청]. UI 는 PrcApiServer(PHT-PRC-01:8090)로 요청한다.
3. PRC 가 `FAB1.PHT.CTRL.REPROCESS` 를 발행 → SND(ReprocessListener)가 저장된 파싱 결과로 해당 Lot 메시지를 재발행(`RESEND_YN=Y`).
4. 재발행 메시지는 원래 SEQ_NO 를 그대로 쓰므로 수신 측에서 PRC-W-4031(중복 수신)이 날 수 있다. 정상이다.
5. TB_RV_RECV_HIST·TB_PROCESS_HIST 에서 처리 완료 확인.

- **재전송 요청은 한 번에 Lot 50건 이하로 나눠서** 한다. 대량으로 한꺼번에 요청하면 SND 송신 큐가 적체되고(SND-W-3105, `send.queue.warn`=5000) 정규 발행까지 밀린다.
- 파싱 결과 보존 기간이 지난 Lot 은 재발행할 수 없다 (SND-E-3106). 이 경우 COL 재수집부터 다시 한다.

## 8. 점검 명령

| 목적 | 명령/방법 |
|---|---|
| rvd 프로세스 확인 | `ps -ef | grep rvd` |
| rvd 상태 페이지 | `http://{서버}:7580` (rvd HTTP 관리 포트) |
| subject 수신 확인 | `tibrvlisten -service 7500 -network ";239.10.21.1" -daemon tcp:7500 FAB1.PHT.TRK.SUMMARY` |
| advisory 로그 | Splunk `index=pht_app sourcetype=pht:rv` |
