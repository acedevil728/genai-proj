# 예시 시스템 코드 작성 규칙 (sample_system/)

이 저장소는 "Photo 공정 알람 자동 분석 Agent" 과제의 **가상 시스템**이다. Agent가 이 코드를 직접 읽고 알람 원인을 분석한다.
코드는 컴파일·실행하지 않지만 **문법적으로 올바르고 실제 운영 코드처럼 읽혀야** 한다.

- 과제 정의서: `docs/01_project_definition.md` (§4 대상 시스템, §5 알람 양식, §6.1 소스 코드 요건)
- **공통 계약(필수)**: `generator/contract.py` — 알람 카탈로그(ALARMS), 일반 로그 템플릿(LOGS), 설정 키(CONFIG_KEYS), 서버·설비 목록.
  생성기가 코드에서 알람·로그 문장을 찾아 라인 번호를 뽑으므로 **문자열을 한 글자도 바꾸지 말 것**.

## 1. 디렉터리 / 패키지

```
sample_system/java/common/src/main/java/com/pht/common/{alarm,db,rv,config,util}/...
sample_system/java/collector/src/main/java/com/pht/col/{ftp,edi,ssh,dao}/... (+ 루트: CollectScheduler, WorkerProcessPool, CollectorMain)
sample_system/java/parser/src/main/java/com/pht/prs/{parser,spec,dispatch,store}/... (+ ParserMain)
sample_system/java/sender/src/main/java/com/pht/snd/...  (RvPublisher, SequenceGenerator, MessageBuilder, ReprocessListener, SendHistoryDao, SenderMain)
sample_system/java/processor/src/main/java/com/pht/prc/{rv,master,judge,batch,store,api}/... (+ ProcessorMain)
sample_system/java/monitor/src/main/java/com/pht/mon/...  (ResourceMonitor, ThresholdChecker, ProcessWatcher, DbSessionMonitor, ResourceHistoryDao, MonitorMain)
sample_system/csharp/PhotoMonitorUI/...
sample_system/config/application-{common,col,prs,snd,prc,mon}.properties, appsettings.json
```
- 각 모듈에 `pom.xml` 하나 (groupId `com.pht`, artifactId `pht-{module}`, Java 17, 의존: slf4j-api, ojdbc11, tibrvj(system scope 가정), commons-net(collector), jsch(collector)). common 은 다른 모듈이 의존.
- 알람이 있는 클래스의 파일 경로는 contract.py ALARMS 의 `file` 과 **정확히 일치**해야 한다 (`sub` 폴더 = 패키지 하위 폴더).

## 2. 알람 발생 규칙 (정적 추출 대상)

```java
AlarmManager.raise(AlarmCode.PRS_FIELD_COUNT_MISMATCH,
        AlarmContext.of(txId).eqp(eqpId).lot(lotId).wafer(waferId).file(fileName, fileSize),
        "Field count mismatch: expected={}, actual={}, file={}", spec.getFieldCount(), fields.length, fileName);
```
- `AlarmManager.raise(` 로 시작하는 줄이 알람 발생 라인이다. **한 문장 안에 알람 코드 1개**만.
- 첫 인자: contract 의 `style` 이 `const` 면 `AlarmCode.{const}`, `literal` 이면 `"PRS-E-2015"` 같은 문자열 리터럴.
- 세 번째 인자: contract 의 `template` 문자열을 **그대로** (같은 줄 또는 다음 줄에 있어도 됨. 문자열을 `+` 로 쪼개지 말 것).
- 알람 발생 지점마다 **발생 조건(if / catch)** 이 바로 위에 명확히 보이게 한다 (contract 의 `trigger` 참고).
- contract 에 `dup_use` 로 표시된 두 항목(COL-E-1010, PRS-E-2050)은 서로 다른 클래스에서 **같은 상수**를 다른 의미로 쓴다. 두 번째 사용처에는 `// TODO 전용 코드 분리 필요` 같은 흔적을 남겨도 좋다.
- `AlarmCode.java`(common/alarm) 에는 contract 의 `const` 가 있는 모든 알람의 상수를 `public static final String NAME = "CODE";` 로 정의한다.
  + 코드에서 삭제된 Dead 알람(contract.DEAD_ALARMS)은 **AlarmCode 에도 넣지 않는다**.
