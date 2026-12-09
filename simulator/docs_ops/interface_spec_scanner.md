# Scanner 인터페이스 스펙 (SCN_RES / SCN_EVT)

최종 수정: 2026-06-11, 작성: 운영팀(가명)

## 1. 대상 설비

| 항목 | 값 |
|---|---|
| 설비 | PHT-SCN-01 ~ PHT-SCN-04 (Cell LC01 ~ LC04) |
| 벤더 / 모델 | VENDOR_B / SCN-MODEL-K |
| 설비 SW 기준 | **3.8.x** |
| 원천 서버 | `scn-src.fab1.local` (FTP, 계정 scnftp) |
| 수집 서버 | PHT-COL-02 |

## 2. 인터페이스 목록

| IF | 데이터 종류 | 형식 | 생성 단위 | 크기 | 스펙 버전 | 타임아웃 |
|---|---|---|---|---|---|---|
| SCN_RES | RESULT | XML | Lot 단위 (Lot 노광 완료 시) | 수백 KB ~ 수 MB | SCN-RES-4.2 | 600초 |
| SCN_EVT | EVENT | XML | 시간당 1개 (정시 마감) | **100MB ~ 5GB** | SCN-EVT-2.0 | 1800초 |

| IF | 파일명 패턴 | 예 |
|---|---|---|
| SCN_RES | `SCN{n}_RES_{lot}.xml` | `SCN01_RES_L2606010B.xml` |
| SCN_EVT | `SCN{n}_EVT_{yyyymmdd}_{hh}00.xml` | `SCN01_EVT_20260601_0900.xml` |

- SCN_EVT 는 원천 서버가 1시간 동안 계속 기록하다가 정시에 닫는다. 쓰는 중인 파일을 가져가지 않도록 COL 이 파일 안정화 대기(30초) 후 수집한다.

## 3. SCN_RES — Scanner 결과 XML

### 3.1 구조

```xml
<?xml version="1.0" encoding="UTF-8"?>
<ScannerResult schemaVersion="4.2">
  <Lot id="L2606010B" product="P0231" layer="M1" recipe="PH-P0231-M1-03"
       reticle="RT-P0231-M1-A2" eqp="PHT-SCN-01"
       startTime="2026-06-01T09:02:25" endTime="2026-06-01T09:07:18">
    <Wafer id="01" slot="1">
      <Dose>25.12</Dose>
      <FocusOffset>-0.020</FocusOffset>
      <Leveling>12.4</Leveling>
      <AlignResult>PASS</AlignResult>
      <OverlayX>1.8</OverlayX>
      <OverlayY>-2.1</OverlayY>
      <ShotCount>112</ShotCount>
      <Status>PROCESSED</Status>
    </Wafer>
    ...
  </Lot>
</ScannerResult>
```

### 3.2 요소·속성 정의

| 위치 | 이름 | 타입 | 단위 | 필수 | 설명 |
|---|---|---|---|---|---|
| ScannerResult@ | schemaVersion | 문자 | - | Y | 스키마 버전 (`4.1`, `4.2`) |
| Lot@ | id | 문자 | - | Y | Lot ID |
| Lot@ | product / layer | 문자 | - | Y | Product, Layer |
| Lot@ | recipe | 문자 | - | Y | Recipe ID `PH-{PRODUCT}-{LAYER}-{NN}` |
| Lot@ | reticle | 문자 | - | Y(4.2) | Reticle ID (예 `RT-P0231-M1-A2`) |
| Lot@ | eqp | 문자 | - | Y | `PHT-SCN-0n` |
| Lot@ | startTime / endTime | ISO 시각 | - | Y | 노광 시작·종료 |
| Wafer@ | id / slot | 문자 / 숫자 | - | Y | Wafer 번호, 슬롯 |
| Wafer | Dose | 숫자 | mJ/cm² | Y | 노광 에너지 |
| Wafer | FocusOffset | 숫자 | µm | Y | Focus 보정값 |
| Wafer | Leveling | 숫자 | nm | Y(4.2) | Leveling 잔차 |
| Wafer | AlignResult | 문자 | - | Y | `PASS` / `FAIL` |
| Wafer | OverlayX / OverlayY | 숫자 | nm | Y | Overlay 보정값 |
| Wafer | ShotCount | 숫자 | shot | Y | 노광 shot 수 |
| Wafer | Status | 문자 | - | Y | `PROCESSED` / `REJECTED` |

