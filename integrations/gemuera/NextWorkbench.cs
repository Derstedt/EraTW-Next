#nullable enable
using Godot;
using System;
using System.Collections.Generic;
using System.IO;
using System.Globalization;
using System.Linq;
using System.Text;
using EraTW.Next.GEmuera;

public partial class NextWorkbench : Control
{
    private NextNativeSurface _native = null!;
    private Control _hostArea = null!;
    private SubViewport _viewport = null!;
    private EmueraMain _nativeMain = null!;
    private PanelContainer _modern = null!;
    private RichTextLabel _transcript = null!;
    private Label _state = null!, _page = null!, _source = null!;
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
    // Keep only the reviewed display identity, not full interpreter trace or TARGET.
    private readonly record struct ScreenLine(string Raw, string? RolePreview, long Sequence, StageVoice? Voice,
        string? MenuPreview, string? Function = null);
    private readonly LinkedList<ScreenLine> _screen = new();
    private bool _showLiveRoles, _startWithLiveRoles;
    private long _cursor, _submittedRevision = -1;
    private string _gameRoot = "";
    private bool _test;
    private enum SurfaceMode { Reading, InlineNative, FullNative }
    private SurfaceMode _surfaceMode;
    private bool _automaticNativeSurface;
    private bool _legacy => NativeSurfaceActive;
    private readonly Dictionary<long, StageTextRole> _screenRoles = new();
    private bool NativeSurfaceActive => _surfaceMode != SurfaceMode.Reading;
    private Window.ContentScaleModeEnum _legacyScaleMode;
    private Window.ContentScaleAspectEnum _legacyScaleAspect;
    private Vector2I _legacyScaleSize;
    private bool _fixedCanvasPreview;
    private static readonly Vector2I ModernCanvasSize = new(1920, 1080);
    private readonly System.Diagnostics.Stopwatch _elapsed = new();
    private int _renderedFrames, _choiceOffset;
    private const int ChoicePageSize = 16;
    private double _maximumProjectionMs, _maximumReadMs, _maximumApplyMs, _maximumRenderMs;
    private readonly List<double> _projectionSamples = new();

    public override void _Ready()
    {
        _test = OS.GetCmdlineUserArgs().Contains("--next-self-test");
        _fixedCanvasPreview = OS.GetCmdlineUserArgs().Contains("--next-fixed-canvas");
        _previewOriginalW1Portrait = OS.GetCmdlineUserArgs().Contains("--next-w1-original-portrait");
        _showLiveRoles = _startWithLiveRoles = OS.GetCmdlineUserArgs().Contains("--next-h07-live-preview");
        var rootArg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--game-root=", StringComparison.Ordinal));
        string requested = rootArg is null
            ? ProjectSettings.GlobalizePath("res://Next/fixture") : rootArg["--game-root=".Length..];
        if (!TryConfigureGameDirectory(requested, out string reason))
        {
            ShowStartupRecovery(reason);
            return;
        }
        StartWorkbench(rootArg is not null);
    }

    private void StartWorkbench(bool explicitGameRoot)
    {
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
        const string n01CheckpointPrefix = "--next-n01-checkpoint-root=";
        if (!_test && explicitGameRoot && OS.GetCmdlineUserArgs().FirstOrDefault(
                arg => arg.StartsWith(n01CheckpointPrefix, StringComparison.Ordinal)) is { } n01CheckpointArg)
            EmueraThread.instance.NextConfigureN01Checkpoints(_gameRoot, n01CheckpointArg[n01CheckpointPrefix.Length..]);
        else if (!_test && OS.GetCmdlineUserArgs().Contains("--next-fixture-checkpoints"))
            EmueraThread.instance.NextConfigureFixtureCheckpoints(
                ProjectSettings.GlobalizePath("res://"), _gameRoot,
                ProjectSettings.GlobalizePath("user://next/original-fixture-checkpoints"));
        else if (!_test && explicitGameRoot && OS.GetCmdlineUserArgs().Contains("--next-content-checkpoints"))
            EmueraThread.instance.NextConfigureContentCheckpoints(_gameRoot,
                ProjectSettings.GlobalizePath("user://next/local-content-checkpoints"));
        NextBridge.Enabled = true;
        SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var layout = new VBoxContainer();
        layout.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        AddChild(layout);
        ConfigureAppearance();
        ConfigureOfflineReview();
        const string mediaPrefix = "--next-media=";
        if (OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(mediaPrefix, StringComparison.Ordinal)) is { } mediaArg)
            ConfigureMedia(mediaArg[mediaPrefix.Length..]);
        BuildSceneToolbar(layout);
        BuildCheckpointPanel(_sceneToolbar);
        BuildInfoPanels(_sceneToolbar);
        BuildRoutePanel(_sceneToolbar);
        _newGame = new Button { Text = "开始新游戏", Visible = false };
        _legacyLoad = new Button { Text = "读取原生档", Visible = false };
        _newGame.Pressed += () => SubmitTitle(false);
        _legacyLoad.Pressed += () => SubmitTitle(true);
        _sceneToolbar.AddChild(_newGame);
        _sceneToolbar.AddChild(_legacyLoad);
        BuildStage(layout);

