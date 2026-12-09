namespace PhotoMonitorUI.Models;

/// <summary>
/// UI 알람 발생 시 함께 기록하는 부가 정보.
/// 백엔드 AlarmContext(Java)와 같은 의미로 Lot ID 를 주 상관 키로 쓴다.
/// </summary>
/// <param name="Screen">알람이 발생한 화면/구성요소 (AlarmList, ProcessStatus, ApiClient 등)</param>
/// <param name="LotId">관련 Lot ID (없으면 null)</param>
/// <param name="EqpId">관련 설비 ID (없으면 null)</param>
public sealed record AlarmContext(string Screen, string? LotId = null, string? EqpId = null)
{
    /// <summary>화면 이름만으로 컨텍스트 생성</summary>
    public static AlarmContext For(string screen) => new(screen);

    /// <summary>Lot ID 추가</summary>
    public AlarmContext WithLot(string? lotId) => this with { LotId = lotId };

    /// <summary>설비 ID 추가</summary>
    public AlarmContext WithEqp(string? eqpId) => this with { EqpId = eqpId };
}
