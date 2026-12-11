using System;
using System.Linq;
using EraTW.Next.GEmuera;
using EraTW.Next.Runtime;
using Godot;

namespace EraTW.Next.Player;

/// <summary>Presentation shell. Lifecycle and legacy integration live in LegacyGameHost.</summary>
public partial class NextPlayer : Control
{
    private DialogueView _view;
    private Label _status;
    private LineEdit _gamePath;
    private OptionButton _profile;
    private bool _quitAfterStop;
    protected LegacyGameHost Host { get; private set; }
    protected RuntimeFrame LastFrame { get; private set; }
    protected RuntimeSession Session => Host?.Session;
    protected bool IsStopping => Host?.Phase == HostPhase.Stopping;
    protected bool HasGame => Host?.HasGame == true;
    protected virtual bool BridgeEnabled => true;

    public override void _Ready()
    {
        GetTree().AutoAcceptQuit = false;
        MouseFilter = MouseFilterEnum.Ignore;
        Host = new LegacyGameHost { BridgeEnabled = BridgeEnabled };
        AddChild(Host);
        var layer = new CanvasLayer { Layer = 100 }; AddChild(layer);
        var bar = new VBoxContainer { Position = new Vector2(12, 10) }; layer.AddChild(bar);
        var controls = new HBoxContainer(); bar.AddChild(controls);
        controls.AddChild(new Label { Text = "EraTW-Next · 开发底样" });
        _gamePath = new LineEdit { PlaceholderText = "含 ERB / CSV 的游戏目录", CustomMinimumSize = new Vector2(330, 0) };
        controls.AddChild(_gamePath);
        _profile = new OptionButton(); _profile.AddItem("snake"); _profile.AddItem("v24pure"); controls.AddChild(_profile);
        var dialog = new FileDialog { FileMode = FileDialog.FileModeEnum.OpenDir, Access = FileDialog.AccessEnum.Filesystem };
        AddChild(dialog);
        Button("选择目录", controls).Pressed += () => dialog.PopupCenteredRatio();
        dialog.DirSelected += path => _gamePath.Text = path;
        Button("启动", controls).Pressed += () => TryStart(_gamePath.Text, _profile.GetItemText(_profile.Selected));
        Button("停止", controls).Pressed += () => StopGame();
        Button("重新启动", controls).Pressed += () => StopGame(true);
        _status = new Label { Text = "请选择自己的游戏目录；本仓库不附带原游戏。" }; bar.AddChild(_status);
        _view = new DialogueView(); layer.AddChild(_view);
        _view.InputSelected += SubmitVisibleInput;
        Button("AVG / 原生兼容视图", controls).Pressed += () => _view.Visible = !_view.Visible;
        Host.StatusChanged += message => _status.Text = message;
        Host.FrameReceived += frame =>
        {
            LastFrame = frame;
            _view.Apply(frame);
            _status.Text = frame.Prompt is null ? "运行中" : $"等待输入 · {frame.Prompt.Kind} · #{frame.Prompt.Ticket.RequestId}";
            OnRuntimeFrame(frame);
        };
        Host.SessionStopped += () =>
        {
            OnSessionStopped();
            if (_quitAfterStop) GetTree().Quit();
        };
        string root = Argument("--next-game=");
        if (root is not null) TryStart(root, Argument("--next-profile=") ?? "snake");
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
        Host.StartGame(root, profile);
        _gamePath.Text = root; LastFrame = null;
        _view.ResetForGame(root);
    }
    protected void StopGame(bool restart = false) => Host.RequestStop(restart);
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
        var button = new Button { Text = text }; parent.AddChild(button); return button;
    }
}
