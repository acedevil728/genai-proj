using System.Text.Json.Serialization;
using PhotoMonitorUI.Models;
using Serilog;

namespace PhotoMonitorUI.Services;

/// <summary>
/// 수동 재처리 요청.
/// UI → API 서버(POST /api/reprocess) → API 서버가 RV FAB1.PHT.CTRL.REPROCESS 로 발행
/// → SND ReprocessListener 가 파싱 결과를 다시 RV 로 송신한다.
/// 요청 1건당 Lot 수는 ReprocessMaxLots(기본 50) 로 제한한다. Lot 단위로 API 를 호출한다.
/// </summary>
public sealed class ReprocessService
{
    private static readonly ILogger Log = AlarmClient.For(nameof(ReprocessService));

    /// <summary>재처리 범위: ALL(전체 subject), TRK(Track Summary/Event), SCN(Scanner Result/Event)</summary>
    public static readonly IReadOnlyList<string> Scopes = new[] { "ALL", "TRK", "SCN" };

    private readonly ApiClient _api;
    private readonly int _maxLots;

    public ReprocessService(ApiClient api, AppSettings settings)
    {
        _api = api;
        _maxLots = settings.ReprocessMaxLots;
    }

    public int MaxLots => _maxLots;

    /// <summary>
    /// Lot 목록 재처리 요청. 일부 Lot 이 실패해도 나머지는 계속 요청한다.
    /// </summary>
    /// <exception cref="ArgumentException">Lot 수가 0 이거나 최대 건수를 넘을 때</exception>
    public async Task<ReprocessResult> RequestAsync(IReadOnlyList<string> lotIds, string scope, string requester,
        CancellationToken ct = default)
    {
        if (lotIds.Count == 0)
        {
            throw new ArgumentException("재처리할 Lot 이 없습니다.", nameof(lotIds));
        }
        if (lotIds.Count > _maxLots)
        {
            throw new ArgumentException($"한 번에 최대 {_maxLots}개 Lot 까지 요청할 수 있습니다. (입력 {lotIds.Count}개)",
                nameof(lotIds));
        }

        var accepted = new List<string>();
        var failed = new List<string>();
        Log.Information("Reprocess request start: lots={Count}, scope={Scope}, requester={Requester}",
            lotIds.Count, scope, requester);

        foreach (var lotId in lotIds)
        {
            ct.ThrowIfCancellationRequested();

            string status;
            try
            {
                var body = new ReprocessRequest(lotId, scope, requester, DateTimeOffset.Now);
                using var response = await _api.PostJsonAsync("/api/reprocess", body, ct);
                status = ((int)response.StatusCode).ToString();

                if (response.IsSuccessStatusCode)
                {
                    accepted.Add(lotId);
                    continue;
                }
            }
            catch (ApiUnavailableException)
            {
                // 연결 실패 알람(UI-E-5001)은 ApiClient 에서 기록됨. 여기서는 Lot 단위 실패만 남긴다.
                status = "NO_CONNECTION";
            }

            // 4xx: 대상 Lot 없음·요청 형식 오류, 5xx: 서버 RV 발행 실패 등
            AlarmClient.Raise("UI-E-5003", AlarmContext.For("Reprocess").WithLot(lotId),
                $"Reprocess request failed: lot={lotId}, status={status}");
            failed.Add(lotId);
        }

        Log.Information("Reprocess request end: accepted={Accepted}, failed={Failed}", accepted.Count, failed.Count);
        return new ReprocessResult(accepted, failed);
    }

    /// <summary>POST /api/reprocess 요청 본문</summary>
    private sealed record ReprocessRequest(
        [property: JsonPropertyName("lot_id")] string LotId,
        [property: JsonPropertyName("scope")] string Scope,
        [property: JsonPropertyName("requester")] string Requester,
        [property: JsonPropertyName("request_time")] DateTimeOffset RequestTime);
}

/// <summary>재처리 요청 결과</summary>
public sealed record ReprocessResult(IReadOnlyList<string> Accepted, IReadOnlyList<string> Failed)
{
    public bool AllAccepted => Failed.Count == 0;
}