        _hostArea = new Control { SizeFlagsVertical = SizeFlags.ExpandFill, ClipContents = true };
        layout.AddChild(_hostArea);
        _native = new NextNativeSurface
        {
            Name = "NativeSurface", Stretch = true, Visible = false, FocusMode = FocusModeEnum.All,
            AccessibilityName = "原生游戏交互"
        };
        _viewport = new SubViewport
        {
            Size = new Vector2I(1280, 720), HandleInputLocally = true,
            RenderTargetUpdateMode = SubViewport.UpdateMode.Disabled
        };
        _native.AddChild(_viewport);
        BuildReadingScene(_hostArea);
        _transcript.GuiInput += ContinueOnReadingClick;
        _readingRail.GuiInput += ContinueOnReadingClick;
        _dialoguePaper.GuiInput += ContinueOnReadingClick;
        BuildPortrait(_readingColumn);
        if (MediaEnabled) AttachMedia();
        const string backgroundArg = "--next-background-map=";
        ConfigureBackdrop(OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(backgroundArg, StringComparison.Ordinal))
            ?[backgroundArg.Length..]);
        BuildWorldNavigation(_hostArea,
            _test || (!explicitGameRoot && OS.GetCmdlineUserArgs().Contains("--next-w1-original")));
        // Keep the same parent and same subtree for the lifespan of the VM.
        // Later sibling order also makes the native overlay receive the hit.
        _hostArea.AddChild(_native);
        _hostArea.Resized += SyncNativeRect;
        _sceneStage.ItemRectChanged += SyncNativeRect;
        BuildHistory();
        BuildReadingSize();
        _historyWindow.VisibilityChanged += HistoryVisibilityChanged;
        var window = GetWindow();
        _legacyScaleMode = window.ContentScaleMode;
        _legacyScaleAspect = window.ContentScaleAspect;
        _legacyScaleSize = window.ContentScaleSize;
        ApplyNativeSurface();
        BuildScrollView();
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
                }, OS.GetCmdlineUserArgs().Contains("--next-trial-acceptance") ? RunTrialAcceptance : null);
        }
        catch (Exception failure) when (failure is IOException or ArgumentException or System.Net.Sockets.SocketException)
        {
            GD.PushError("Local control could not start: " + failure.Message);
            GetTree().Quit(2); return;
        }
        _nativeMain = ResourceLoader.Load<PackedScene>("res://main.tscn").Instantiate<EmueraMain>();
        _viewport.AddChild(_nativeMain);
        ApplyRequestedWindowSize();
        if (OS.GetCmdlineUserArgs().Contains("--next-w1-gpu-baseline"))
            _ = PrintGraphicsBaselineAsync();
        _elapsed.Start();
        if (OS.GetCmdlineUserArgs().Contains("--next-fixed-canvas-test")) _ = TestFixedCanvasAsync();
        else if (_test) _ = SelfTestAsync();
        else if (OS.GetCmdlineUserArgs().Contains("--next-w1-world-fallback-test")) _ = TestW1WorldFallbackAsync();
        else if (OS.GetCmdlineUserArgs().Contains("--next-w1-movement-test")) _ = TestMovementWorkbenchAsync();
        else if (OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--next-w1-reload-test=")) is { } reloadArg)
            _ = TestColdRestoreWorkbenchAsync(reloadArg["--next-w1-reload-test=".Length..]);
    }

    public override void _ExitTree()
    {
        if (MediaEnabled) DisposeMedia();
        RestoreGameAudioOnExit();
        _reviewCancel?.Cancel();
        _control?.Dispose(); _control = null;
        _reader?.Dispose();
    }

    private bool NeedsNativePresentation(NativeFrame frame)
    {
        if (MountedScroll(frame) && frame is { Ended: false, RequestId: >= 0, InputType: not "Void" })
            return !frame.TrialScrollInput;
        return frame.RequiresLegacy && !(MediaEnabled && frame.TrialTextInputComplete && frame.TimeoutMs <= 0 &&
            frame.Region is { Status: "observed", ProfileId: "n01-tw-a-4910" });
    }

    private bool MustKeepNativeVisible()
    {
        var frame = NextBridge.Latest ?? _shown;
        return frame is { Ended: false, RequestId: >= 0 } &&
            (NeedsNativePresentation(frame) || (_explorationReturn?.Session == frame.SessionId && frame.TimeoutMs > 0));
    }

    private void SetSurfaceMode(SurfaceMode mode, bool focusNative = false, bool automatic = false)
    {
        // All entry points share this guard, including the full-view toggle.
        if (mode == SurfaceMode.Reading && MustKeepNativeVisible())
        {
            mode = SurfaceMode.InlineNative;
            focusNative = true;
        }
        if (_surfaceMode == mode) return;
        if (mode != SurfaceMode.Reading && Exploring) GoToWorld(WorldPage.Reading, false);
        if (mode == SurfaceMode.Reading) _explorationReturn = null;
        bool hadNativeFocus = _native.HasFocus();
        _surfaceMode = mode;
        _automaticNativeSurface = automatic && mode == SurfaceMode.InlineNative;
        Array.Clear(_pressedChoices);
        ApplyNativeSurface();
        RenderChoices();
        RenderInput();
        if (focusNative && !MediaPanelOpen && NativeSurfaceActive && !_native.InputSuspended)
            _native.GrabFocus();
        else if (hadNativeFocus && !NativeSurfaceActive)
            _inlineToggle.GrabFocus();
    }

    // Tests and explicit full-native toggle keep the full-view escape hatch.
    private void SetLegacy(bool enabled) =>
        SetSurfaceMode(enabled ? SurfaceMode.FullNative : SurfaceMode.Reading);

    private void ApplyNativeSurface()
    {
        bool full = _surfaceMode == SurfaceMode.FullNative;
        var window = GetWindow();
        bool fixedCanvas = !full && _fixedCanvasPreview;
        window.ContentScaleSize = fixedCanvas ? ModernCanvasSize : _legacyScaleSize;
        window.ContentScaleAspect = fixedCanvas ? Window.ContentScaleAspectEnum.Keep : _legacyScaleAspect;
        window.ContentScaleMode = full ? _legacyScaleMode
            : fixedCanvas ? Window.ContentScaleModeEnum.CanvasItems : Window.ContentScaleModeEnum.Disabled;
        ReflowHistory();
        ReflowAppearancePreview();
        _modern.Visible = !full && !Exploring;
        _worldShell.Visible = Exploring && !NativeSurfaceActive;
        RefreshExploreEntry();
        _inlineNativeNotice.Visible = _surfaceMode == SurfaceMode.InlineNative;
        UpdateExplorationReturn();
        ReflowReadingScene();
        SyncNativeRect();
        _native.Visible = NativeSurfaceActive;
        ApplyNativeInputOwner();
    }

    private void SyncNativeRect()
    {
        if (!NativeSurfaceActive || !_native.IsInsideTree()) return;
        Rect2 target = _surfaceMode == SurfaceMode.InlineNative
            ? _sceneStage.GetGlobalRect()
            : _hostArea.GetGlobalRect();
        _native.GlobalPosition = target.Position;
        _native.Size = target.Size;
    }

    private void ApplyNativeInputOwner()
    {
        bool allowed = NativeSurfaceActive && !_transitioning && !_closing && !_historyWindow.Visible && !EditingPalette && !MediaPanelOpen;
        _native.InputSuspended = !allowed;
        _native.MouseFilter = allowed ? MouseFilterEnum.Stop : MouseFilterEnum.Ignore;
        _viewport.GuiDisableInput = !allowed;
    }

    public override void _Process(double delta)
    {
        bool canSubmit = NextBridge.CanSubmitPlayer(_shown);
        if (canSubmit != _playerCanSubmit)
        {
            _playerCanSubmit = canSubmit;
            if (_shown is not null) { RenderChoices(); RenderInput(); }
        }
        RenderCheckpointPanel();
        if (!_controlFailureShown && _control?.Failure is { } controlFailure)
        {
            _controlFailureShown = true;
            GD.PushError("Local native control stopped: " + controlFailure);
        }
        var journal = NextBridge.Journal;
        if (journal is null)
        {
            _timedInputNotice.Hide();
            return;
        }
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
                FinishOfflineReview();
                _reviewRoot = null;
                _reader = new PresentationCursor(journal, _reviewTools is null ? null : ObserveReviewRoot);
                _presentationFailure = null;
                if (Exploring) GoToWorld(WorldPage.Reading, true);
                _cursor = 0; _shown = null;
                _screenRoles.Clear();
                if (MediaEnabled) RefreshMedia(null);
                _showLiveRoles = _startWithLiveRoles;
                SyncLiveRoleToggle();
                ResetMovementWorld();
                UpdateExplorationReturn();
                PresentReadingPlace(null);
                ObserveBackdrop(null);
                _screen.Clear(); _choiceOffset = 0; _submittedRevision = -1;
                _speakingWait = null; _speakingThrough = 0;
                AddHistorySession(journal);
            }
            if (_presentationFailure is not null) return;
            bool dirty = false;
            for (int i = 0; i < 32 && _reader!.TryTake(out var entry); i++)
            {
                long applyStart = System.Diagnostics.Stopwatch.GetTimestamp();
                ObserveStageEvent(entry);
                ApplyEvent(entry);
                ObserveScrollPrint(entry);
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
            PumpBackdrop();
            PumpOfflineReview();
            SyncScrollView();
            RenderStage();
            // Disk failures have an independent terminal path, even if no event could be written.
            if (NextBridge.Latest is { Ended: true, Error: not null } terminal)
            {
                _state.Text = terminal.Error;
                _diagnostics.Show();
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
            _diagnostics.Show();
            GD.PushError(error.ToString());
            _ = StopAsync();
        }
        finally
        {
            RenderTimedInputNotice();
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
            case "trace-return": break;
            case "begin": _screen.Clear(); _screenRoles.Clear(); break;
            case "append":
                // Keep the reviewed alternative ready for a display-only toggle.
                StageVoice? voice = null;
                var preview = entry.KojoSpans is not null ? RenderVerifiedKojoLine(entry, out voice) : entry.Text;
                _screen.AddLast(new ScreenLine(entry.Text, ReferenceEquals(preview, entry.Text) ? null : preview,
                    entry.Sequence, voice, ModernMenuText(entry), entry.Source?.Function));
                break;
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
                _legacySceneColor = new Color(((argb >> 16) & 255) / 255f,
                    ((argb >> 8) & 255) / 255f, (argb & 255) / 255f, 1f);
                PaintStageAccent();
                break;
            case "state":
                var frame = entry.State ?? throw new InvalidDataException("Missing input state.");
                // Typed text belongs to the exact native prompt, not merely
                // the visible field or a later request that looks the same.
                if (_input.Text.Length > 0 && (_shown is not { Ended: false } previous ||
                    frame.Ended || previous.SessionId != frame.SessionId || previous.RequestId != frame.RequestId ||
                    previous.InputType != frame.InputType || previous.ContentEpoch != frame.ContentEpoch || previous.LoadEpoch != frame.LoadEpoch))
                    _input.Text = "";
                if (!SameVisibleDecision(_shown, frame))
                {
                    if (_worldPage == WorldPage.Atlas && !_originalWorld) ClearExitInspection();
                    _choiceOffset = 0;
                    _choiceScroll.ScrollVertical = 0;
                    if (_choiceButtons.Any(button => button.HasFocus())) _actionHeading.GrabFocus();
                }
                _shown = frame;
                _playerCanSubmit = NextBridge.CanSubmitPlayer(frame);
                RenderInfo(frame);
                if (IsNativeOpening(frame) && Exploring)
                {
                    GoToWorld(WorldPage.Reading, false);
                    _transcript.GrabFocus();
                }
                RefreshExploreEntry();
                ObserveSpeakingWait(frame);
                SyncLiveRoleToggle();
                ObserveMovementWorld(frame);
                UpdateExplorationReturn();
                PresentReadingPlace(frame);
                ObserveBackdrop(frame);
                ObserveStageBoundary(frame);
                if (MediaEnabled) RefreshMedia(frame);
                SyncInlinePlaceStrip();
                _state.Text = $"{frame.EngineState} · {frame.InputType} · 请求 {frame.RequestId}";
                _source.Text = $"{frame.FunctionName} · {frame.SourceFile}:{frame.SourceLine}";
                RenderChoices();
                RenderInput();
                if (NeedsNativePresentation(frame) && _surfaceMode == SurfaceMode.Reading)
                    SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true, automatic: true);
                else if (_automaticNativeSurface && frame.Region?.ProfileId == "n01-tw-a-4910" &&
                         _surfaceMode == SurfaceMode.InlineNative && !MustKeepNativeVisible())
                    SetSurfaceMode(SurfaceMode.Reading);
                if (frame.Error is not null) GD.PushError(frame.Error);
                _renderedFrames++;
                break;
            default: throw new InvalidDataException("Unknown private presentation operation: " + entry.Kind);
        }
    }

    private static string? ModernMenuText(NativeEvent entry)
    {
        if (entry.MenuBreaks is not { IsDefaultOrEmpty: false } breaks) return null;
        var text = new StringBuilder();
        int start = 0;
        foreach (int end in breaks)
        {
            if (end <= start || end >= entry.Text.Length ||
                (char.IsHighSurrogate(entry.Text[end - 1]) && char.IsLowSurrogate(entry.Text[end])))
                return null;
            text.Append(entry.Text, start, end - start).Append(" · ");
            start = end;
        }
        return text.Append(entry.Text, start, entry.Text.Length - start).ToString();
    }

    private void RenderScreen()
    {
        if (_shown is { Ended: false, Error: null } f && MountedScroll(f))
        {
            _transcript.Text = _scrollText;
            SyncInlinePlaceStrip();
            return;
        }
        // Bound visible layout work, not source/history retention.
        var lines = new List<string>(200);
        bool showRoles = _showLiveRoles && LiveRolesAvailable;
        if (showRoles && _screen.Last is { } newest && LiveSpeakerName(newest.Value) is { } speaker)
            lines.Add($"〔角色发言 · {speaker}〕\n{newest.Value.Raw}");
        for (var node = lines.Count > 0 ? _screen.Last?.Previous : _screen.Last;
            node is not null && lines.Count < 200; node = node.Previous)
        {
            var line = node.Value;
            var text = (showRoles ? line.RolePreview : null) ?? line.MenuPreview ?? line.Raw;
            if (_screenRoles.TryGetValue(line.Sequence, out var role))
                text = role == StageTextRole.Dialogue ? "〔对话〕" + text : "〔剧情〕" + text;
            lines.Add(text);
        }
        lines.Reverse();
        _transcript.Text = (_screen.Count > lines.Count ? "〔完整内容见“完整历史”〕\n" : "") +
            string.Join("\n", lines);
        SyncInlinePlaceStrip();
    }

    private void RenderInput()
    {
        UpdateStoryKeyCue();
        bool waiting = _playerCanSubmit && !MediaPanelOpen && !EditingPalette && !ReadingHistory && !NativeSurfaceActive && !Exploring && _presentationFailure is null && !_transitioning && !_closing && _shown is { RequestId: >= 0, Ended: false } frame &&
            frame.InputType != "Void" && _submittedRevision != frame.Revision;
        string? type = _shown?.InputType;
        string kind = type switch
        {
            "StrValue" => "文字",
            "IntValue" => "编号",
            "AnyValue" => "文字或编号",
            _ => ""
        };
        bool continuing = type is "EnterKey" or "AnyKey";
        _input.Editable = waiting && kind.Length > 0;
        _input.AccessibilityName = "输入" + kind;
        _send.Disabled = !waiting || type is "PrimitiveMouseKey" or "IntButton" or "StrButton";
        _input.Visible = _input.Editable;
        _readingInputKind.Visible = _input.Visible;
        _readingInputKind.Text = kind;
        _send.Visible = _input.Visible || (waiting && continuing);
        _send.Text = continuing ? "继续" : "提交";
        _send.AccessibilityName = continuing ? "继续演出" : "提交" + kind;
        _restart.Disabled = _transitioning || _shown is null;
        _stop.Disabled = _transitioning || _shown is null || _shown.Ended;
        _newGame.Visible = waiting && NativeDecision.BuiltInTitleInput(_shown, false) is not null;
        _legacyLoad.Visible = _newGame.Visible;
        RenderRoutePanel();
    }

    private void RenderChoices()
    {
        var frame = _shown;
        bool canChoose = !MediaPanelOpen && !EditingPalette && !ReadingHistory && !NativeSurfaceActive && !Exploring && !_transitioning && !_closing &&
            _presentationFailure is null && frame is { Ended: false, RequestId: >= 0 } &&
            _submittedRevision != frame.Revision;
        int count = frame?.Choices.Length ?? 0;
        // A redraw of the same decision may revise the number of visible choices.
        _choiceOffset = Math.Min(_choiceOffset, Math.Max(0, (count - 1) / ChoicePageSize * ChoicePageSize));
        for (int i = 0; i < _choiceButtons.Length; i++)
        {
            var button = _choiceButtons[i];
            int index = _choiceOffset + i;
            bool present = frame is not null && index < frame.Choices.Length;
            button.Visible = present;
            if (!present) { _visibleChoices[i] = null; continue; }
            var choice = frame!.Choices[index];
            _visibleChoices[i] = new ChoiceIntent(frame, choice.Value);
            if (_choiceLabels[i].Text != choice.Label)
            {
                _choiceLabels[i].Text = choice.Label;
                button.AccessibilityName = choice.Label;
                MeasureChoice(i);
            }
            button.Disabled = !canChoose;
        }
        // The native pane already presents this decision. Keep its companion
        // prose and guidance, not a second disabled copy of its action controls.
        bool showChoices = !NativeSurfaceActive && count > 0;
        _choiceScroll.Visible = showChoices;
        _actionHeading.Visible = showChoices;
        UpdateChoiceReadHint();
        _pager.Visible = showChoices && count > ChoicePageSize;
        _previousChoices.Disabled = !canChoose || _choiceOffset == 0;
        _nextChoices.Disabled = !canChoose || _choiceOffset + ChoicePageSize >= count;
        _page.Text = count == 0 ? "" :
            $"{_choiceOffset + 1}–{Math.Min(_choiceOffset + ChoicePageSize, count)} / {count}";
    }

    private bool Submit(NativeFrame frame, string value)
    {
        if (MediaPanelOpen || EditingPalette || ReadingHistory || NativeSurfaceActive || Exploring || _presentationFailure is not null || _transitioning || _closing || frame.Revision == _submittedRevision) return false;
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
        _scroll is not { Visible: true } && !_checkpointPanel.Visible &&
        !_playerInfo.Dialog.Visible && !_targetInfo.Dialog.Visible &&
        _modern.IsVisibleInTree() && !_send.Disabled &&
        _shown is { InputType: "EnterKey" or "AnyKey", Choices.Length: 0 } frame &&
        Submit(frame, "");

    private void SendText()
    {
        if (_shown is { } frame)
            Submit(frame, frame.InputType is "EnterKey" or "AnyKey" ? "" : _input.Text);
    }
}
