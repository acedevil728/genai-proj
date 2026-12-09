using System.IO;
using System.Net.Http;
using System.Net.Http.Json;
using System.Runtime.CompilerServices;
using PhotoMonitorUI.Models;
using Serilog;
using Serilog.Core;
using Serilog.Events;

namespace PhotoMonitorUI.Services;

/// <summary>
/// UI 알람 발생 유틸 (백엔드 AlarmManager 의 C# 대응).
/// 1) 로컬 파일 로그(Serilog)에 ALARM 라인을 남기고
/// 2) API 서버(POST {AlarmForwardPath})로 알람 이벤트를 전달한다. API 서버가 TB_ALARM_HIST 저장과
///    RV FAB1.PHT.ALARM.UI 브로드캐스트를 대신 수행한다.
/// API 서버 전달은 비동기·best-effort 이며 실패해도 다시 알람을 올리지 않는다 (재귀 방지).
/// 따라서 API 서버가 내려가 있는 동안의 UI 알람은 운영자 PC 로컬 로그에만 남는다.
/// </summary>
public static class AlarmClient
{
    private const string ProcessName = "PhotoMonitorUI";

    private const string OutputTemplate =
        "{Timestamp:yyyy-MM-dd HH:mm:ss.fff} {Lvl,-5} [{MachineName}] [ui] [{Src}] {Message:lj}{NewLine}{Exception}";

    private static ILogger _log = Logger.None;
    private static HttpClient? _http;
    private static string _forwardPath = "/api/alarms/ui";

    /// <summary>앱 기동 시 1회 호출</summary>
    public static void Initialize(AppSettings settings)
    {
        var logPath = Path.IsPathRooted(settings.AlarmLogPath)
            ? settings.AlarmLogPath
            : Path.Combine(AppContext.BaseDirectory, settings.AlarmLogPath);

        _log = new LoggerConfiguration()
            .MinimumLevel.Debug()
            .Enrich.WithMachineName()
            .Enrich.With(new LevelNameEnricher())
            .WriteTo.File(logPath,
                rollingInterval: RollingInterval.Day,
                retainedFileCountLimit: 30,
                outputTemplate: OutputTemplate)
            .CreateLogger();

        // 알람 전달 전용 HttpClient. ApiClient 와 분리해 API 장애 시 알람이 알람을 부르는 일을 막는다.
        _http = new HttpClient
        {
            BaseAddress = new Uri(settings.ApiBaseUrl),
            Timeout = TimeSpan.FromMilliseconds(Math.Min(settings.TimeoutMs, 3000)),
        };
        _forwardPath = settings.AlarmForwardPath;
    }

    /// <summary>일반 로그용 로거 (Src = 클래스명)</summary>
    public static ILogger For(string source) => _log.ForContext("Src", source);

    /// <summary>
    /// 알람 발생. 레벨은 코드의 두 번째 자리(F/E/W/I)로 정한다.
    /// 로그의 [Class:line] 은 호출 위치(CallerFilePath/CallerLineNumber)로 채운다.
    /// </summary>
    public static void Raise(string code, AlarmContext ctx, string message,
        [CallerFilePath] string callerFile = "",
        [CallerLineNumber] int callerLine = 0)
    {
        var level = ParseLevel(code);
        var src = $"{Path.GetFileNameWithoutExtension(callerFile)}:{callerLine}";

        _log.ForContext("Src", src).Write(ToLogLevel(level),
            "ALARM code={Code} lot={Lot} eqp={Eqp} screen={Screen} msg=\"{Msg}\"",
            code, ctx.LotId ?? "-", ctx.EqpId ?? "-", ctx.Screen, message);

        var evt = new UiAlarmEvent(
            AlarmCode: code,
            Level: level,
            Module: "UI",
            Server: Environment.MachineName,
            Process: ProcessName,
            OccurTime: DateTimeOffset.Now.ToString("yyyy-MM-ddTHH:mm:ss.fffzzz"),
            LotId: ctx.LotId,
            EqpId: ctx.EqpId,
            Message: message);

        // UI 스레드를 막지 않도록 fire-and-forget
        _ = ForwardAsync(evt);
    }

    /// <summary>종료 시 로그 버퍼 정리</summary>
    public static void Shutdown()
    {
        (_log as IDisposable)?.Dispose();
        _http?.Dispose();
    }

    private static async Task ForwardAsync(UiAlarmEvent evt)
    {
        if (_http is null)
        {
            return;
        }

        try
        {
            using var resp = await _http.PostAsJsonAsync(_forwardPath, evt).ConfigureAwait(false);
            if (!resp.IsSuccessStatusCode)
            {
                For(nameof(AlarmClient)).Warning("Alarm forward rejected: code={Code}, status={Status}",
                    evt.AlarmCode, (int)resp.StatusCode);
            }
        }
        catch (Exception ex)
        {
            // 전달 실패는 로컬 로그만 남긴다 (Raise 재호출 금지)
            For(nameof(AlarmClient)).Warning("Alarm forward failed: code={Code}, cause={Cause}",
                evt.AlarmCode, ex.Message);
        }
    }

    private static string ParseLevel(string code)
    {
        var parts = code.Split('-');
        return parts.Length >= 3 ? parts[1] : "E";
    }

    private static LogEventLevel ToLogLevel(string level) => level switch
    {
        "F" => LogEventLevel.Fatal,
        "E" => LogEventLevel.Error,
        "W" => LogEventLevel.Warning,
        _ => LogEventLevel.Information,
    };

    /// <summary>API 서버로 보내는 알람 이벤트 (백엔드 알람 이벤트 양식과 동일한 키)</summary>
    private sealed record UiAlarmEvent(
        [property: System.Text.Json.Serialization.JsonPropertyName("alarm_code")] string AlarmCode,
        [property: System.Text.Json.Serialization.JsonPropertyName("level")] string Level,
        [property: System.Text.Json.Serialization.JsonPropertyName("module")] string Module,
        [property: System.Text.Json.Serialization.JsonPropertyName("server")] string Server,
        [property: System.Text.Json.Serialization.JsonPropertyName("process")] string Process,
        [property: System.Text.Json.Serialization.JsonPropertyName("occur_time")] string OccurTime,
        [property: System.Text.Json.Serialization.JsonPropertyName("lot_id")] string? LotId,
        [property: System.Text.Json.Serialization.JsonPropertyName("eqp_id")] string? EqpId,
        [property: System.Text.Json.Serialization.JsonPropertyName("message")] string Message);

    /// <summary>로그 레벨을 백엔드 로그와 같은 표기(INFO/WARN/ERROR)로 맞춘다</summary>
    private sealed class LevelNameEnricher : ILogEventEnricher
    {
        public void Enrich(LogEvent logEvent, ILogEventPropertyFactory propertyFactory)
        {
            var name = logEvent.Level switch
            {
                LogEventLevel.Verbose => "TRACE",
                LogEventLevel.Debug => "DEBUG",
                LogEventLevel.Information => "INFO",
                LogEventLevel.Warning => "WARN",
                LogEventLevel.Error => "ERROR",
                _ => "FATAL",
            };
            logEvent.AddPropertyIfAbsent(propertyFactory.CreateProperty("Lvl", name));
        }
    }
}
