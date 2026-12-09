using System.Windows;
using System.Windows.Threading;
using PhotoMonitorUI.Models;
using PhotoMonitorUI.Services;
using PhotoMonitorUI.ViewModels;
using Serilog;

namespace PhotoMonitorUI;

/// <summary>
/// 앱 진입점 (App.xaml 코드 비하인드).
/// 설정 로드 → 알람/로그 초기화 → 서비스·뷰모델 구성 → MainWindow 표시.
/// 처리되지 않은 UI 예외는 UI-E-5010 으로 기록하고 앱은 계속 실행한다.
/// </summary>
public partial class App : Application
{
    private ApiClient? _api;

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        var settings = AppSettings.Load();

        // AlarmClient 를 가장 먼저 초기화해야 이후 클래스의 로거가 파일로 나간다
        AlarmClient.Initialize(settings);
        var log = AlarmClient.For(nameof(App));
        log.Information("PhotoMonitorUI start: version={Version}, api={Api}, timeout={Timeout}ms, refresh={Refresh}s",
            typeof(App).Assembly.GetName().Version, settings.ApiBaseUrl, settings.TimeoutMs, settings.RefreshIntervalSec);

        // 백그라운드 스레드 예외는 로그만 남긴다 (UI 알람 대상은 Dispatcher 예외)
        AppDomain.CurrentDomain.UnhandledException += (_, args) =>
            log.Fatal(args.ExceptionObject as Exception, "AppDomain unhandled exception: terminating={Terminating}",
                args.IsTerminating);
        TaskScheduler.UnobservedTaskException += (_, args) =>
        {
            log.Error(args.Exception, "Unobserved task exception");
            args.SetObserved();
        };

        _api = new ApiClient(settings);
        var reprocess = new ReprocessService(_api, settings);
        var alarmList = new AlarmListViewModel(_api, settings);
        var processStatus = new ProcessStatusViewModel(_api, reprocess);

        var window = new MainWindow(alarmList, processStatus, _api.BaseAddress);
        MainWindow = window;
        window.Show();
    }

    /// <summary>
    /// UI 스레드에서 처리되지 않은 예외.
    /// 운영자 화면이 닫히지 않도록 Handled = true 로 두고 안내만 띄운다.
    /// </summary>
    private void OnDispatcherUnhandledException(object sender, DispatcherUnhandledExceptionEventArgs e)
    {
        var ex = e.Exception;
        string type = ex.GetType().Name;
        string message = ex.Message;

        AlarmClient.For(nameof(App)).Error(ex, "Dispatcher unhandled exception");
        AlarmClient.Raise("UI-E-5010", AlarmContext.For(nameof(App)),
            $"Unhandled exception: {type}: {message}");

        e.Handled = true;
        MessageBox.Show(MainWindow, $"처리 중 오류가 발생했습니다.\n{type}: {message}\n\n로그를 확인하세요.",
            "Photo Monitor", MessageBoxButton.OK, MessageBoxImage.Error);
    }

    protected override void OnExit(ExitEventArgs e)
    {
        AlarmClient.For(nameof(App)).Information("PhotoMonitorUI exit: code={Code}", e.ApplicationExitCode);
        _api?.Dispose();
        AlarmClient.Shutdown();
        base.OnExit(e);
    }
}
