using System.Diagnostics;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using PhotoMonitorUI.Models;
using Serilog;

namespace PhotoMonitorUI.Services;

/// <summary>
/// API 서버(PrcApiServer, PHT-PRC-01:8090) 호출 클라이언트.
/// 모든 HTTP 호출은 SendAsync 를 거치며, 여기서 연결 실패(UI-E-5001)와 응답 지연(UI-W-5002)을 기록한다.
/// API 서버는 PRC-01 한 대에서만 동작하므로 PRC-01 재기동·배포 중에는 UI 전체 조회가 실패한다.
/// </summary>
public sealed class ApiClient : IDisposable
{
    private static readonly ILogger Log = AlarmClient.For(nameof(ApiClient));

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly HttpClient _http;
    private readonly AppSettings _settings;

    public ApiClient(AppSettings settings)
    {
        _settings = settings;
        _http = new HttpClient
        {
            BaseAddress = new Uri(settings.ApiBaseUrl),
            Timeout = TimeSpan.FromMilliseconds(settings.TimeoutMs),
        };
        _http.DefaultRequestHeaders.Add("X-Client", $"PhotoMonitorUI/{Environment.MachineName}");
    }

    /// <summary>API 기본 주소 (상태 표시줄용)</summary>
    public Uri BaseAddress => _http.BaseAddress!;

    /// <summary>GET 후 JSON 역직렬화. HTTP 오류 코드는 HttpRequestException 으로 던진다.</summary>
    public async Task<T?> GetJsonAsync<T>(string path, CancellationToken ct = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, path);
        using var response = await SendAsync(request, ct);

        if (!response.IsSuccessStatusCode)
        {
            throw new HttpRequestException(
                $"HTTP {(int)response.StatusCode} {response.ReasonPhrase}: {path}", null, response.StatusCode);
        }

        return await response.Content.ReadFromJsonAsync<T>(JsonOptions, ct);
    }

    /// <summary>POST(JSON). 응답 코드 판단은 호출자가 한다.</summary>
    public async Task<HttpResponseMessage> PostJsonAsync<TBody>(string path, TBody body, CancellationToken ct = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, path)
        {
            Content = JsonContent.Create(body, options: JsonOptions),
        };
        return await SendAsync(request, ct);
    }

    /// <summary>
    /// 공통 송신. 타임아웃은 HttpClient.Timeout(TimeoutMs) 으로 걸리며 TaskCanceledException 으로 나온다.
    /// 호출자가 직접 취소한 경우(ct)는 연결 실패로 보지 않는다.
    /// </summary>
    public async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct = default)
    {
        string host = _http.BaseAddress!.Host;
        int timeoutMs = _settings.TimeoutMs;
        string path = request.RequestUri?.ToString() ?? "-";

        var sw = Stopwatch.StartNew();
        HttpResponseMessage response;
        try
        {
            response = await _http.SendAsync(request, HttpCompletionOption.ResponseContentRead, ct);
        }
        catch (Exception ex) when (ex is HttpRequestException ||
                                   (ex is TaskCanceledException && !ct.IsCancellationRequested))
        {
            // 연결 거부·DNS 실패·타임아웃 → API 서버 연결 실패
            Log.Warning(ex, "API call error: {Method} {Path}, elapsed={Elapsed}ms",
                request.Method, path, sw.ElapsedMilliseconds);
            AlarmClient.Raise("UI-E-5001", AlarmContext.For(nameof(ApiClient)),
                $"API server connection failed: host={host}, timeout={timeoutMs}ms");
            throw new ApiUnavailableException(host, ex);
        }
        sw.Stop();

        long elapsedMs = sw.ElapsedMilliseconds;
        if (elapsedMs > _settings.SlowResponseMs)
        {
            // 응답은 왔지만 느림 (서버 부하, DB 지연 등)
            AlarmClient.Raise("UI-W-5002", AlarmContext.For(nameof(ApiClient)),
                $"API response slow: path={path}, elapsed={elapsedMs}ms");
        }

        Log.Debug("API {Method} {Path} -> {Status} ({Elapsed}ms)",
            request.Method, path, (int)response.StatusCode, elapsedMs);
        return response;
    }

    public void Dispose() => _http.Dispose();
}

/// <summary>
/// API 서버에 연결하지 못했을 때 던지는 예외.
/// 알람(UI-E-5001)은 ApiClient 에서 이미 기록했으므로 호출자는 화면 표시만 하면 된다.
/// </summary>
public sealed class ApiUnavailableException : Exception
{
    public ApiUnavailableException(string host, Exception inner)
        : base($"API 서버({host})에 연결할 수 없습니다: {inner.Message}", inner)
    {
        Host = host;
    }

    public string Host { get; }
}
