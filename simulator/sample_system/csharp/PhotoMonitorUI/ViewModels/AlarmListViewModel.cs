using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Windows.Data;
using System.Windows.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using PhotoMonitorUI.Models;
using PhotoMonitorUI.Services;
using Serilog;

namespace PhotoMonitorUI.ViewModels;

/// <summary>
/// 알람 목록 화면.
/// RefreshIntervalSec(기본 30초)마다 API 서버에서 최근 AlarmLookbackHours 시간의 알람을 다시 읽는다.
/// 모듈·레벨·Lot ID 필터는 화면(ICollectionView)에서만 적용한다.
/// </summary>
public sealed class AlarmListViewModel : ObservableObject
{
    private static readonly ILogger Log = AlarmClient.For(nameof(AlarmListViewModel));

    public static readonly IReadOnlyList<string> ModuleOptions =
        new[] { "ALL", "COL", "PRS", "SND", "PRC", "UI", "MON", "COM" };

    public static readonly IReadOnlyList<string> LevelOptions = new[] { "ALL", "F", "E", "W", "I" };

    private readonly ApiClient _api;
    private readonly AppSettings _settings;
    private readonly DispatcherTimer _timer;
    private bool _isRefreshing;

    private string _selectedModule = "ALL";
    private string _selectedLevel = "ALL";
    private string _lotFilter = string.Empty;
    private string _statusText = "대기";
    private DateTime? _lastRefreshed;
    private AlarmItem? _selectedAlarm;

    public AlarmListViewModel(ApiClient api, AppSettings settings)
    {
        _api = api;
        _settings = settings;

        AlarmsView = CollectionViewSource.GetDefaultView(Alarms);
        AlarmsView.Filter = FilterAlarm;
        AlarmsView.SortDescriptions.Add(new SortDescription(nameof(AlarmItem.OccurTime), ListSortDirection.Descending));

        RefreshCommand = new AsyncRelayCommand(RefreshAsync);

        _timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(settings.RefreshIntervalSec) };
        _timer.Tick += async (_, _) => await RefreshAsync();
    }

    public ObservableCollection<AlarmItem> Alarms { get; } = new();

    public ICollectionView AlarmsView { get; }

    public IAsyncRelayCommand RefreshCommand { get; }

    public string SelectedModule
    {
        get => _selectedModule;
        set { if (SetProperty(ref _selectedModule, value)) AlarmsView.Refresh(); }
    }

    public string SelectedLevel
    {
        get => _selectedLevel;
        set { if (SetProperty(ref _selectedLevel, value)) AlarmsView.Refresh(); }
    }

    public string LotFilter
    {
        get => _lotFilter;
        set { if (SetProperty(ref _lotFilter, value)) AlarmsView.Refresh(); }
    }

    public AlarmItem? SelectedAlarm
    {
        get => _selectedAlarm;
        set => SetProperty(ref _selectedAlarm, value);
    }

    public string StatusText
    {
        get => _statusText;
        private set => SetProperty(ref _statusText, value);
    }

    public DateTime? LastRefreshed
    {
        get => _lastRefreshed;
        private set => SetProperty(ref _lastRefreshed, value);
    }

    /// <summary>자동 갱신 시작 (MainWindow Loaded 시점)</summary>
    public void Start()
    {
        _timer.Start();
        _ = RefreshAsync();
    }

    public void Stop() => _timer.Stop();

    /// <summary>
    /// 알람 목록 갱신. 이전 갱신이 끝나지 않았으면 이번 주기는 건너뛴다.
    /// </summary>
    public async Task RefreshAsync()
    {
        if (_isRefreshing)
        {
            return;
        }

        _isRefreshing = true;
        StatusText = "조회 중...";
        try
        {
            var from = DateTimeOffset.Now.AddHours(-_settings.AlarmLookbackHours).ToString("yyyy-MM-ddTHH:mm:sszzz");
            var path = $"/api/alarms?from={Uri.EscapeDataString(from)}&limit={_settings.AlarmMaxRows}";

            var items = await _api.GetJsonAsync<List<AlarmItem>>(path) ?? new List<AlarmItem>();

            Alarms.Clear();
            foreach (var item in items)
            {
                Alarms.Add(item);
            }

            LastRefreshed = DateTime.Now;
            StatusText = $"{items.Count}건 ({LastRefreshed:HH:mm:ss} 갱신)";
            Log.Debug("Alarm list refreshed: count={Count}", items.Count);
        }
        catch (Exception ex)
        {
            // 연결 실패·HTTP 오류·응답 형식 오류 모두 갱신 실패로 본다. 기존 목록은 그대로 둔다.
            string message = ex.Message;
            AlarmClient.Raise("UI-W-5004", AlarmContext.For("AlarmList"),
                $"Alarm list refresh failed: {message}");
            StatusText = $"갱신 실패: {message}";
        }
        finally
        {
            _isRefreshing = false;
        }
    }

    private bool FilterAlarm(object obj)
    {
        if (obj is not AlarmItem a)
        {
            return false;
        }
        if (_selectedModule != "ALL" && a.Module != _selectedModule)
        {
            return false;
        }
        if (_selectedLevel != "ALL" && a.Level != _selectedLevel)
        {
            return false;
        }
        if (!string.IsNullOrWhiteSpace(_lotFilter) &&
            (a.LotId is null || !a.LotId.Contains(_lotFilter.Trim(), StringComparison.OrdinalIgnoreCase)))
        {
            return false;
        }
        return true;
    }
}
