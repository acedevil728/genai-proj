# Track 인터페이스 스펙 (TRK_SUM / TRK_EDI / TRK_EVT)

최종 수정: 2026-03-05, 작성: 운영팀(가명)

## 1. 대상 설비

| 항목 | 값 |
|---|---|
| 설비 | PHT-TRK-01 ~ PHT-TRK-04 (Cell LC01 ~ LC04) |
| 벤더 / 모델 | VENDOR_A / TRK-MODEL-X |
| 설비 SW 기준 | **5.2.x** |
| 수집 서버 | PHT-COL-01 |

## 2. 인터페이스 목록

| IF | 데이터 종류 | 수집 방식 | 형식 | 생성 단위 | 스펙 버전 |
|---|---|---|---|---|---|
| TRK_SUM | SUMMARY | FTP (`trk-src.fab1.local`) | CSV | 5분마다, 그 사이 종료된 Lot 의 Wafer 행을 모아 생성 | TRK-SUM-2.3 |
| TRK_EDI | PARAM | HTTP (설비 EDI, 포트 8081) | JSON | Lot 단위 (Lot 종료 후 호출) | TRK-EDI-1.1 |
| TRK_EVT | EVENT | SSH 원격 명령 | 고정길이 텍스트 | 시간당 1개 (직전 1시간 이벤트 추출) | TRK-EVT-1.4 |

## 3. 파일명 규칙

| IF | 패턴 | 예 |
|---|---|---|
| TRK_SUM | `TRK{n}_SUM_{yyyymmdd}_{hhmm}.csv` | `TRK01_SUM_20260223_0910.csv` |
| TRK_EDI | `TRK{n}_EDI_{lot}.json` | `TRK01_EDI_L2602230A.json` (응답을 COL 이 저장) |
| TRK_EVT | `TRK{n}_EVT_{yyyymmdd}_{hh}00.log` | `TRK01_EVT_20260223_0900.log` |

- `{n}` 은 설비 번호 2자리 (PHT-TRK-01 → `01`).
- TRK_SUM 의 `{hhmm}` 은 생성 시각(5분 단위). 해당 5분 동안 종료된 Lot 이 없으면 헤더만 있는 파일이 생성될 수 있다.

## 4. TRK_SUM — Track Summary CSV

- 인코딩 UTF-8, 구분자 `,`, 헤더 1행 + Wafer 당 1행. 따옴표 없음.
- **필드 24개, 순서 고정** (TB_INTERFACE.FIELD_COUNT = 24, TB_INTERFACE_FIELD 에 등록).
- 날짜 형식 `YYYY-MM-DD HH:MM:SS`, 소수점 `.`. NULL 은 빈 값(`,,`).
- 크기: 보통 수 KB ~ 수십 KB.

