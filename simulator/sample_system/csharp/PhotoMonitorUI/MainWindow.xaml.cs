using System.Windows;
using PhotoMonitorUI.ViewModels;

namespace PhotoMonitorUI;

/// <summary>
/// 메인 화면. 탭 두 개(알람 목록 / Lot 처리 현황·재처리)에 각각 뷰모델을 연결한다.
/// 화면 로직은 뷰모델에 두고, 여기서는 수명 관리(타이머 시작·정지)와 확인창만 담당한다.
/// </summary>
public partial class MainWindow : Window
{
    private readonly AlarmListViewModel _alarmList;
    private readonly ProcessStatusViewModel _processStatus;

    public MainWindow(AlarmListViewModel alarmList, ProcessStatusViewModel processStatus, Uri apiBase)
    {
        InitializeComponent();

        _alarmList = alarmList;
        _processStatus = processStatus;

        AlarmTab.DataContext = _alarmList;
        ProcessTab.DataContext = _processStatus;
        ApiText.Text = $"API: {apiBase}";

        // 재처리 요청은 되돌릴 수 없으므로 확인창을 띄운다
        _processStatus.Confirm = text =>
            MessageBox.Show(this, text, "재처리 요청", MessageBoxButton.OKCancel, MessageBoxImage.Question)
            == MessageBoxResult.OK;
    }

    private void OnLoaded(object sender, RoutedEventArgs e)
    {
        // 첫 조회 + 자동 갱신 시작
        _alarmList.Start();
    }

    private void OnClosed(object? sender, EventArgs e)
    {
        _alarmList.Stop();
    }
}
