using EraTW.Next.Runtime;
using EraTW.Next.Demo;
using Godot;
using EraTW.Next.GEmuera;
using System.IO;
using System.Text.Json;

public partial class Player : Control
{
    private readonly SessionHost _host = new();
    private RuntimeSession? _session;
    private WaitCheckpointStore _demoCheckpoints = null!;
    private SyntheticRuntime? _demoDriver;
    private SpinBox _demoSlot = null!;
    private Button _saveDemo = null!, _loadDemo = null!, _loadDemoAuto = null!, _loadPrevious = null!;
    private bool _loadingDemo;
    private Label _status = null!, _scene = null!, _prompt = null!, _page = null!;
    private RichTextLabel _text = null!;
    private LineEdit _input = null!;
    private Button _start = null!, _stop = null!, _submit = null!;
    private Button _lantern = null!;
    private ColorRect _backdrop = null!, _portrait = null!;
    private (Color? Sky, Color? Keeper) _lanternPalette = (new Color("152948"), Colors.LightGray);
    private VBoxContainer _choices = null!;
    private InputOutput? _request;
    private readonly List<Button> _choiceButtons = new();
    private readonly Queue<string> _visibleBlocks = new();
    private readonly System.Text.StringBuilder _partial = new();
    private long _sequence;
    private bool _terminalShown;
    private int _offset;
    private const int PageSize = 16;
    private const int VisibleBlocks = 200;
    private const int VisibleCharacters = 131072;
    private int _partialOmitted;
    private int _visibleCharacters;
    private int _archivedFromView;

