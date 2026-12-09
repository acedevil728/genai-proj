using System.Text.Json.Serialization;

namespace PhotoMonitorUI.Models;

/// <summary>
/// Lot 처리 현황 (GET /api/lots/{lotId}/status).
/// 수집(COL) → 파싱(PRS) → RV 발행(SND) → 수신·판정(PRC) 단계별 결과를 보여준다.
/// </summary>
public sealed class LotStatus
{
    [JsonPropertyName("lot_id")]
    public string LotId { get; set; } = string.Empty;

    [JsonPropertyName("eqp_id")]
    public string? EqpId { get; set; }

    [JsonPropertyName("cell_id")]
    public string? CellId { get; set; }

    [JsonPropertyName("product")]
    public string? Product { get; set; }

    [JsonPropertyName("layer")]
    public string? Layer { get; set; }

    [JsonPropertyName("wafer_cnt")]
    public int WaferCount { get; set; }

    [JsonPropertyName("track_in_dt")]
    public DateTimeOffset? TrackIn { get; set; }

    [JsonPropertyName("track_out_dt")]
    public DateTimeOffset? TrackOut { get; set; }

    /// <summary>단계별 처리 결과 (모듈 순서대로)</summary>
    [JsonPropertyName("steps")]
    public List<LotStepStatus> Steps { get; set; } = new();

    /// <summary>해당 Lot 으로 발생한 최근 알람 코드</summary>
    [JsonPropertyName("last_alarm_code")]
    public string? LastAlarmCode { get; set; }

    /// <summary>모든 단계가 OK 인지</summary>
    [JsonIgnore]
    public bool IsCompleted => Steps.Count > 0 && Steps.All(s => s.Result == "OK");
}

/// <summary>
/// Lot 단계별 처리 결과 한 행.
/// 같은 Lot 이 여러 파일(TXID)로 나뉘면 TXID 별로 여러 행이 온다.
/// </summary>
public sealed class LotStepStatus
{
    /// <summary>COL / PRS / SND / PRC</summary>
    [JsonPropertyName("module")]
    public string Module { get; set; } = string.Empty;

    /// <summary>IF_ID 또는 RV subject 등 단계 대상</summary>
    [JsonPropertyName("target")]
    public string? Target { get; set; }

    [JsonPropertyName("txid")]
    public string? TxId { get; set; }

    [JsonPropertyName("server_id")]
    public string? ServerId { get; set; }

    [JsonPropertyName("proc_id")]
    public string? ProcId { get; set; }

    /// <summary>OK / FAIL / RUNNING / MISSING</summary>
    [JsonPropertyName("result")]
    public string Result { get; set; } = string.Empty;

    [JsonPropertyName("event_dt")]
    public DateTimeOffset? EventTime { get; set; }

    [JsonPropertyName("elapsed_ms")]
    public long? ElapsedMs { get; set; }

    [JsonPropertyName("err_msg")]
    public string? ErrorMessage { get; set; }

    [JsonIgnore]
    public string EventTimeText => EventTime?.ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss") ?? "-";
}