- 미등록(unregistered) 알람은 `literal` 방식이며 AlarmCode 상수가 없다.
- `AlarmManager.raise(String code, AlarmContext ctx, String template, Object... args)`:
  로그 한 줄(§5.3 양식) + TB_ALARM_HIST INSERT + RV `FAB1.PHT.ALARM.{MODULE}` 브로드캐스트.
  브로드캐스트 실패 시 `COM-W-9030` (literal).

## 3. 일반 로그 규칙

- SLF4J: `private static final Logger log = LoggerFactory.getLogger(Xxx.class);`
- contract.LOGS 의 템플릿은 해당 클래스 안에서 `log.info("...", ...)` / `log.warn(...)` 형태로 **같은 줄에 문자열 리터럴**로 존재해야 한다 (레벨도 일치).
- 그 외 로그는 자유롭게 추가해도 된다 (debug/trace 위주로 적당히).
- 로그 패턴(logback.xml, common/src/main/resources): `%d{yyyy-MM-dd HH:mm:ss.SSS} %-5level [${SERVER_ID}] [${PROC_ID}] [%logger{0}:%line] %msg%n`

## 4. 설정

- `ConfigLoader.get(key)`, `getInt`, `getLong`, `getBool` 로 읽는다. 키 이름은 contract.CONFIG_KEYS 를 그대로 사용.
- 인터페이스별 값(타임아웃, 재시도 횟수, 안정화 대기, 필드 수, 스펙 버전)은 DB `TB_INTERFACE` 에서 읽어 `InterfaceSpec`/`InterfaceConfig` 객체로 쓴다 (설정 파일 값은 기본값).
- DB 테이블·컬럼 이름은 정의서 §6.6 을 따른다.

## 5. 반드시 코드에 드러나야 하는 동작 (시나리오 근거)