    public override void _Ready()
    {
        _backdrop = new ColorRect { Visible = false, MouseFilter = MouseFilterEnum.Ignore };
        AddChild(_backdrop);
        _backdrop.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var margin = new MarginContainer();
        margin.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        foreach (var side in new[] { "left", "right", "top", "bottom" })
            margin.AddThemeConstantOverride($"margin_{side}", 24);
        AddChild(margin);
        var column = new VBoxContainer();
        margin.AddChild(column);
        column.AddChild(new Label { Text = "EraTW-Next · 原创合成架构联调（尚未接入真实 ERB）" });
        _status = new Label { Text = "待启动。此窗口不能作为画蛇又添足兼容证明。" };
        _scene = new Label { Text = "场景：—" };
        column.AddChild(_status);
        var sceneRow = new HBoxContainer();
        column.AddChild(sceneRow);
        _portrait = new ColorRect { Visible = false, CustomMinimumSize = new Vector2(28, 28) };
        sceneRow.AddChild(_portrait);
        sceneRow.AddChild(_scene);
        _text = new RichTextLabel
        {
            BbcodeEnabled = false, ScrollFollowing = true,
            SizeFlagsVertical = SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(0, 200)
        };
        column.AddChild(_text);
        _prompt = new Label();
        column.AddChild(_prompt);
        _choices = new VBoxContainer();
        column.AddChild(_choices);
        for (int i = 0; i < PageSize; i++)
        {
            var button = new Button { Visible = false };
            int slot = i;
            button.Pressed += () => SubmitChoice(slot);
            _choices.AddChild(button);
            _choiceButtons.Add(button);
        }
        var paging = new HBoxContainer();
        column.AddChild(paging);
        var previous = new Button { Text = "上一页" };
        var next = new Button { Text = "下一页" };
        _page = new Label();
        paging.AddChild(previous); paging.AddChild(_page); paging.AddChild(next);
        previous.Pressed += () => { _offset = Math.Max(0, _offset - PageSize); RenderPrompt(); };
        next.Pressed += () =>
        {
            if (_request is { } request && _offset + PageSize < request.Prompt.Choices.Length)
                _offset += PageSize;
            RenderPrompt();
        };
        var inputRow = new HBoxContainer();
        column.AddChild(inputRow);
        _input = new LineEdit { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _submit = new Button { Text = "提交 / 继续", Disabled = true };
        _input.TextSubmitted += _ => SubmitValue();
        _submit.Pressed += SubmitValue;
        inputRow.AddChild(_input); inputRow.AddChild(_submit);
        var controls = new HBoxContainer();
        column.AddChild(controls);
        _start = new Button { Text = "启动合成场景" };
        _lantern = new Button { Text = "河堤灯亭（合成）" };
        _stop = new Button { Text = "停止", Disabled = true };
        _start.Pressed += Start;
        _lantern.Pressed += () => StartDriver(new SyntheticRuntime { RiversideLantern = true });
        _stop.Pressed += Stop;
        controls.AddChild(_start); controls.AddChild(_lantern); controls.AddChild(_stop);
        _demoCheckpoints = new WaitCheckpointStore(ProjectSettings.GlobalizePath("user://demo-checkpoints"));
        var saves = new HBoxContainer();
        column.AddChild(saves);
        _demoSlot = new SpinBox { MinValue = 0, MaxValue = 99, Step = 1, AccessibilityName = "\u5408\u6210\u5b58\u6863\u4f4d" };
        _saveDemo = new Button { Text = "\u5408\u6210\u5b58\u6863", Disabled = true };
        _loadDemo = new Button { Text = "\u8bfb\u53d6\u9009\u4e2d\u69fd" };
        _loadDemoAuto = new Button { Text = "\u8bfb\u53d6\u5408\u6210\u81ea\u52a8\u6863" };
        _loadPrevious = new Button { Text = "\u8bfb\u53d6\u69fd\u4f4d\u4e0a\u4e00\u7248" };
        saves.AddChild(_demoSlot); saves.AddChild(_saveDemo); saves.AddChild(_loadDemo);
        saves.AddChild(_loadPrevious); saves.AddChild(_loadDemoAuto);
        _saveDemo.Pressed += SaveDemo;
        _loadDemo.Pressed += () => _ = LoadDemoAsync((int)_demoSlot.Value);
        _loadDemoAuto.Pressed += () => _ = LoadDemoAsync(null);
        _loadPrevious.Pressed += () => _ = LoadDemoAsync((int)_demoSlot.Value, previous: true);
        GetTree().AutoAcceptQuit = false;
        if (OS.GetCmdlineUserArgs().Contains("--self-test"))
            _ = RunSmokeTestsAsync();
    }

    private void Start() => StartDriver(new SyntheticRuntime { Checkpoints = _demoCheckpoints });

    private void SaveDemo()
    {
        if (_loadingDemo || _request is null || _demoDriver?.AtWait is not { } snapshot) return;
        try
        {
            _demoCheckpoints.SaveManual((int)_demoSlot.Value, snapshot.Node, snapshot.Payload);
            _status.Text = "\u5408\u6210\u624b\u52a8\u6863\u5df2\u4fdd\u5b58\u3002";
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        { _status.Text = error.Message; }
    }

    private async Task LoadDemoAsync(int? slot, bool previous = false)
    {
        if (_loadingDemo) return;
        _loadingDemo = true;
        _loadDemo.Disabled = _loadDemoAuto.Disabled = _loadPrevious.Disabled = true;
        try
        {
            // Validate the stored wait before disturbing a running scene.
            var saved = previous && slot is int manual
                ? _demoCheckpoints.ReadPreviousManual(manual, SyntheticRuntime.CheckpointRevision)
                : _demoCheckpoints.Read(slot, SyntheticRuntime.CheckpointRevision);
            if (saved.Node.Continuation is not ("menu" or "name") ||
                JsonSerializer.Deserialize<long>(saved.Payload) < 0)
                throw new InvalidDataException("Unknown synthetic checkpoint.");
            if (!await _host.StopAsync(TimeSpan.FromSeconds(3)))
            { _status.Text = "\u65e7\u5408\u6210\u4f1a\u8bdd\u5c1a\u672a\u505c\u6b62\uff0c\u672a\u8bfb\u6863\u3002"; return; }
            StartDriver(new SyntheticRuntime { Checkpoints = _demoCheckpoints, Resume = saved });
        }
        catch (Exception error) when (error is IOException or InvalidDataException or UnauthorizedAccessException or JsonException)
        { _status.Text = error.Message; }
        finally
        {
            _loadingDemo = false;
            _loadDemo.Disabled = _loadDemoAuto.Disabled = _loadPrevious.Disabled = false;
            RenderPrompt();
        }
    }

    private void StartDriver(IRuntimeDriver driver)
    {
        try
        {
            if (_loadingDemo && driver is SyntheticRuntime { Resume: null }) return;
            _session = _host.Start(driver);
            _demoDriver = driver as SyntheticRuntime;
            _sequence = 0; _request = null; _offset = 0; _terminalShown = false;
            _visibleBlocks.Clear(); _partial.Clear(); _archivedFromView = 0;
            _partialOmitted = 0; _visibleCharacters = 0;
            _backdrop.Visible = _portrait.Visible = false;
            _scene.Text = "场景：—";
            _input.Clear();
            _text.Clear(); _status.Text = $"合成会话 {_session.Id}";
            _start.Disabled = _lantern.Disabled = true;
            _stop.Disabled = false; RenderPrompt();
        }
        catch (Exception error) { _status.Text = error.Message; }
    }

    public override void _Process(double delta)
    {
        var session = _session;
        if (session is null) return;
        long started = System.Diagnostics.Stopwatch.GetTimestamp();
        int count = 0;
        // Consume on Godot's main thread with both an item and a frame-time budget.
        while (count++ < 64 && System.Diagnostics.Stopwatch.GetElapsedTime(started).TotalMilliseconds < 2 &&
               session.Frames.TryRead(out var frame))
        {
            if (frame.SessionId != session.Id || frame.Sequence != _sequence + 1)
            {
                _status.Text = "输出顺序错误；停止交互，禁止静默跳过。";
                Stop();
                break;
            }
            _sequence = frame.Sequence;
            switch (frame.Output)
            {
                case TextOutput text:
                    _partial.Append(text.Text);
                    if (_partial.Length > VisibleCharacters)
                    {
                        int excess = _partial.Length - VisibleCharacters;
                        if (char.IsHighSurrogate(_partial[excess - 1]) &&
                            char.IsLowSurrogate(_partial[excess])) excess++;
                        _partial.Remove(0, excess);
                        _partialOmitted += excess;
                    }
                    if (text.EndOfBlock)
                    {
                        string marker = _partialOmitted > 0 ? $"[本段前 {_partialOmitted} 个 UTF-16 单位已移出视图]\n" : "";
                        AddVisibleBlock($"{marker}{(text.Speaker is null ? "" : text.Speaker + "：")}{_partial}");
                        _partial.Clear(); _partialOmitted = 0;
                    }
                    break;
                case SceneOutput scene:
                    if (scene.SceneId == SyntheticRuntime.LanternScene)
                    {
                        var (sky, keeper) = _lanternPalette;
                        _backdrop.Color = sky ?? Colors.Black;
                        _backdrop.Visible = true;
                        _portrait.Visible = keeper.HasValue;
                        if (keeper is { } color) _portrait.Color = color;
                        _scene.Text = $"场景：傍晚·河堤灯亭 · {scene.Speaker}" +
                            (sky is null ? " [灯亭背景缺失，改用纯色]" : "") +
                            (keeper is null ? " [值亭人占位缺失，保留姓名]" : "");
                    }
                    else _scene.Text = $"场景：{scene.SceneId} · {scene.Speaker} · {scene.Expression}";
                    break;
                case InputOutput request:
                    _request = request; _offset = 0; RenderPrompt();
                    break;
                case WaitOutput wait:
                    _request = null; RenderPrompt();
                    _prompt.Text = $"运行时定时等待 {wait.Duration.TotalMilliseconds:0} ms（不可用输入跳过）";
                    break;
            }
        }
        if (!_terminalShown && session.Completion.IsCompleted && session.Frames.Completion.IsCompleted)
        {
            var result = session.Completion.GetAwaiter().GetResult();
            _terminalShown = true; _request = null; RenderPrompt();
            _status.Text = $"{result.Kind}: {result.Error?.Message}";
            _start.Disabled = _lantern.Disabled = false; _stop.Disabled = true;
        }
    }

    private void AddVisibleBlock(string text)
    {
        _visibleBlocks.Enqueue(text);
        _visibleCharacters += text.Length;
        bool trimmed = false;
        while (_visibleBlocks.Count > 1 &&
               (_visibleBlocks.Count > VisibleBlocks || _visibleCharacters > VisibleCharacters))
        {
            _visibleCharacters -= _visibleBlocks.Dequeue().Length;
            _archivedFromView++;
            trimmed = true;
        }
        if (!trimmed) { _text.AddText(text + "\n"); return; }
        _text.Text = $"[较早 {_archivedFromView} 段已移出视图；非持久日志]\n" +
                     string.Join("\n", _visibleBlocks) + "\n";
    }

    private void RenderPrompt()
    {
        foreach (var button in _choiceButtons) button.Visible = false;
        _submit.Disabled = true; _input.Editable = false; _page.Text = "";
        _saveDemo.Disabled = _loadingDemo || _request is null || _demoDriver?.AtWait is null;
        if (_request is not { } request) { _prompt.Text = ""; return; }
        _prompt.Text = request.Prompt.Label;
        if (request.Prompt.Kind == InputKind.Choice)
        {
            for (int slot = 0; slot < PageSize && _offset + slot < request.Prompt.Choices.Length; slot++)
            {
                _choiceButtons[slot].Text = request.Prompt.Choices[_offset + slot].Label;
                _choiceButtons[slot].Visible = true;
            }
            _page.Text = $"{_offset + 1}–{Math.Min(_offset + PageSize, request.Prompt.Choices.Length)} / {request.Prompt.Choices.Length}";
        }
        else
        {
            _submit.Disabled = false;
            _input.Editable = request.Prompt.Kind is InputKind.Text or InputKind.Integer;
        }
    }

    private void SubmitChoice(int slot)
    {
        if (_request is { } request && _offset + slot < request.Prompt.Choices.Length)
            Submit(request.Prompt.Choices[_offset + slot].Id);
    }

    private void SubmitValue() =>
        Submit(_request?.Prompt.Kind is InputKind.EnterKey or InputKind.AnyKey ? "" : _input.Text);

    private void Submit(string value)
    {
        if (_loadingDemo || _session is not { } session || _request is not { } request) return;
        var result = session.Submit(new(session.Id, request.RequestId, value));
        _status.Text = $"输入：{result}";
        if (result != SubmitStatus.Invalid)
        {
            _request = null; RenderPrompt();
        }
    }

    private async void Stop()
    {
        _request = null; RenderPrompt(); _stop.Disabled = true;
        try
        {
            if (!await _host.StopAsync(TimeSpan.FromSeconds(3)))
                _status.Text = "旧运行时没有退出；保留会话并拒绝重启，不能伪造已停止。";
        }
        catch (Exception error) { _status.Text = error.Message; }
    }

    public override async void _Notification(int what)
    {
        if (what != NotificationWMCloseRequest) return;
        try
        {
            if (await _host.StopAsync(TimeSpan.FromSeconds(3))) GetTree().Quit();
            else _status.Text = "退出被阻塞：运行时尚未停止。";
        }
        catch (Exception error) { _status.Text = error.Message; }
    }
}