| # | 필드 | 타입 | 단위 | NULL | 설명 |
|---|---|---|---|---|---|
| 1 | LOT_ID | VARCHAR(10) | - | N | Lot ID (예 `L2602230A`) |
| 2 | WAFER_ID | VARCHAR(2) | - | N | Wafer 번호 2자리 (`01`~`25`) |
| 3 | SLOT_NO | NUMBER(2) | - | N | FOUP 슬롯 번호 (1~25) |
| 4 | EQP_ID | VARCHAR(10) | - | N | 설비 ID (`PHT-TRK-01`) |
| 5 | RECIPE_ID | VARCHAR(20) | - | N | `PH-{PRODUCT}-{LAYER}-{NN}` |
| 6 | PRODUCT | VARCHAR(10) | - | N | 예 `P0231` |
| 7 | LAYER | VARCHAR(4) | - | N | CT / M1 / V1 / M2 |
| 8 | STEP_ID | VARCHAR(10) | - | N | 공정 Step (예 `M1-PH10`) |
| 9 | COAT_START_DT | DATE | - | N | 코팅 시작 시각 |
| 10 | COAT_END_DT | DATE | - | N | 코팅 종료 시각 |
| 11 | SPIN_RPM | NUMBER(5) | rpm | N | 메인 스핀 속도 |
| 12 | PR_DISPENSE_ML | NUMBER(5,2) | mL | N | PR 토출량 |
| 13 | SOFT_BAKE_TEMP | NUMBER(5,1) | ℃ | N | Soft Bake 온도 |
| 14 | SOFT_BAKE_SEC | NUMBER(4) | sec | N | Soft Bake 시간 |
| 15 | PEB_TEMP | NUMBER(5,1) | ℃ | N | PEB 온도 |
| 16 | PEB_SEC | NUMBER(4) | sec | N | PEB 시간 |
| 17 | DEV_TIME_SEC | NUMBER(4) | sec | N | 현상 시간 |
| 18 | HP_TEMP_MAX | NUMBER(5,1) | ℃ | N | Hot plate 최고 온도 |
| 19 | CUP_EXH_PRESSURE | NUMBER(5,1) | Pa | N | Cup 배기압 |
| 20 | CHAMBER_TEMP | NUMBER(4,1) | ℃ | N | 챔버 온도 |
| 21 | CHAMBER_HUMIDITY | NUMBER(4,1) | %RH | Y | 챔버 습도 |
| 22 | FILM_THICK | NUMBER(6) | Å | Y | PR 막두께 (미측정 웨이퍼는 빈 값) |
| 23 | FILM_UNIFORMITY | NUMBER(5,2) | % | Y | 막두께 균일도 (미측정 시 빈 값) |
| 24 | RESULT_CODE | VARCHAR(4) | - | N | `OK` / `NG` / `SKIP` |

- PRS 는 행마다 필드 수를 확인한다. 헤더·데이터 행 필드 수가 24 와 다르면 PRS-E-2005, 숫자 변환 실패는 PRS-E-2006, 데이터 행 0건이면 PRS-W-2007.
- 판정 대상 파라미터(SPIN_RPM, PEB_TEMP, FILM_THICK 등)의 Spec 은 TB_RECIPE_SPEC 에서 Recipe 별로 관리한다.

### 4.1 스펙 버전 이력

| 버전 | 적용 | 필드 수 | 변경 내용 | 설비 SW |
|---|---|---|---|---|
| 2.1 | 2024-02 | 22 | 기준 버전 | 5.0.x |
| 2.2 | 2025-01 | 23 | `CHAMBER_HUMIDITY` 추가 (CHAMBER_TEMP 뒤) | 5.1.x |
| 2.3 | 2026-03-02 | 24 | `FILM_UNIFORMITY` 추가 (FILM_THICK 뒤) | 5.2.x |

- 필드 추가 시 설비 SW 배포 일정에 맞춰 TB_INTERFACE(FIELD_COUNT, SPEC_VERSION)와 TB_INTERFACE_FIELD 를 같은 날 갱신한다. 순서가 바뀌면 PRS 가 잘못된 값으로 읽으므로 반드시 설비 담당과 일정을 맞춘다.

## 5. TRK_EDI — 설비 파라미터 (HTTP JSON)

- 엔드포인트: `GET http://{eqpHost}:8081/edi/v1/lots/{lotId}/params` (`edi.endpoint.template`)
- eqpHost: `trk01-eqp.fab1.local` ~ `trk04-eqp.fab1.local` (설비 PC)
- 호출 시점: TRK_SUM 에서 Lot 종료가 확인된 뒤 Lot 단위 1회 (실패 시 재시도, `collection_guide.md`)
- 응답: HTTP 200 + `application/json`. 응답 본문을 `TRK{n}_EDI_{lot}.json` 으로 저장 후 PRS 로 넘긴다. 크기 수 KB.

