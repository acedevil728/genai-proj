using System.Text.Json.Serialization;

namespace PhotoMonitorUI.Models;

/// <summary>
/// 알람 목록 한 행.
/// API 서버 GET /api/alarms 응답(TB_ALARM_HIST 기반)을 그대로 매핑한다.
/// 필드 구성은 알람 이벤트 양식(alarm_id, alarm_code, level, module ...)과 동일하다.
/// </summary>
public sealed class AlarmItem
{
    [JsonPropertyName("alarm_id")]
    public string AlarmId { get; set; } = string.Empty;

    [JsonPropertyName("alarm_code")]
    public string AlarmCode { get; set; } = string.Empty;

    /// <summary>F / E / W / I</summary>
    [JsonPropertyName("level")]
    public string Level { get; set; } = string.Empty;

    /// <summary>COL / PRS / SND / PRC / UI / MON / COM</summary>
    [JsonPropertyName("module")]
    public string Module { get; set; } = string.Empty;

    [JsonPropertyName("server")]
    public string Server { get; set; } = string.Empty;

    [JsonPropertyName("process")]
    public string Process { get; set; } = string.Empty;

    [JsonPropertyName("occur_time")]
    public DateTimeOffset OccurTime { get; set; }

    [JsonPropertyName("lot_id")]
    public string? LotId { get; set; }

    [JsonPropertyName("eqp_id")]
    public string? EqpId { get; set; }

    [JsonPropertyName("wafer_id")]
    public string? WaferId { get; set; }

    [JsonPropertyName("txid")]
    public string? TxId { get; set; }

    [JsonPropertyName("message")]
    public string Message { get; set; } = string.Empty;

    /// <summary>OPEN / ACK / CLOSED</summary>
    [JsonPropertyName("status")]
    public string? Status { get; set; }

    /// <summary>화면 표시용 레벨명</summary>
    [JsonIgnore]
    public string LevelText => Level switch
    {
        "F" => "Fatal",
        "E" => "Error",
        "W" => "Warning",
        "I" => "Info",
        _ => Level,
    };

    /// <summary>화면 표시용 발생 시각 (로컬 시간)</summary>
    [JsonIgnore]
    public string OccurTimeText => OccurTime.ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss");
}
