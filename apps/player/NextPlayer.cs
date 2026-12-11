using System;
using System.IO;
using System.Linq;
using EraTW.Next.GEmuera;
using EraTW.Next.Runtime;
using Godot;
using gEmuera.GodotHost;

namespace EraTW.Next.Player;

/// <summary>Godot main-thread host. Keeps the complete legacy renderer alive underneath the AVG layer.</summary>
public partial class NextPlayer : Control
{
    private EmueraMain _legacy;
    private DialogueView _view;
    private Label _status;
    private LineEdit _gamePath;
    private OptionButton _profile;
    private RuntimeSession _observedSession;
    private bool _stopping;
    private bool _restart;
    private bool _quitAfterStop;
    private string _activeRoot;
    private string _activeProfile = "snake";
    private double _stopSeconds;
    protected RuntimeFrame LastFrame { get; private set; }
    protected RuntimeSession Session => LegacyBridge.Current;
    protected bool IsStopping => _stopping;
    protected bool HasGame => _legacy is not null;
    protected virtual bool BridgeEnabled => true;

    public override void _Ready()
    {
        GetTree().AutoAcceptQuit = false;
        MouseFilter = MouseFilterEnum.Ignore;
        var layer = new CanvasLayer { Layer = 100 };
        AddChild(layer);
        var bar = new VBoxContainer { Position = new Vector2(12, 10) };
        layer.AddChild(bar);
        var controls = new HBoxContainer(); bar.AddChild(controls);
        controls.AddChild(new Label { Text = "EraTW-Next · 开发底样" });
        _gamePath = new LineEdit { PlaceholderText = "选择含 ERB / CSV 的游戏目录", CustomMinimumSize = new Vector2(330, 0) };
        controls.AddChild(_gamePath);
        _profile = new OptionButton(); _profile.AddItem("snake"); _profile.AddItem("v24pure"); controls.AddChild(_profile);
        var choose = Button("选择目录", controls);
        var dialog = new FileDialog { FileMode = FileDialog.FileModeEnum.OpenDir, Access = FileDialog.AccessEnum.Filesystem };
        AddChild(dialog); choose.Pressed += () => dialog.PopupCenteredRatio();
        dialog.DirSelected += path => _gamePath.Text = path;
        Button("启动", controls).Pressed += () => TryStart(_gamePath.Text, _profile.GetItemText(_profile.Selected));
        Button("停止", controls).Pressed += () => StopGame();
        Button("重新启动", controls).Pressed += () => StopGame(true);
        _status = new Label { Text = "请选择自己的游戏目录；本仓库不附带原游戏。" }; bar.AddChild(_status);
        _view = new DialogueView(); layer.AddChild(_view);
        _view.InputSelected += SubmitVisibleInput;
        Button("AVG / 原生兼容视图", controls).Pressed += () => _view.Visible = !_view.Visible;
        string root = Argument("--next-game=");
        string profile = Argument("--next-profile=") ?? "snake";
        if (root is not null) TryStart(root, profile);
    }

    protected static string Argument(string prefix) => OS.GetCmdlineUserArgs()
        .FirstOrDefault(x => x.StartsWith(prefix, StringComparison.Ordinal))?.Substring(prefix.Length);

    private void TryStart(string root, string profile)
    {
        try { StartGame(root, profile); }
        catch (Exception error) { _status.Text = "启动失败：" + error.Message; GD.PrintErr(error); }
    }

    protected void StartGame(string root, string profile)
    {
        if (_legacy is not null) throw new InvalidOperationException("请先停止当前会话；不会覆盖仍在运行的游戏。");
        root = Path.GetFullPath(root);
        if (!Directory.Exists(Path.Combine(root, "ERB")) || !Directory.Exists(Path.Combine(root, "CSV")))
            throw new DirectoryNotFoundException("游戏目录必须包含 ERB 与 CSV。");
        if (!FirstWindow.ConfigureLegacyRunnerSession(root, profile, out string error))
            throw new InvalidOperationException(error);
        GenericUtils.SetMainThread();
        GenericUtils.InitializeLogging();
        GenericUtils.GetRuntimeDiagnosticsConfig().MigrationSessionIsolationEnabled = true;
        LegacyBridge.Enabled = BridgeEnabled;
        var scene = ResourceLoader.Load<PackedScene>("res://main.tscn")
            ?? throw new InvalidOperationException("Pinned legacy main scene is missing.");
        _legacy = scene.Instantiate<EmueraMain>();
        _legacy.ConfigureLegacyRunnerSessionLaunchRegistry(new LegacySessionLaunchRegistry(new[]
        {
            new LegacySessionLaunchConfiguration(root, profile)
        }));
        _activeRoot = root; _activeProfile = profile;
        _gamePath.Text = root; _observedSession = null; LastFrame = null;
        _view.ResetForGame(root);
        _status.Text = "正在加载真实 ERB 运行时…";
        AddChild(_legacy);
    }

    protected void StopGame(bool restart = false)
    {
        _restart = restart && _legacy is not null;
        _stopping = true; _stopSeconds = 0;
        LegacyBridge.Stop();
        EmueraThread.instance.WakeForTimerSchedule();
        _status.Text = "正在停止；渲染主线程仍继续处理资源请求。";
    }

    public override void _Process(double delta)
    {
        var session = Session;
        if (!ReferenceEquals(session, _observedSession))
        {
            _observedSession = session;
            LastFrame = null;
        }
        if (session is not null)
        {
            // Bounded per-frame work; keep the original renderer and its timers processing.
            for (int i = 0; i < 8 && session.Frames.TryRead(out var frame); i++)
            {
                if (frame.SessionId != session.Id) throw new InvalidOperationException("Cross-session frame.");
                LastFrame = frame;
                _view.Apply(frame);
                _status.Text = frame.Prompt is null ? "运行中" : $"等待输入 · {frame.Prompt.Kind} · #{frame.Prompt.Ticket.RequestId}";
                OnRuntimeFrame(frame);
            }
            if (session.Termination?.Error is string fault)
                _status.Text = "运行时错误（未自动重启）：" + fault;
        }
        if (_stopping)
        {
            _stopSeconds += delta;
            if (!EmueraThread.instance.IsSessionActive)
            {
                if (_legacy is not null) { RemoveChild(_legacy); _legacy.Free(); _legacy = null; }
                _stopping = false;
                _status.Text = "已停止；旧会话输入已失效。";
                OnSessionStopped();
                if (_restart) { _restart = false; TryStart(_activeRoot, _activeProfile); }
                if (_quitAfterStop) GetTree().Quit();
            }
            else if (_stopSeconds > 10)
                _status.Text = "停止尚未完成；保留旧会话与资源，禁止启动替代线程。请查看日志。";
        }
    }

    protected virtual void OnRuntimeFrame(RuntimeFrame frame) { }
    protected virtual void OnSessionStopped() { }

    private void SubmitVisibleInput(InputTicket ticket, string value)
    {
        var session = Session;
        if (session is null) return;
        var result = LegacyBridge.Submit(session.CreateCommand(ticket, value));
        if (result != SubmitResult.Queued) _status.Text = "输入未提交：" + result + "（请使用当前选项）";
    }

    public override void _Notification(int what)
    {
        if (what == NotificationWMCloseRequest) { _quitAfterStop = true; StopGame(); }
    }

    private static Button Button(string text, Node parent)
    {
        var button = new Button { Text = text };
        parent.AddChild(button);
        return button;
    }
}
