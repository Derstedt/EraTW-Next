#nullable enable
using Godot;
using System;
using System.Collections.Generic;
using System.IO;
using System.Globalization;
using System.Linq;
using EraTW.Next.GEmuera;

public partial class NextWorkbench : Control
{
    private SubViewportContainer _native = null!;
    private SubViewport _viewport = null!;
    private EmueraMain _nativeMain = null!;
    private PanelContainer _modern = null!;
    private StyleBoxFlat _background = null!;
    private RichTextLabel _transcript = null!;
    private Label _state = null!, _page = null!;
    private VBoxContainer _choices = null!;
    private LineEdit _input = null!;
    private Button _send = null!, _restart = null!, _stop = null!, _newGame = null!, _legacyLoad = null!;
    private NativeFrame? _shown;
    private LocalRoutes? _localRoutes;
    private NativeControl? _control;
    private bool _controlFailureShown, _playerCanSubmit;
    private PresentationJournal? _stream;
    private PresentationCursor? _reader;
    private Exception? _presentationFailure;
    private readonly Button[] _choiceButtons = new Button[ChoicePageSize];
    private readonly LinkedList<NativeEvent> _screen = new();
    private readonly Dictionary<long, StageTextRole> _screenRoles = new();
    private long _cursor, _submittedRevision = -1;
    private string _gameRoot = "";
    private bool _test, _legacy;
    private readonly System.Diagnostics.Stopwatch _elapsed = new();
    private int _renderedFrames, _choiceOffset;
    private const int ChoicePageSize = 16;
    private double _maximumProjectionMs, _maximumReadMs, _maximumApplyMs, _maximumRenderMs;
    private readonly List<double> _projectionSamples = new();

