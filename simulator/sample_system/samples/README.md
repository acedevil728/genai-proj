# 원천 파일 샘플

실제 원천 파일은 크기가 크므로(Scanner 이벤트는 시간당 100MB~5GB) 이 디렉터리에는 **축약 샘플만** 둔다.
형식·필드 순서 확인용이며 값은 예시다. 인터페이스 정의는 `docs_ops/interface_spec_track.md`, `docs_ops/interface_spec_scanner.md` 를 따른다.

| 파일 | IF | 형식 | 내용 |
|---|---|---|---|
| `TRK01_SUM_20261201_0910.csv` | TRK_SUM | CSV, 헤더 1행 + 24필드 (TRK-SUM-2.3) | Lot L2612010A, Wafer 01~05 (PHT-TRK-01, Recipe PH-P0231-M1-03) |
| `TRK01_EDI_L2612010A.json` | TRK_EDI | JSON (TRK-EDI-1.1) | 같은 Lot 의 설비 설정 파라미터 |
| `TRK01_EVT_20261201_0900.log` | TRK_EVT | 고정길이 133 byte × 10줄 (TRK-EVT-1.4) | 같은 Lot 의 Wafer 01 이벤트 위주 발췌 |
| `SCN01_RES_L2612010A.xml` | SCN_RES | XML, schemaVersion 4.2 | 같은 Lot 의 Scanner 결과 중 Wafer 01~03 만 발췌 (모두 PROCESSED) |
| `SCN01_EVT_20261201_0900.xml` | SCN_EVT | XML (SCN-EVT-2.0) | 09시 이벤트 중 일부, StageTrace 는 2개 샘플만 남김 |

- 축약 샘플이라 파일 간 웨이퍼 수가 다를 수 있다 (예: SCN_RES 는 3장만 발췌). 실제 파일은 Lot 의 전체 웨이퍼를 담는다.
- 고정길이 로그는 줄바꿈(LF)을 제외하고 한 줄이 정확히 133 byte 다. 편집기에서 열 때 뒤쪽 공백이 지워지지 않게 주의한다.
- 실제 크기 정보는 수집·파싱 이력(TB_FILE_COLLECT_HIST.FILE_SIZE, TB_PARSE_HIST.FILE_SIZE)으로 확인한다.
