using System;
using System.IO;
using EraTW.Next.Runtime;
using Godot;
using gEmuera.GodotHost;

namespace EraTW.Next.GEmuera;

public enum HostPhase { Idle, Starting, Running, Stopping, Faulted }

/// <summary>
/// Main-thread lifecycle adapter, independent of the player UI. An editor preview
/// can host this same node. It never creates a second interpreter or world state.
/// </summary>
public partial class LegacyGameHost : Node
{
    private EmueraMain _legacy;
    private RuntimeSession _previousSession;
    private string _root;
    private string _profile;
    private bool _restart;
    private double _stopSeconds;
    private bool _reportedSlowStop;
    public bool BridgeEnabled { get; set; } = true;
    public HostPhase Phase { get; private set; } = HostPhase.Idle;
    public RuntimeSession Session => ReferenceEquals(LegacyBridge.Current, _previousSession) ? null : LegacyBridge.Current;
    public bool HasGame => _legacy is not null;
    public event Action<RuntimeFrame> FrameReceived;
    public event Action<string> StatusChanged;
    public event Action SessionStopped;

    public void StartGame(string root, string profile)
    {
        if (Phase != HostPhase.Idle || _legacy is not null)
            throw new InvalidOperationException("必须先停止当前会话，不能覆盖仍在运行的引擎。");
        root = Path.GetFullPath(root);
        if (!Directory.Exists(Path.Combine(root, "ERB")) || !Directory.Exists(Path.Combine(root, "CSV")))
            throw new DirectoryNotFoundException("游戏目录必须包含 ERB 与 CSV。");
        if (!FirstWindow.ConfigureLegacyRunnerSession(root, profile, out string error))
            throw new InvalidOperationException(error);
        GenericUtils.SetMainThread();
        GenericUtils.InitializeLogging();
        GenericUtils.GetRuntimeDiagnosticsConfig().MigrationSessionIsolationEnabled = true;
        var scene = ResourceLoader.Load<PackedScene>("res://main.tscn")
            ?? throw new InvalidOperationException("Pinned legacy main scene is missing.");
        var candidate = scene.Instantiate<EmueraMain>();
        candidate.ConfigureLegacyRunnerSessionLaunchRegistry(new LegacySessionLaunchRegistry(new[]
        {
            new LegacySessionLaunchConfiguration(root, profile)
        }));
        _previousSession = LegacyBridge.Current;
        LegacyBridge.Enabled = BridgeEnabled;
        _root = root; _profile = profile;
        _legacy = candidate;
        Phase = HostPhase.Starting;
        StatusChanged?.Invoke("正在启动真实 ERB 运行时…");
        AddChild(candidate);
    }

    public void RequestStop(bool restart = false)
    {
        if (_legacy is null) { SessionStopped?.Invoke(); return; }
        // A second stop request may cancel a queued restart; it never creates another worker.
        _restart = restart;
        if (Phase != HostPhase.Stopping) { _stopSeconds = 0; _reportedSlowStop = false; }
        Phase = HostPhase.Stopping;
        _legacy.CancelNextStartup();
        LegacyBridge.Stop();
        StatusChanged?.Invoke("正在停止；主线程继续处理引擎资源请求。 ");
    }

    public override void _Process(double delta)
    {
        var session = Session;
        if (session is not null)
        {
            for (int i = 0; i < 8 && session.Frames.TryRead(out var frame); i++)
            {
                if (frame.SessionId != session.Id) throw new InvalidOperationException("Cross-session frame.");
                if (Phase != HostPhase.Stopping) Phase = HostPhase.Running;
                FrameReceived?.Invoke(frame);
                if (Phase == HostPhase.Stopping) break;
            }
            if (session.Termination?.Error is string fault && Phase != HostPhase.Stopping && Phase != HostPhase.Faulted)
            {
                Phase = HostPhase.Faulted;
                StatusChanged?.Invoke("运行时错误（未自动重启）：" + fault);
            }
        }
        if (_legacy is not null && _legacy.NextStartupFinished && Phase == HostPhase.Starting &&
            !EmueraThread.instance.IsSessionActive)
        {
            Phase = HostPhase.Faulted;
            StatusChanged?.Invoke("上游宿主未能启动；请查看原生兼容视图和运行日志。");
        }
        if (Phase != HostPhase.Stopping) return;
        _stopSeconds += delta;
        // Wait for deferred startup to acknowledge cancellation as well as the worker.
        // Freeing earlier lets its async continuation access already-disposed Godot nodes.
        if (_legacy.NextStartupFinished && !EmueraThread.instance.IsSessionActive)
        {
            RemoveChild(_legacy); _legacy.Free(); _legacy = null;
            Phase = HostPhase.Idle;
            bool restart = _restart; _restart = false;
            StatusChanged?.Invoke("已停止；旧会话输入已失效。");
            SessionStopped?.Invoke();
            if (restart && Phase == HostPhase.Idle) StartGame(_root, _profile);
        }
        else if (_stopSeconds > 10 && !_reportedSlowStop)
        {
            _reportedSlowStop = true;
            StatusChanged?.Invoke("停止尚未完成；保留旧会话资源，禁止创建替代线程。请查看日志。");
        }
    }
}
