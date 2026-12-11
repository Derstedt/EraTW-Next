#nullable enable
using Godot;
using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;

/// <summary>
/// A real gEmuera host, not a second interpreter. A separate SubViewport isolates
/// legacy input hit-testing from the modern Control tree. The native scene stays
/// alive to provide graphics, timers and explicit compatibility fallback.
/// </summary>
public partial class NextWorkbench : Control
{
    private SubViewportContainer _native = null!;
    private SubViewport _viewport = null!;
    private PanelContainer _modern = null!;
    private RichTextLabel _transcript = null!;
    private Label _state = null!, _source = null!;
    private VBoxContainer _choices = null!;
    private LineEdit _input = null!;
    private Button _send = null!;
    private NativeFrame? _shown;
    private bool _closing;
    private long _submittedRevision = -1;
    private string _gameRoot = "";
    private bool _test;
    private readonly System.Diagnostics.Stopwatch _elapsed = new();
    private int _renderedFrames;
    private int _choiceOffset;
    private const int ChoicePageSize = 16;
    private double _maximumProjectionMs;

    public override void _Ready()
    {
        _test = OS.GetCmdlineUserArgs().Contains("--next-self-test");
        var rootArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--game-root="));
        _gameRoot = rootArg is null
            ? ProjectSettings.GlobalizePath("res://Next/fixture") : rootArg["--game-root=".Length..];
        _gameRoot = Path.GetFullPath(_gameRoot);
        if (!FirstWindow.ConfigureLegacyRunnerSession(_gameRoot, "snake", out string error))
        {
            GD.PushError(error); GetTree().Quit(2); return;
        }
        NextBridge.Enabled = true;
        SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var layout = new VBoxContainer();
        layout.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        AddChild(layout);
        var toolbar = new HBoxContainer();
        layout.AddChild(toolbar);
        var mode = new Button { Text = "切换现代 / 原生视图" };
        mode.Pressed += () => SetLegacy(_modern.Visible);
        toolbar.AddChild(mode);
        _state = new Label { Text = "加载真实 ERB 内核…", SizeFlagsHorizontal = SizeFlags.ExpandFill };
        toolbar.AddChild(_state);
        var stop = new Button { Text = "停止并退出" };
        stop.Pressed += () => _ = CloseAsync(0);
        toolbar.AddChild(stop);

        var area = new Control { SizeFlagsVertical = SizeFlags.ExpandFill };
        layout.AddChild(area);
        _native = new SubViewportContainer { Stretch = true };
        _native.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        area.AddChild(_native);
        _viewport = new SubViewport
        {
            Size = new Vector2I(1280, 720), HandleInputLocally = true,
            RenderTargetUpdateMode = SubViewport.UpdateMode.Always
        };
        _native.AddChild(_viewport);
        _modern = new PanelContainer();
        _modern.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        area.AddChild(_modern);
        var modernLayout = new VBoxContainer();
        _modern.AddChild(modernLayout);
        _source = new Label { Text = "现代投影不改写游戏状态；布局/特殊输入由原生视图承接。" };
        modernLayout.AddChild(_source);
        _transcript = new RichTextLabel
        {
            BbcodeEnabled = false, ScrollFollowing = true, SizeFlagsVertical = SizeFlags.ExpandFill
        };
        modernLayout.AddChild(_transcript);
        var choiceScroll = new ScrollContainer { CustomMinimumSize = new Vector2(0, 150) };
        modernLayout.AddChild(choiceScroll);
        _choices = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        choiceScroll.AddChild(_choices);
        var pages = new HBoxContainer();
        modernLayout.AddChild(pages);
        var previous = new Button { Text = "上一页选项" };
        var next = new Button { Text = "下一页选项" };
        pages.AddChild(previous); pages.AddChild(next);
        previous.Pressed += () => { _choiceOffset = Math.Max(0, _choiceOffset - ChoicePageSize); RenderChoices(); };
        next.Pressed += () =>
        {
            if (_shown is { } current && _choiceOffset + ChoicePageSize < current.Choices.Length)
                _choiceOffset += ChoicePageSize;
            RenderChoices();
        };
        var entry = new HBoxContainer();
        modernLayout.AddChild(entry);
        _input = new LineEdit { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _send = new Button { Text = "提交 / 继续", Disabled = true };
        _send.Pressed += SendText;
        _input.TextSubmitted += _ => SendText();
        entry.AddChild(_input); entry.AddChild(_send);
        SetLegacy(false);
        GetTree().AutoAcceptQuit = false;
        var nativeScene = ResourceLoader.Load<PackedScene>("res://main.tscn");
        _viewport.AddChild(nativeScene.Instantiate());
        _elapsed.Start();
        if (_test) _ = SelfTestAsync();
    }

    private void SetLegacy(bool enabled)
    {
        _modern.Visible = !enabled;
        _native.MouseFilter = enabled ? MouseFilterEnum.Stop : MouseFilterEnum.Ignore;
        // Keep native rendering services alive. Only the interaction surface changes.
        _native.Visible = enabled;
    }

    public override void _Process(double delta)
    {
        var frame = NextBridge.Latest;
        if (frame is null || ReferenceEquals(frame, _shown)) return;
        long start = System.Diagnostics.Stopwatch.GetTimestamp();
        if (_shown?.RequestId != frame.RequestId) _choiceOffset = 0;
        _shown = frame;
        _state.Text = $"{frame.EngineState} · {frame.InputType} · 请求 {frame.RequestId}";
        _source.Text = $"{frame.FunctionName} · {frame.SourceFile}:{frame.SourceLine}";
        _transcript.Text = string.Join("\n", frame.Lines);
        RenderChoices();
        bool waiting = frame.RequestId >= 0 && frame.InputType != "Void" && !frame.Ended;
        _input.Editable = waiting && frame.InputType is "StrValue" or "IntValue" or "AnyValue";
        _send.Disabled = !waiting || frame.InputType is "PrimitiveMouseKey" or "IntButton" or "StrButton";
        if (frame.RequiresLegacy) SetLegacy(true);
        if (frame.Error is not null) GD.PushError(frame.Error);
        _renderedFrames++;
        _maximumProjectionMs = Math.Max(_maximumProjectionMs,
            System.Diagnostics.Stopwatch.GetElapsedTime(start).TotalMilliseconds);
    }

    private void RenderChoices()
    {
        foreach (Node child in _choices.GetChildren()) { _choices.RemoveChild(child); child.QueueFree(); }
        if (_shown is not { } frame) return;
        foreach (var choice in frame.Choices.Skip(_choiceOffset).Take(ChoicePageSize))
        {
            var button = new Button
            {
                Text = choice.Label, Disabled = _submittedRevision == frame.Revision
            };
            // A stale queued UI callback retains its original request, not the next one.
            button.Pressed += () => Submit(frame, choice.Value);
            _choices.AddChild(button);
        }
    }

    private bool Submit(NativeFrame frame, string value)
    {
        if (frame.Revision == _submittedRevision) return false;
        bool queued = NextBridge.Submit(frame.SessionId, frame.RequestId, value);
        if (queued)
        {
            _submittedRevision = frame.Revision;
            _send.Disabled = true;
            foreach (Node child in _choices.GetChildren())
                if (child is Button button) button.Disabled = true;
        }
        return queued;
    }

    private void SendText()
    {
        if (_shown is not { } frame) return;
        Submit(frame, frame.InputType is "EnterKey" or "AnyKey" ? "" : _input.Text);
    }

    public override void _Notification(int what)
    {
        if (what == NotificationWMCloseRequest) _ = CloseAsync(0);
    }

    private async Task CloseAsync(int code)
    {
        if (_closing) return;
        _closing = true;
        try
        {
            // Do not block Godot's main thread: native shutdown can wait for it.
            await Task.Run(() => EmueraThread.instance.End());
            GetTree().Quit(code);
        }
        catch (Exception error)
        {
            _closing = false;
            _state.Text = "原运行时尚未停止，保留所有权：" + error.Message;
            GD.PushError(error.ToString());
            if (_test) GetTree().Quit(3);
        }
    }
}