    public override void _Ready()
    {
        _test = OS.GetCmdlineUserArgs().Contains("--next-self-test");
        var rootArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--game-root="));
        _gameRoot = Path.GetFullPath(rootArg is null
            ? ProjectSettings.GlobalizePath("res://Next/fixture") : rootArg["--game-root=".Length..]);
        if (!FirstWindow.ConfigureLegacyRunnerSession(_gameRoot, "snake", out string error))
        {
            GD.PushError(error); GetTree().Quit(2); return;
        }
        var watchArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--next-watch="));
        if (watchArg is not null)
        {
            try { NativeObservation.Configure(watchArg["--next-watch=".Length..]); }
            catch (Exception failure) when (failure is IOException or ArgumentException or System.Text.Json.JsonException)
            {
                GD.PushError("Invalid read-only observation profile: " + failure.Message);
                GetTree().Quit(2); return;
            }
        }
        const string routePrefix = "--next-route-map=";
        var routeArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(routePrefix, StringComparison.Ordinal));
        if (routeArg is not null)
        {
            try { _localRoutes = LocalRoutes.Load(routeArg[routePrefix.Length..]); }
            catch (Exception routeError) when (routeError is IOException or InvalidDataException or UnauthorizedAccessException or System.Text.Json.JsonException)
            { GD.PushWarning("Local route map not loaded: " + routeError.Message); }
        }
        const string tracePrefix = "--next-trace-function=";
        NativeCallTrace.Configure(OS.GetCmdlineUserArgs()
            .Where(a => a.StartsWith(tracePrefix, StringComparison.Ordinal)).Select(a => a[tracePrefix.Length..]));
        const string regionPrefix = "--next-region=";
        var regionArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(regionPrefix, StringComparison.Ordinal));
        NativeRegion.Configure(regionArg?[regionPrefix.Length..], _gameRoot);
        NextBridge.HistoryDirectory = ProjectSettings.GlobalizePath("user://next/history");
        if (!_test && OS.GetCmdlineUserArgs().Contains("--next-fixture-checkpoints"))
            EmueraThread.instance.NextConfigureFixtureCheckpoints(
                ProjectSettings.GlobalizePath("res://"), _gameRoot,
                ProjectSettings.GlobalizePath("user://next/original-fixture-checkpoints"));
        else if (!_test && rootArg is not null && OS.GetCmdlineUserArgs().Contains("--next-content-checkpoints"))
            EmueraThread.instance.NextConfigureContentCheckpoints(_gameRoot,
                ProjectSettings.GlobalizePath("user://next/local-content-checkpoints"));
        NextBridge.Enabled = true;
        SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var layout = new VBoxContainer();
        layout.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        AddChild(layout);
        var toolbar = new HBoxContainer();
        layout.AddChild(toolbar);
        var mode = new Button { Text = "现代 / 原生视图" };
        mode.Pressed += () => SetLegacy(!_legacy);
        toolbar.AddChild(mode);
        var history = new Button { Text = "完整历史" };
        history.Pressed += ShowHistory;
        toolbar.AddChild(history);
        _readingSize = new Button { Text = "正文字号" };
        toolbar.AddChild(_readingSize);
        BuildCheckpointPanel(toolbar);
        BuildRoutePanel(toolbar);
        BuildInfoPanels(toolbar);
        _readingSize.Pressed += OpenReadingSize;
        _state = new Label { Text = "加载真实 ERB 内核…", SizeFlagsHorizontal = SizeFlags.ExpandFill };
        toolbar.AddChild(_state);
        _stop = new Button { Text = "停止", Disabled = true };
        _restart = new Button { Text = "重新开始", Disabled = true };
        _stop.Pressed += () => _ = StopAsync();
        _restart.Pressed += () => _ = RestartAsync();
        toolbar.AddChild(_stop); toolbar.AddChild(_restart);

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
        _background = new StyleBoxFlat { BgColor = new Color(0.08f, 0.08f, 0.08f) };
        _modern.AddThemeStyleboxOverride("panel", _background);
        _modern.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        area.AddChild(_modern);
        var column = new VBoxContainer();
        _modern.AddChild(column);
        var titleActions = new HBoxContainer();
        column.AddChild(titleActions);
        _newGame = new Button { Text = "开始新游戏", Visible = false };
        _legacyLoad = new Button { Text = "读取原生档", Visible = false };
        _newGame.Pressed += () => SubmitTitle(load: false);
        _legacyLoad.Pressed += () => SubmitTitle(load: true);
        titleActions.AddChild(_newGame); titleActions.AddChild(_legacyLoad);
        BuildBackdrop(column);
        BuildPortrait(column);
        BuildStage(column);
        _transcript = new RichTextLabel
        {
            BbcodeEnabled = false, Threaded = true, ScrollFollowing = true, SizeFlagsVertical = SizeFlags.ExpandFill
        };
        _readingMargins = new MarginContainer { SizeFlagsVertical = SizeFlags.ExpandFill };
        _readingMargins.AddChild(_transcript);
        var readingRow = new HBoxContainer { SizeFlagsVertical = SizeFlags.ExpandFill };
        column.AddChild(readingRow);
        readingRow.AddChild(new Control { SizeFlagsHorizontal = SizeFlags.ExpandFill, MouseFilter = MouseFilterEnum.Ignore });
        var dialogue = new PanelContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill, SizeFlagsStretchRatio = 10 };
        readingRow.AddChild(dialogue);
        dialogue.AddChild(_readingMargins);
        readingRow.AddChild(new Control { SizeFlagsHorizontal = SizeFlags.ExpandFill, MouseFilter = MouseFilterEnum.Ignore });
        _transcript.GuiInput += ContinueOnReadingClick;
        _readingMargins.GuiInput += ContinueOnReadingClick;
        var scroll = new ScrollContainer { CustomMinimumSize = new Vector2(0, 150) };
        column.AddChild(scroll);
        _choices = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        scroll.AddChild(_choices);
        for (int i = 0; i < _choiceButtons.Length; i++)
        {
            int slot = i;
            var button = new Button { Visible = false };
            (NativeFrame Frame, long Character)? targetPress = null;
            button.ButtonDown += () =>
            {
                targetPress = _shown is { } frame && _choiceOffset + slot < frame.Choices.Length &&
                    TargetForChoice(frame, frame.Choices[_choiceOffset + slot]) is { } target
                    ? (frame, target.Index) : null;
            };
            button.Pressed += () =>
            {
                if (targetPress is { } captured)
                {
                    targetPress = null;
                    if (_choiceOffset + slot < captured.Frame.Choices.Length &&
                        TargetForChoice(captured.Frame, captured.Frame.Choices[_choiceOffset + slot])?.Index == captured.Character)
                        SelectTarget(captured.Frame, captured.Character);
                    return;
                }
                if (_shown is { } frame && _choiceOffset + slot < frame.Choices.Length)
                {
                    var choice = frame.Choices[_choiceOffset + slot];
                    if (TargetForChoice(frame, choice) is null) Submit(frame, choice.Value);
                }
            };
            _choices.AddChild(button);
            _choiceButtons[i] = button;
        }
        var pages = new HBoxContainer();
        column.AddChild(pages);
        var previous = new Button { Text = "上一页选项" };
        var next = new Button { Text = "下一页选项" };
        _page = new Label();
        pages.AddChild(previous); pages.AddChild(_page); pages.AddChild(next);
        previous.Pressed += () => { _choiceOffset = Math.Max(0, _choiceOffset - ChoicePageSize); RenderChoices(); };
        next.Pressed += () =>
        {
            if (_shown is { } current && _choiceOffset + ChoicePageSize < current.Choices.Length)
                _choiceOffset += ChoicePageSize;
            RenderChoices();
        };
        var entry = new HBoxContainer();
        column.AddChild(entry);
        _input = new LineEdit { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _send = new Button { Text = "提交 / 继续", Disabled = true };
        _send.Pressed += SendText;
        _input.TextSubmitted += _ => SendText();
        entry.AddChild(_input); entry.AddChild(_send);

        BuildHistory();
        BuildReadingSize();
        SetLegacy(false);
        GetTree().AutoAcceptQuit = false;
        var controlArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--next-control="));
        try
        {
            if (controlArg is not null)
                _control = new NativeControl(controlArg["--next-control=".Length..], operation =>
                {
                    var completion = new System.Threading.Tasks.TaskCompletionSource<bool>(
                        System.Threading.Tasks.TaskCreationOptions.RunContinuationsAsynchronously);
                    Callable.From((Action)(async () =>
                    {
                        try
                        {
                            if (operation == "close")
                            {
                                completion.SetResult(true);
                                _ = CloseAsync(0);
                            }
                            else completion.SetResult(await TransitionAsync(operation == "restart"));
                        }
                        catch (Exception failure) { completion.SetException(failure); }
                    })).CallDeferred();
                    return completion.Task;
                });
        }
        catch (Exception failure) when (failure is IOException or ArgumentException or System.Net.Sockets.SocketException)
        {
            GD.PushError("Local control could not start: " + failure.Message);
            GetTree().Quit(2); return;
        }
        _nativeMain = ResourceLoader.Load<PackedScene>("res://main.tscn").Instantiate<EmueraMain>();
        _viewport.AddChild(_nativeMain);
        _elapsed.Start();
        if (_test) _ = SelfTestAsync();
    }

    public override void _ExitTree()
    {
        _control?.Dispose(); _control = null;
        _reader?.Dispose();
    }

    private void SetLegacy(bool enabled)
    {
        _legacy = enabled;
        _readingSize.Visible = !enabled;
        RenderInfo(_shown);
        RenderRoutePanel();
        _modern.Visible = !enabled;
        _native.Visible = enabled;
        _native.MouseFilter = enabled && !_transitioning ? MouseFilterEnum.Stop : MouseFilterEnum.Ignore;
        _viewport.GuiDisableInput = !enabled || _transitioning;
    }

    public override void _Process(double delta)
    {
        RenderCheckpointPanel();
        if (!_controlFailureShown && _control?.Failure is { } controlFailure)
        {
            _controlFailureShown = true;
            GD.PushError("Local native control stopped: " + controlFailure);
        }
        var journal = NextBridge.Journal;
        if (journal is null) return;
        long start = System.Diagnostics.Stopwatch.GetTimestamp();
        bool worked = false;
        try
        {
            if (!ReferenceEquals(journal, _stream))
            {
                if (_reader is not null)
                {
                    _maximumReadMs = Math.Max(_maximumReadMs, _reader.MaximumReadMs);
                    _reader.Dispose();
                }
                _stream = journal;
                _reader = new PresentationCursor(journal);
                _presentationFailure = null;
                _cursor = 0; _shown = null;
                _input.Clear();
                _screen.Clear(); _screenRoles.Clear(); _choiceOffset = 0; _submittedRevision = -1;
                _ = ObserveBackdropAsync(null);
                ObservePortrait(null);
                ClearStage();
                RenderInfo(null);
                _playerCanSubmit = false;
                RenderChoices(); RenderInput();
                AddHistorySession(journal);
            }
            if (_presentationFailure is not null) return;
            bool dirty = false;
            for (int i = 0; i < 32 && _reader!.TryTake(out var entry); i++)
            {
                long applyStart = System.Diagnostics.Stopwatch.GetTimestamp();
                ObserveStageEvent(entry);
                ApplyEvent(entry);
                _maximumApplyMs = Math.Max(_maximumApplyMs,
                    System.Diagnostics.Stopwatch.GetElapsedTime(applyStart).TotalMilliseconds);
                _cursor = _reader.Position;
                dirty = worked = true;
                if (System.Diagnostics.Stopwatch.GetElapsedTime(start).TotalMilliseconds >= 2) break;
            }
            if (dirty)
            {
                long renderStart = System.Diagnostics.Stopwatch.GetTimestamp();
                RenderScreen();
                _ = ObserveBackdropAsync(_shown);
                ObservePortrait(_shown);
                _maximumRenderMs = Math.Max(_maximumRenderMs,
                    System.Diagnostics.Stopwatch.GetElapsedTime(renderStart).TotalMilliseconds);
            }
            RenderStage();
            // Ownership may change without creating a new journal event.
            bool canSubmit = NextBridge.CanSubmitPlayer(_shown);
            if (canSubmit != _playerCanSubmit)
            {
                _playerCanSubmit = canSubmit;
                RenderChoices(); RenderInput();
            }
            // Disk failures have an independent terminal path, even if no event could be written.
            if (NextBridge.Latest is { Ended: true, Error: not null } terminal)
            {
                _state.Text = terminal.Error;
                _ = ObserveBackdropAsync(terminal);
                ObservePortrait(terminal);
                RenderInfo(null);
                _send.Disabled = true; _input.Editable = false;
            }
        }
        catch (Exception error)
        {
            // A corrupt stream is stopped once, not retried and logged every frame.
            // A new session gets a new cursor; the broken history is not deleted.
            ClearStage();
            _presentationFailure = error;
            _state.Text = "演出记录错误（未静默跳过）：" + error.Message;
            GD.PushError(error.ToString());
            _ = StopAsync();
        }
        finally
        {
            double elapsed = System.Diagnostics.Stopwatch.GetElapsedTime(start).TotalMilliseconds;
            _maximumProjectionMs = Math.Max(_maximumProjectionMs, elapsed);
            if (_test && worked) _projectionSamples.Add(elapsed);
        }
    }

    private void ApplyEvent(NativeEvent entry)
    {
        switch (entry.Kind)
        {
            case "trace-enter":
            case "trace-return": break; // Diagnostics remain in history, not the live transcript.
            case "begin": _screen.Clear(); _screenRoles.Clear(); break;
            case "append": _screen.AddLast(entry); break;
            case "clear": _screen.Clear(); _screenRoles.Clear(); break;
            case "remove":
            case "trim":
                for (int i = 0; i < entry.Count; i++)
                {
                    if (_screen.Count == 0) throw new InvalidDataException("Display mutation underflow.");
                    var removed = entry.Kind == "remove" ? _screen.Last! : _screen.First!;
                    _screenRoles.Remove(removed.Value.Sequence);
                    _screen.Remove(removed);
                }
                break;
            case "background":
                uint argb = uint.Parse(entry.Text, NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                _background.BgColor = new Color(((argb >> 16) & 255) / 255f,
                    ((argb >> 8) & 255) / 255f, (argb & 255) / 255f, (argb >> 24) / 255f);
                break;
            case "state":
                var frame = entry.State ?? throw new InvalidDataException("Missing input state.");
                if (!NativeDecision.KeepsChoicePage(_shown, frame)) _choiceOffset = 0;
                if (!NativeDecision.KeepsTextDraft(_shown, frame)) _input.Clear();
                _shown = frame;
                _playerCanSubmit = NextBridge.CanSubmitPlayer(frame);
                _state.Text = frame.Error ?? "";
                RenderInfo(frame);
                RenderChoices();
                RenderInput();
                if (frame.RequiresLegacy) SetLegacy(true);
                ObserveStageBoundary(frame);
                if (frame.Error is not null) GD.PushError(frame.Error);
                _renderedFrames++;
                break;
            default: throw new InvalidDataException("Unknown private presentation operation: " + entry.Kind);
        }
    }

    private void RenderScreen()
    {
        // Bound visible layout work, not source/history retention.
        var lines = new List<NativeEvent>(200);
        for (var node = _screen.Last; node is not null && lines.Count < 200; node = node.Previous)
            lines.Add(node.Value);
        if (_screenRoles.Count == 0)
        {
            lines.Reverse();
            _transcript.Text = (_screen.Count > lines.Count ? "〔完整内容见“完整历史”〕\n" : "") +
                string.Join("\n", lines.Select(line => line.Text));
            return;
        }
        _transcript.Clear();
        if (_screen.Count > lines.Count) _transcript.AddText("〔完整内容见“完整历史”〕\n");
        for (int i = lines.Count - 1; i >= 0; i--)
        {
            if (_screenRoles.TryGetValue(lines[i].Sequence, out var role))
            {
                _transcript.PushBold();
                _transcript.AddText(role == StageTextRole.Dialogue ? "对话｜" : "剧情｜");
                _transcript.Pop();
            }
            _transcript.AddText(i == 0 ? lines[i].Text : lines[i].Text + "\n");
        }
    }

    private void RenderInput()
    {
        bool waiting = _playerCanSubmit && _presentationFailure is null && !_transitioning && !_closing && _shown is { RequestId: >= 0, Ended: false } frame &&
            frame.InputType != "Void" && _submittedRevision != frame.Revision;
        _input.Editable = waiting && _shown!.InputType is "StrValue" or "IntValue" or "AnyValue";
        _send.Disabled = !waiting || _shown!.InputType is "PrimitiveMouseKey" or "IntButton" or "StrButton";
        _newGame.Visible = _legacyLoad.Visible = NativeDecision.BuiltInTitleInput(_shown, load: false) is not null;
        _newGame.Disabled = _legacyLoad.Disabled = !waiting;
        _restart.Disabled = _transitioning || _shown is null;
        _stop.Disabled = _transitioning || _shown is null || _shown.Ended;
        RenderRoutePanel();
    }

    private void RenderChoices()
    {
        var frame = _shown;
        for (int i = 0; i < _choiceButtons.Length; i++)
        {
            var button = _choiceButtons[i];
            int index = _choiceOffset + i;
            bool present = frame is not null && index < frame.Choices.Length;
            button.Visible = present;
            if (!present)
            {
                button.Name = $"NativeChoice{i}";
                continue;
            }
            var choice = frame!.Choices[index];
            var target = TargetForChoice(frame, choice);
            button.Name = target is null ? $"NativeChoice{i}" : $"NativeTargetId{target.Index}";
            button.Text = target is not null
                ? (target.Number is long id ? $"ID {id} · {choice.Label}" : $"索引 {target.Index} · {choice.Label}")
                : _localRoutes?.Match(frame, choice) is { } route
                    ? string.Create(CultureInfo.InvariantCulture, $"{choice.Label}  \u2192 {route.ToArea}/{route.ToRoom}")
                    : choice.Label;
            button.Disabled = !_playerCanSubmit || _transitioning || frame.Ended || frame.RequestId < 0 ||
                _submittedRevision == frame.Revision || _presentationFailure is not null;
        }
        _page.Text = frame is null || frame.Choices.Length == 0 ? "" :
            $"{_choiceOffset + 1}–{Math.Min(_choiceOffset + ChoicePageSize, frame.Choices.Length)} / {frame.Choices.Length}";
    }

    private bool Submit(NativeFrame frame, string value)
    {
        if (_presentationFailure is not null || _transitioning || _closing || frame.Revision == _submittedRevision) return false;
        bool queued = NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, value);
        if (queued)
        {
            _submittedRevision = frame.Revision;
            RenderChoices(); RenderInput();
        }
        return queued;
    }

    private void SubmitTitle(bool load)
    {
        if (_shown is { } frame && NativeDecision.BuiltInTitleInput(frame, load) is { } original)
            Submit(frame, original);
    }

    public override void _UnhandledKeyInput(InputEvent @event)
    {
        if (@event is InputEventKey { Pressed: true, Echo: false, Keycode: Key.Enter or Key.KpEnter } &&
            TryContinueReading())
            GetViewport().SetInputAsHandled();
    }

    private void ContinueOnReadingClick(InputEvent @event)
    {
        if (@event is InputEventMouseButton { ButtonIndex: MouseButton.Left, Pressed: false } &&
            TryContinueReading())
            GetViewport().SetInputAsHandled();
    }

    private bool TryContinueReading() =>
        _modern.IsVisibleInTree() && !_send.Disabled &&
        _shown is { InputType: "EnterKey" or "AnyKey", Choices.Length: 0 } frame &&
        Submit(frame, "");

    private void SendText()
    {
        if (_shown is { } frame)
            Submit(frame, frame.InputType is "EnterKey" or "AnyKey" ? "" : _input.Text);
    }
}
