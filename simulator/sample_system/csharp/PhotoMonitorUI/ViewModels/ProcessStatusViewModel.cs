using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using PhotoMonitorUI.Models;
using PhotoMonitorUI.Services;
using Serilog;

namespace PhotoMonitorUI.ViewModels;

/// <summary>
/// Lot 처리 현황 조회 + 수동 재처리 요청 화면.
/// - 조회: Lot ID 로 COL/PRS/SND/PRC 단계별 결과를 본다.
/// - 재처리: Lot ID 여러 개(줄바꿈·콤마·공백 구분)를 입력해 재전송을 요청한다. 1회 최대 ReprocessMaxLots 개.
/// </summary>
public sealed class ProcessStatusViewModel : ObservableObject
{
    private static readonly ILogger Log = AlarmClient.For(nameof(ProcessStatusViewModel));

    private static readonly char[] LotSeparators = { '\r', '\n', ',', ';', ' ', '\t' };

    private readonly ApiClient _api;
    private readonly ReprocessService _reprocess;

    private string _lotId = string.Empty;
    private LotStatus? _current;
    private string _reprocessInput = string.Empty;
    private string _selectedScope = "ALL";
    private string _message = string.Empty;

    public ProcessStatusViewModel(ApiClient api, ReprocessService reprocess)
    {
        _api = api;
        _reprocess = reprocess;
        SearchCommand = new AsyncRelayCommand(SearchAsync, () => !string.IsNullOrWhiteSpace(LotId));
        RequestReprocessCommand = new AsyncRelayCommand(RequestReprocessAsync);
        UseCurrentLotCommand = new RelayCommand(() => ReprocessInput = Current?.LotId ?? ReprocessInput);
    }

    /// <summary>재처리 전 확인창 (View 에서 주입). null 이면 확인 없이 진행</summary>
    public Func<string, bool>? Confirm { get; set; }

    public ObservableCollection<LotStepStatus> Steps { get; } = new();

    public IReadOnlyList<string> Scopes => ReprocessService.Scopes;

    public int MaxLots => _reprocess.MaxLots;

    public IAsyncRelayCommand SearchCommand { get; }
    public IAsyncRelayCommand RequestReprocessCommand { get; }
    public IRelayCommand UseCurrentLotCommand { get; }

    public string LotId
    {
        get => _lotId;
        set { if (SetProperty(ref _lotId, value)) SearchCommand.NotifyCanExecuteChanged(); }
    }

    public LotStatus? Current
    {
        get => _current;
        private set => SetProperty(ref _current, value);
    }

    public string ReprocessInput
    {
        get => _reprocessInput;
        set => SetProperty(ref _reprocessInput, value);
    }

    public string SelectedScope
    {
        get => _selectedScope;
        set => SetProperty(ref _selectedScope, value);
    }

    /// <summary>화면 하단 안내 문구</summary>
    public string Message
    {
        get => _message;
        private set => SetProperty(ref _message, value);
    }

    private async Task SearchAsync()
    {
        var lotId = LotId.Trim().ToUpperInvariant();
        Steps.Clear();
        Current = null;
        try
        {
            var status = await _api.GetJsonAsync<LotStatus>($"/api/lots/{Uri.EscapeDataString(lotId)}/status");
            if (status is null)
            {
                Message = $"Lot {lotId} 처리 이력이 없습니다.";
                return;
            }

            Current = status;
            foreach (var step in status.Steps)
            {
                Steps.Add(step);
            }
            Message = status.IsCompleted
                ? $"Lot {lotId}: 전 단계 완료"
                : $"Lot {lotId}: 미완료 단계 있음 (최근 알람 {status.LastAlarmCode ?? "-"})";
        }
        catch (ApiUnavailableException ex)
        {
            Message = ex.Message;
        }
        catch (HttpRequestException ex) when (ex.StatusCode == System.Net.HttpStatusCode.NotFound)
        {
            Message = $"Lot {lotId} 처리 이력이 없습니다.";
        }
        catch (Exception ex)
        {
            Log.Warning(ex, "Lot status query failed: lot={Lot}", lotId);
            Message = $"조회 실패: {ex.Message}";
        }
    }

    private async Task RequestReprocessAsync()
    {
        var lots = ParseLots(ReprocessInput);
        if (lots.Count == 0)
        {
            Message = "재처리할 Lot ID 를 입력하세요.";
            return;
        }
        if (lots.Count > MaxLots)
        {
            // UI 에서 먼저 막는다 (ReprocessService 에서도 한 번 더 확인)
            Message = $"한 번에 최대 {MaxLots}개 Lot 까지 요청할 수 있습니다. (입력 {lots.Count}개)";
            return;
        }
        if (Confirm is not null && !Confirm($"{lots.Count}개 Lot 재처리를 요청합니다. (범위: {SelectedScope})"))
        {
            return;
        }

        var requester = $"{Environment.UserName}@{Environment.MachineName}";
        try
        {
            var result = await _reprocess.RequestAsync(lots, SelectedScope, requester);
            Message = result.AllAccepted
                ? $"재처리 요청 완료: {result.Accepted.Count}건"
                : $"재처리 요청 일부 실패: 성공 {result.Accepted.Count}건, 실패 {result.Failed.Count}건 ({string.Join(", ", result.Failed)})";
        }
        catch (ArgumentException ex)
        {
            Message = ex.Message;
        }
    }

    /// <summary>입력 문자열 → 중복 제거한 Lot ID 목록 (대문자)</summary>
    private static List<string> ParseLots(string input) =>
        input.Split(LotSeparators, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
             .Select(s => s.ToUpperInvariant())
             .Distinct()
             .ToList();
}