- 필수 요소 누락 시 PRS-E-2011, XML 형식 오류(잘린 파일 등)는 PRS-E-2010.
- REJECTED 웨이퍼는 Dose·FocusOffset·Leveling·OverlayX/Y 가 빈 요소(`<Dose/>`)로 오고 ShotCount 는 0 이다. PRS 는 빈 값을 NULL 로 저장하고 PRC 는 판정에서 제외한다.

### 3.3 스키마 버전

| 버전 | 설비 SW | 변경 내용 | 지원 |
|---|---|---|---|
| 4.1 | 3.6.x ~ 3.7.x | 기준 버전 | 지원 |
| 4.2 | 3.8.x | Lot 에 `reticle` 속성, Wafer 에 `Leveling` 요소 추가 | 지원 (현행) |

- 지원 버전 목록은 PRS 설정 `schema.supported.scn` 으로 관리한다. 목록에 없는 버전 파일은 파싱하지 않는다.
- 4.1 파일은 reticle·Leveling 을 NULL 로 저장한다.

## 4. Wafer Reject

- Scanner 가 Alignment 실패 등으로 웨이퍼를 **노광하지 않고 반출**하면 SCN_RES 에 해당 웨이퍼가 `Status=REJECTED`(AlignResult=FAIL) 로 기록되고, SCN_EVT 에 `WAFER_REJECT` 이벤트가 남는다.
- 이 경우 같은 Lot 의 **Track Summary 와 Scanner 결과의 웨이퍼 수가 다를 수 있다** (Track 은 코팅까지 한 웨이퍼를 모두 기록).
- PRC 의 Cell 매칭 단계에서 두 웨이퍼 수를 비교한다. 차이가 있으면 먼저 SCN_RES 의 REJECTED 웨이퍼와 SCN_EVT 의 `WAFER_REJECT` 이벤트를 확인한다.

## 5. SCN_EVT — Scanner 이벤트 XML

### 5.1 구조

```xml
<?xml version="1.0" encoding="UTF-8"?>
<ScannerEventLog schemaVersion="2.0" eqp="PHT-SCN-01"
                 from="2026-06-01T09:00:00" to="2026-06-01T09:59:59">
  <Event seq="3" time="2026-06-01T09:02:25.120" code="LOT_START" level="INFO" lot="L2606010B"/>
  <Event seq="5" time="2026-06-01T09:02:31.410" code="ALIGN_DONE" level="INFO" lot="L2606010B" wafer="01">
    <Detail name="AlignMarkScore" value="0.97"/>
  </Event>
  <StageTrace lot="L2606010B" wafer="01" rateHz="1000"> ... </StageTrace>
  ...
</ScannerEventLog>
```

- `Event` 외에 Stage·Leveling 센서 trace(`StageTrace`, `LevelingTrace`)가 고빈도로 기록되어 파일이 커진다. 가동률이 높은 시간대는 수 GB 까지 커진다.
- PRS 는 `Event` 만 추출해 발행하고 trace 는 건너뛴다.

### 5.2 주요 이벤트 코드

| code | 의미 |
|---|---|
| LOT_START / LOT_END | Lot 노광 시작 / 종료 |
| RETICLE_LOAD / RETICLE_UNLOAD | Reticle 장착 / 해제 |
| WAFER_LOAD / WAFER_UNLOAD | 웨이퍼 반입 / 반출 |
| ALIGN_DONE / ALIGN_FAIL | Alignment 완료 / 실패 |
| EXPOSE_START / EXPOSE_END | 노광 시작 / 종료 |
| WAFER_REJECT | 노광하지 않고 웨이퍼 반출 |
| FOCUS_CAL / DOSE_CAL | 주기 보정 |
| EQP_ALARM | 설비 알람 |

- 정의되지 않은 code 는 PRS-W-2021 로 경고하고 건너뛴다.

## 6. 운영 참고

- SCN_EVT 는 1GB 를 넘는 경우가 흔하다. PRS 대용량 경고(PRS-W-2040, 1GB 초과) 자체는 조치 대상이 아니며, 같은 서버 동시 처리 건수를 본다 (`server_resource_guide.md`).
- SCN_RES 가 수신되지 않으면 PRS 의 입력 대기(30분) 후 PRS-W-2101 이 발생한다. 원천 서버에 파일이 있는지, COL-02 수집 이력에 실패가 있는지 순서로 확인한다.
- 설비 SW 업그레이드 시 설비 담당에게 스키마 변경 여부를 확인한다. 스키마가 바뀌면 지원 목록과 이 문서를 함께 갱신한다.