```json
{
  "lotId": "L2602230A",
  "eqpId": "PHT-TRK-01",
  "recipeId": "PH-P0231-M1-03",
  "specVersion": "TRK-EDI-1.1",
  "collectTime": "2026-02-23T09:10:05+09:00",
  "params": {
    "COT_SPIN_RPM_SET": 1500,
    "COT_PR_PUMP_PRESSURE_KPA": 62.5,
    "SB_HP_TEMP_SET": 100.0,
    "PEB_HP_TEMP_SET": 110.0,
    "DEV_NOZZLE_FLOW_MLPM": 450,
    "CUP_EXH_SET_PA": 35.0
  }
}
```
- 200 이지만 본문이 JSON 이 아니면(설비 SW 오류 페이지 등) COL-E-1104.

## 6. TRK_EVT — 설비 이벤트 로그 (고정길이)

- 수집: COL 이 설비 PC 에 SSH 로 `/opt/eqp/bin/export_evt.sh --hour {hour}` 실행 → 설비 PC 임시 디렉터리에 직전 1시간 이벤트를 추출·압축 → COL 이 가져와 로컬 저장 후 원격 임시 파일 삭제.
- 인코딩 ASCII, 줄바꿈 LF. **레코드 길이 133 byte 고정** (줄바꿈 제외). 짧은 값은 공백으로 채운다.
- 숫자는 오른쪽 정렬, 문자는 왼쪽 정렬. 값이 없으면 공백.

| # | 필드 | 시작 위치 | 길이 | 설명 |
|---|---|---|---|---|
| 1 | EVT_DT | 1 | 14 | `YYYYMMDDHHMMSS` |
| 2 | EQP_ID | 15 | 10 | `PHT-TRK-01` |
| 3 | EVT_CODE | 25 | 6 | 이벤트 코드 (아래 표) |
| 4 | LOT_ID | 31 | 10 | Lot ID (왼쪽 정렬) |
| 5 | WAFER_ID | 41 | 2 | Wafer 번호, Lot 단위 이벤트는 공백 |
| 6 | UNIT_ID | 43 | 8 | 유닛 (COT01, SBK01, PEB01, DEV01, IFB01, LDR01 등) |
| 7 | RECIPE_ID | 51 | 16 | Recipe ID (왼쪽 정렬) |
| 8 | EVT_LEVEL | 67 | 1 | `I` / `W` / `E` |
| 9 | PARAM_NAME | 68 | 12 | 관련 파라미터명 |
| 10 | PARAM_VALUE | 80 | 10 | 파라미터 값 (오른쪽 정렬) |
| 11 | STATUS | 90 | 4 | `OK` / `NG` |
| 12 | EVT_TEXT | 94 | 40 | 설명 문구 |
| | **합계** | | **133** | |

| 이벤트 코드 | 의미 |
|---|---|
| LOT_ST / LOT_ED | Lot 시작 / 종료 |
| WFR_IN / WFROUT | Wafer 반입 / 반출 (IFB01 = Scanner 인터페이스 블록) |
| COT_ST / COT_ED | 코팅 시작 / 종료 |
| SBK_ED / PEB_ED / DEV_ED | Soft Bake / PEB / 현상 종료 |
| ALMSET / ALMCLR | 설비 알람 발생 / 해제 |
| PRMCHG | 파라미터 변경 |
| IDLE_S | 유휴 진입 |

- 길이가 133 이 아닌 레코드는 PRS-E-2020, 표에 없는 이벤트 코드는 PRS-W-2021 (새 코드는 TB_INTERFACE_FIELD 의 코드 정의에 추가).
- 크기: 설비당 시간당 수백 KB ~ 수 MB.

## 7. 변경 절차

1. 설비 담당이 SW 변경 계획 공유 (변경 필드, 적용 일정).
2. 운영팀이 스펙 문서·TB_INTERFACE·TB_INTERFACE_FIELD 갱신안 작성.
3. 적용일에 기준정보 반영 → 첫 파일 파싱 결과 확인.
