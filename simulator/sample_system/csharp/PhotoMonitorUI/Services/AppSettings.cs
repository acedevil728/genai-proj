using System.IO;
using System.Text.Json;

namespace PhotoMonitorUI.Services;

/// <summary>
/// UI 설정 (appsettings.json).
/// API 서버(PrcApiServer, PHT-PRC-01:8090) 주소와 타임아웃, 화면 갱신 주기, 재처리 요청 한도를 가진다.
/// 파일이 없거나 형식이 잘못되면 기본값으로 기동한다.
/// </summary>
public sealed class AppSettings
{
    /// <summary>API 서버 기본 주소</summary>
    public string ApiBaseUrl { get; init; } = "http://PHT-PRC-01:8090";

    /// <summary>HTTP 호출 타임아웃(ms). 초과 시 연결 실패로 처리</summary>
    public int TimeoutMs { get; init; } = 5000;

    /// <summary>응답 지연 경고 기준(ms)</summary>
    public int SlowResponseMs { get; init; } = 3000;

    /// <summary>알람 목록 자동 갱신 주기(초)</summary>
    public int RefreshIntervalSec { get; init; } = 30;

    /// <summary>재처리 요청 1건당 최대 Lot 수</summary>
    public int ReprocessMaxLots { get; init; } = 50;

    /// <summary>알람 목록 조회 범위(시간)</summary>
    public int AlarmLookbackHours { get; init; } = 24;

    /// <summary>알람 목록 최대 조회 건수</summary>
    public int AlarmMaxRows { get; init; } = 500;

    /// <summary>UI 알람 로컬 로그 경로 (일자별 롤링)</summary>
    public string AlarmLogPath { get; init; } = @"logs\PhotoMonitorUI-.log";

    /// <summary>UI 알람을 API 서버로 전달하는 경로</summary>
    public string AlarmForwardPath { get; init; } = "/api/alarms/ui";

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        ReadCommentHandling = JsonCommentHandling.Skip,
        AllowTrailingCommas = true,
    };

    /// <summary>
    /// 실행 폴더의 appsettings.json 을 읽는다.
    /// 로거가 아직 초기화되기 전이므로 실패해도 예외를 던지지 않고 기본값을 돌려준다.
    /// </summary>
    public static AppSettings Load(string? path = null)
    {
        path ??= Path.Combine(AppContext.BaseDirectory, "appsettings.json");
        try
        {
            if (!File.Exists(path))
            {
                return new AppSettings();
            }

            var json = File.ReadAllText(path);
            return JsonSerializer.Deserialize<AppSettings>(json, JsonOptions) ?? new AppSettings();
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            // 설정 파일 손상 시 기본값으로 기동 (운영자 PC 배포 오류 대비)
            System.Diagnostics.Debug.WriteLine($"appsettings.json load failed, using defaults: {ex.Message}");
            return new AppSettings();
        }
    }
}
