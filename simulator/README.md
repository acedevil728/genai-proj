# 시뮬레이터 — 가상 Photo 공정 시스템

Agent 가 분석할 대상 시스템과 그 운영 데이터를 흉내 낸다. 모든 데이터는 가상(합성)이다.

| 폴더 | 내용 | Agent 접근 |
|---|---|---|
| `sample_system/java/` | Java 6모듈: common(COM), collector(COL), parser(PRS), sender(SND), processor(PRC), monitor(MON). 알람 77종, 일부 결함 패턴 포함 | 읽기 (파일 Tool) |
| `sample_system/csharp/PhotoMonitorUI/` | C# WPF 운영 UI (UI 알람 5종) | 읽기 |
| `sample_system/config/` | `application-*.properties`, `batch-schedule.properties` (현재 배포값) | 읽기 |
| `sample_system/samples/` | 인터페이스 샘플 파일 (축약본) | 읽기 |
| `docs_ops/` | 운영 문서 9종 (일부 최신화 안 된 내용 포함) | 읽기 |
| `rv_mock/` | RV 버스 Mock (non-buffered multicast, slow consumer → DATALOSS) | - |
| `data/db/photo_ops.sqlite` | Oracle 대체 DB: 기준정보 11 + 이력 16 테이블 + 컬럼 설명 메타 | DB MCP 로만 |
| `data/splunk/pht_app_*.jsonl` | Splunk Mock 원본 이벤트 (`index=pht_app`, 31일, 약 28만 건) | Splunk Mock REST 로만 |
| `data/ddl/` | SQLite DDL, Oracle 매핑 | 읽기 |
| `data/alarm_master.csv` | 알람 마스터 원본 (운영자 엑셀 대체) | 읽기 |
| `generator/` | 공통 계약(`contract.py`), 데이터·시나리오 생성기, 인과 검증 | **금지** (정답 포함) |
| `eval/` | 정답셋 — 시나리오 26종, 평가 케이스 70건 + 추가 8건(지저분한 입력 X·답 없는 문항 U, `generator/extra_cases.py`), 코드 내 알람 정답본, 평가/테스트 분할(`split.json`) | **금지** |

## 생성·검증

```powershell
python simulator/generator/build_all.py   # 약 1~2분, data/ 와 eval/ 을 다시 만든다 (시드 고정, 결정적)
# (split.json 은 건드리지 않는다. 분할은 agent/bench/split.py)
python simulator/generator/verify.py      # 시나리오별 인과가 DB·Splunk·코드에 남았는지 확인 (27개 검사)
python -m rv_mock.demo                    # (simulator/ 에서) RV mock 동작 예시
```

- 필요 패키지: Python 3.11+, numpy
- `contract.py` 가 코드·설정·문서·생성기의 단일 기준이다. 생성기는 코드에서 알람·로그 문장의 실제 라인 번호를 찾아 Splunk 로그의 `[Class:line]` 을 만든다 (코드를 고치면 다시 생성할 것).

## 데이터 기간

| 데이터 | 기간 |
|---|---|
| 상세 이력(수집·파싱·RV·처리·리소스·세션), Splunk 로그 | 2026-11-08 ~ 2026-12-08 (31일) |
| 커넥션 풀 이력 | 2026-11-25 ~ (14일 보존) |
| 알람·조치 이력 | 2026-05-01 ~ (과거 W 레벨 반복 알람은 표본만 보존) |

## 시나리오 (정답은 eval/ 에만)

근본 원인 26종을 먼저 정하고 결과(설정·기준정보 변경, 수집·파싱·RV·리소스·DB 이상, 연쇄 알람)를 거꾸로 생성했다.
유형: 단일 원인, 연쇄, 정상 사유, 정상 범위 노이즈, 리소스, DB, 마스터 미등록. 과거 조치 이력에 있는 유형과 처음 보는 유형을 섞었다.

## 아직 없는 것 (다음 단계)
- Splunk Mock REST 서버 (`data/splunk` 를 읽어 SPL 일부 지원)
- DB 전용 MCP 서버 (SQLite, 읽기 전용)