| 위치 | 동작 / 의도된 결함 |
|---|---|
| COL `FtpCollector.download` | 최초 1회 + `RETRY_CNT`(2)회 재시도, 재시도마다 COL-W-1002, 소진 시 COL-E-1003. 타임아웃은 `TB_INTERFACE.TIMEOUT_SEC`. FTP 응답(예: `530 Login incorrect`)을 cause 에 그대로 넣음 |
| COL `FtpCollector.saveLocal` | IOException(예: `No space left on device`) → COL-E-1010 |
| COL `FileStabilityChecker.waitStable` | `stableWaitSec <= 0` 이면 확인 없이 통과 + COL-W-1021(literal). 아니면 size 를 두 번 비교 |
| COL `HttpEdiCollector.request` | java.net.http.HttpClient, 1 + retryCnt 회, 재시도마다 COL-W-1102, 소진 시 COL-E-1103. 백오프 sleep |
| COL `SshCommandExecutor` | JSch. `StrictHostKeyChecking=yes`, known_hosts 사용 → 호스트 키 변경 시 `HostKey has been changed`/`Host key verification failed` 예외 → COL-E-1201. 인증 실패 COL-E-1203 |
| COL `WorkerProcessPool` | 서버당 `process.count`(16) 워커, 인터페이스를 워커에 해시로 분배 |
| PRS `FileAssigner.assign` | **라운드로빈**(`assign.strategy=ROUND_ROBIN`), 파일 크기를 보지 않음 (`// TODO 파일 크기 기반 분배 검토`) |
| PRS `ParseWorker.run` | **파일 전체를 메모리에 적재**(`Files.readAllBytes`)한 뒤 파싱, 결과 리스트도 메모리 보관. OutOfMemoryError catch → PRS-E-2302 후 rethrow(프로세스 종료). 지연 시 PRS-W-2301 |
| PRS `FileSizeGuard.check` | 1GB 초과면 경고(PRS-W-2040)만 하고 계속 처리 |
| PRS `ScannerResultXmlParser.checkSchemaVersion` | `schema.supported.scn` 목록에 없으면 PRS-E-2015(literal) 후 파싱 중단 |
| PRS `ParseResultDao.saveSummary` | **결함**: try-with-resources 없이 `pool.getConnection()` → 배치 INSERT → commit → close. 예외 경로에서 커넥션 미반환. (같은 파일의 다른 메서드는 정상 try-with-resources) |
| SND `RvPublisher` | `SequenceGenerator.next(subject)` 로 subject 별 SEQ_NO, 메시지에 LOT_ID·TXID·SEQ_NO. 송신 성공해도 수신은 보장 안 됨(주석으로 non-buffered 특성 명시). SendHistoryDao 기록 |
| SND `ReprocessListener` | `FAB1.PHT.CTRL.REPROCESS` 구독, 요청 수 제한 없음 → 큐 적체 시 SND-W-3105 |
| PRC `RvResultListener.onMsg` | subject 별 seq 검사(PRC-E-4030, PRC-W-4031). **결함**: 수신 콜백 스레드에서 매핑·판정·저장까지 동기 처리 (처리가 밀리면 RV 큐 적체 → slow consumer). advisory 콜백 onAdvisory → PRC-W-4032. checkIdle 타이머 → PRC-W-4105 |
| PRC `AggregationBatch.run` | `agg.batch.server` 와 자기 서버가 같을 때만 실행. **중복 실행 방지(lock 파일·DB 플래그) 없음**. `agg.batch.commit.rows=0` 이면 전체 처리 후 마지막에 한 번 커밋 (장기 트랜잭션) |
| PRC `ProcessHistoryDao.saveResult` | `SELECT ... FOR UPDATE WAIT {lock.wait.timeout.sec}` → ORA-30006/ORA-00054 시 PRC-E-4021 |
| PRC `RecipeMapper`, `ReticleValidator`, `LithoCellMatcher`, `SpecJudge` | 기준정보 캐시(5분 갱신) 조회, 각 알람 |
| PRC `PrcApiServer` | UI 용 REST(포트 `api.port`), stop() 에서 PRC-W-4301 |
| COM `DbConnectionPool` | `db.pool.min/max`, `acquire.timeout.ms`. 접속 예외를 ORA 코드로 분류: 1017/28000/28001 → COM-F-9002, 18/20 → COM-E-9004, 그 외 → COM-F-9001. 획득 대기 초과 → COM-E-9003. 주기적으로 Pool status 로그 |
| COM `RvTransportWrapper` | TIBCO RV(`com.tibco.tibrv`) 래퍼. advisory 구독(`_RV.>`) → `RV advisory:` 로그(sourcetype pht:rv 로 수집됨) |
| COM `JvmStatsReporter` | GC pause, heap 사용량 로그 (contract LOGS jvm.*) |
| MON `ThresholdChecker` | CPU `cpu.warn.pct` 를 **연속 2회** 초과 시 MON-W-6001 (1회 단발은 알람 없음), swap `swap.warn.pct`(메모리 대비 %), mem |
| MON `ProcessWatcher` | 워커 종료 감지(exit code, OOM 여부: hs_err / `java.lang.OutOfMemoryError` 로그), 처리 중 Lot·파일 기록, 자동 재기동, heartbeat, GC pause(MON-W-6030 literal) |
| MON `DbSessionMonitor` | 5분마다 `V$SESSION` 조회(실제 SQL 작성: `status`, `last_call_et`, `blocking_session`, `machine`, `program`, `module`, `sql_id`), 결과를 `TB_DB_SESSION_HIST` 에 저장. 장기·blocking·세션 수 알람 |

## 6. C# UI (sample_system/csharp/PhotoMonitorUI)

- .NET 8 WPF, MVVM. `PhotoMonitorUI.csproj`, `App.xaml(.cs)`, `MainWindow.xaml(.cs)`, `ViewModels/AlarmListViewModel.cs`, `Services/ApiClient.cs`, `Services/ReprocessService.cs`, `Services/AlarmClient.cs`, `Models/AlarmItem.cs`, `appsettings.json`.
- 알람: `AlarmClient.Raise("UI-E-5001", ctx, $"API server connection failed: host={host}, timeout={timeoutMs}ms");`
  — 보간 문자열 내용이 contract 의 template 과 **동일**해야 한다 (`$"..."` 안의 `{변수}` 이름까지).
- AlarmClient 는 로컬 파일 로그(Serilog 형식 가정) + API 서버로 알람 전송.

## 7. 스타일

- 주석은 한국어 위주(실제 사내 코드처럼), 클래스 상단에 역할 설명. 너무 장황하지 않게.
- 파일당 40~200줄. 알람이 없는 보조 클래스도 필요한 만큼 둔다 (모델, DTO 등).
- 외부 라이브러리 API 는 실제 시그니처에 가깝게 (FTPClient, JSch, HttpClient, TibrvListener 등). 확신 없는 API 는 래퍼 인터페이스 뒤에 숨긴다.
- **시나리오 이름(S1, S24 등)이나 "의도된 결함" 같은 표현을 코드에 쓰지 않는다.** 결함은 평범한 코드처럼 보여야 한다.
