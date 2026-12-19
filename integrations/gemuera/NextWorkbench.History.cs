#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private Control _historyWindow = null!;
    private PanelContainer _historyPanel = null!;
    private Button _historyOpen = null!, _historyPrevious = null!, _historyNext = null!, _historyLatest = null!;
    private bool _historyLoading;
    private Control[] _historyTabs = [];
    private Control? _historyReturnFocus;
    private bool ReadingHistory => _historyWindow is { Visible: true };
    private OptionButton _historySessions = null!;
    private CheckButton _historyTechnical = null!, _historyPerformancePreview = null!;
    private bool _showHistoryPerformancePreview;
    private (string Narrative, string Trace, string Preview)? _historyViews;
    private RichTextLabel _historyText = null!;
    private Label _historyLocation = null!;
    private readonly List<string> _historyPaths = new();
    private long _historyOffset;
    private int _historyPageOrigin;
    private long _historyRequest;
    private const int HistoryPageSize = 64;

    private void BuildHistory()
    {
        _historyWindow = new ColorRect
        {
            Name = "HistoryOverlay", Color = new Color(0, 0, 0, .56f), Visible = false,
            MouseFilter = MouseFilterEnum.Stop, Theme = _readingTheme
        };
        AddChild(_historyWindow);
        _historyWindow.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var center = new CenterContainer { MouseFilter = MouseFilterEnum.Ignore };
        _historyWindow.AddChild(center);
        center.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _historyPanel = new PanelContainer { Name = "HistoryPanel" };
        center.AddChild(_historyPanel);
        var layout = new VBoxContainer();
        layout.AddThemeConstantOverride("separation", 8);
        _historyPanel.AddChild(layout);
        var title = new Label { Text = "演出历史 · 仅本机" };
        title.AddThemeFontSizeOverride("font_size", 18);
        layout.AddChild(title);
        _historySessions = new OptionButton
        {
            AccessibilityName = "历史会话", ClipText = true, FitToLongestItem = false,
            SizeFlagsHorizontal = SizeFlags.ExpandFill
        };
        _historySessions.ItemSelected += index => _ = RenderHistoryAsync(firstOverride: 0, originOverride: 0);
        var filters = new HBoxContainer();
        layout.AddChild(filters);
        filters.AddChild(_historySessions);
        _historyTechnical = new CheckButton
        {
            Name = "HistoryTechnical", Text = "技术记录",
            TooltipText = "显示同一页的来源、请求和非正文事件"
        };
        _historyTechnical.Toggled += _ => ApplyHistoryView();
        filters.AddChild(_historyTechnical);
        _showHistoryPerformancePreview = OS.GetCmdlineUserArgs().Contains("--next-h07-history-preview");
        _historyPerformancePreview = new CheckButton
        {
            Name = "HistoryPerformancePreview", Text = "演出预览", Visible = _showHistoryPerformancePreview,
            TooltipText = "仅按来源完整的原文片段显示角色发言或旁白；不能核实的行原样保留。"
        };
        _historyPerformancePreview.Toggled += _ => ApplyHistoryView();
        filters.AddChild(_historyPerformancePreview);
        _historyLocation = new Label { Text = "尚无记录" };
        layout.AddChild(_historyLocation);
        _historyText = new RichTextLabel
        {
            BbcodeEnabled = false, Threaded = true, SizeFlagsVertical = SizeFlags.ExpandFill,
            SelectionEnabled = true, FocusMode = FocusModeEnum.All,
            AutowrapMode = TextServer.AutowrapMode.WordSmart, AccessibilityName = "演出记录正文"
        };
        layout.AddChild(_historyText);
        var row = new HBoxContainer();
        layout.AddChild(row);
        _historyPrevious = new Button { Name = "HistoryPrevious", Text = "上一页", Disabled = true };
        _historyNext = new Button { Name = "HistoryNext", Text = "下一页", Disabled = true };
        _historyLatest = new Button { Name = "HistoryLatest", Text = "最新记录",
            TooltipText = "刷新并跳到当前会话的最后一页" };
        var back = new Button { Name = "HistoryReturn", Text = "返回游戏" };
        _historyPrevious.Pressed += () =>
        {
            if (!_historyLoading && !_historyPrevious.Disabled)
                _ = RenderHistoryAsync(firstOverride: _historyOffset - HistoryPageSize);
        };
        _historyNext.Pressed += () =>
        {
            if (!_historyLoading && !_historyNext.Disabled)
                _ = RenderHistoryAsync(firstOverride: _historyOffset + HistoryPageLength(_historyOffset, _historyPageOrigin));
        };
        _historyLatest.Pressed += () =>
        {
            if (!_historyLoading && !_historyLatest.Disabled) _ = RenderHistoryAsync(latest: true);
        };
        back.Pressed += CloseHistory;
        row.AddChild(_historyPrevious); row.AddChild(_historyNext);
        row.AddChild(_historyLatest); row.AddChild(back);
        _historyTabs = [_historySessions, _historyTechnical, _historyPerformancePreview, _historyText, _historyPrevious, _historyNext,
            _historyLatest, back];
        GetWindow().SizeChanged += ReflowHistory;
        ReflowHistory();
        Directory.CreateDirectory(NextBridge.HistoryDirectory);
        foreach (string path in Directory.EnumerateFiles(NextBridge.HistoryDirectory, "*.etnlog").OrderBy(File.GetLastWriteTimeUtc))
            AddHistoryPath(path);
    }

    private void AddHistoryPath(string path)
    {
        if (_historyPaths.Contains(path)) return;
        _historyPaths.Add(path);
        _historySessions.AddItem(Path.GetFileNameWithoutExtension(path));
    }

    private void AddHistorySession(PresentationJournal journal) => AddHistoryPath(journal.Path);

    private void ShowHistory() => ShowHistoryPage(_historyPaths.Count - 1);

    private void ShowHistoryPage(int index, long? offset = null, Control? returnFocus = null)
    {
        if (index >= 0) _historySessions.Select(index);
        _historyReturnFocus = returnFocus;
        _historyPanel.AddThemeStyleboxOverride("panel", Surface(CurrentPalette.Rail, 18, 12));
        _historyText.AddThemeFontOverride("normal_font", _transcript.GetThemeFont("normal_font"));
        _historyText.AddThemeFontSizeOverride("normal_font_size", _readingType);
        ReflowHistory();
        _historyTechnical.SetPressedNoSignal(false);
        _historyPerformancePreview.SetPressedNoSignal(false);
        _historyWindow.Show();
        _historyText.GrabFocus();
        // A shortcut starts at an exact journal record, not a rounded page.
        // Keep that grid for both directions, including a shorter first page.
        int origin = (int)(offset.GetValueOrDefault() % HistoryPageSize);
        _ = RenderHistoryAsync(latest: offset is null, firstOverride: offset, originOverride: origin);
    }

    private void ReflowHistory()
    {
        var size = GetViewportRect().Size;
        _historyPanel.CustomMinimumSize = new Vector2(
            Math.Clamp(size.X - 24, 1, 900), Math.Clamp(size.Y - 32, 1, 600));
        _historyPanel.ResetSize();
    }

    private void CloseHistory()
    {
        if (!ReadingHistory) return;
        _historyWindow.Hide();
        var from = _historyReturnFocus;
        _historyReturnFocus = null;
        if (from is ScrollView)
        {
            SyncScrollView();
            if (_scroll is { Visible: true } scroll) scroll.FocusWait();
        }
        else if (from is not null && GodotObject.IsInstanceValid(from) && from.IsVisibleInTree())
            from.GrabFocus();
        else _historyOpen.GrabFocus();
    }

    private void HistoryVisibilityChanged()
    {
        SyncInlinePlaceStrip();
        Array.Clear(_pressedChoices);
        ApplyNativeInputOwner();
        RenderChoices();
        RenderInput();
    }

    private void RouteHistoryInput(InputEvent @event)
    {
        var viewport = GetViewport();
        if (IsReadingPanelCancel(@event))
        {
            if (!@event.IsEcho()) CloseHistory();
            viewport.SetInputAsHandled();
            return;
        }
        if (@event is not InputEventKey { Pressed: true } key) return;
        bool backwards = key.IsActionPressed("ui_focus_prev", true, true);
        if (!backwards && !key.IsActionPressed("ui_focus_next", true, true)) return;
        int index = Array.IndexOf(_historyTabs, viewport.GuiGetFocusOwner());
        int count = _historyTabs.Length;
        if (backwards && index < 0) index = 0;
        for (int i = 0; i < count; i++)
        {
            index = (index + count + (backwards ? -1 : 1)) % count;
            var target = _historyTabs[index];
            if (!target.IsVisibleInTree() || target is BaseButton { Disabled: true }) continue;
            target.GrabFocus();
            break;
        }
        viewport.SetInputAsHandled();
    }

    private void ApplyHistoryView()
    {
        if (_historyViews is not { } views) return;
        _historyText.Text = _historyTechnical.ButtonPressed ? views.Trace :
            _showHistoryPerformancePreview && _historyPerformancePreview.ButtonPressed ? views.Preview : views.Narrative;
        if (_scroll is not null) _historyText.Text = ScrollText(_historyText.Text);
        _historyText.ScrollToLine(0);
    }

    private static string RenderVerifiedKojoLine(NativeEvent entry) => RenderVerifiedKojoLine(entry, out _);

    private readonly record struct StageVoice(long Epoch, long Root, long Command, long Number);

    private static string RenderVerifiedKojoLine(NativeEvent entry, out StageVoice? stageVoice)
    {
        stageVoice = null;
        StageVoice? uniform = null;
        bool singleVoice = true;
        if (entry.Line is not { IsLogicalLine: true, IsLineEnd: true } ||
            entry.KojoSpans is not { IsDefaultOrEmpty: false } spans || string.IsNullOrWhiteSpace(entry.Text))
            return entry.Text;

        // Validate the whole native line before adding any headings. An
        // unbound fragment must not inherit the previous fragment's voice.
        const int MaximumSections = 24;
        var sections = new List<(KojoVoice Voice, int Start)>();
        int cursor = 0;
        foreach (var span in spans)
        {
            if (span?.Context is not { Source: { } source, Voice: { } role } context)
                return entry.Text;
            var revision = source.Revision;
            if (span.Start != cursor || span.Length <= 0 || span.Length > entry.Text.Length - cursor ||
                span.OriginOffset < 0 ||
                (cursor > 0 && char.IsLowSurrogate(entry.Text[cursor]) && char.IsHighSurrogate(entry.Text[cursor - 1])) ||
                revision is null || revision.Length != 64 || !revision.All(Uri.IsHexDigit) ||
                source.Line <= 0 || source.DefinitionLine <= 0 || context.Disposition is not ("original" or "unknown") ||
                role.Evidence != "reviewed-exact-source-statement" ||
                (role.Kind == "character" ? role.CharacterNumber is null or < 0 :
                    role.Kind != "narrator" || role.CharacterNumber is not null)) return entry.Text;

            // The visual stage needs stronger evidence than a role caption:
            // a single character and one actual command root across the whole line.
            StageVoice? voice = role.CharacterNumber is { } number && context.CommandRequestId is { } command &&
                context.Disposition == "original" ? new(context.Epoch, context.RootId, command, number) : null;
            if (cursor == 0) uniform = voice;
            else if (uniform != voice) singleVoice = false;
            if (sections.Count == 0 || sections[^1].Voice != role)
            {
                if (sections.Count == MaximumSections) return entry.Text;
                sections.Add((role, cursor));
            }
            cursor += span.Length;
        }
        if (cursor != entry.Text.Length || sections.Count == 0) return entry.Text;

        if (singleVoice) stageVoice = uniform;
        var preview = new StringBuilder(entry.Text.Length);
        for (int i = 0; i < sections.Count; i++)
        {
            var (role, start) = sections[i];
            int end = i + 1 < sections.Count ? sections[i + 1].Start : cursor;
            if (i > 0) preview.Append('\n');
            preview.Append(role.Kind == "narrator" ? "〔旁白〕\n" : "〔角色发言〕\n");
            preview.Append(entry.Text, start, end - start);
        }
        return preview.ToString();
    }

    private static int HistoryPageLength(long offset, int origin) =>
        offset == 0 && origin > 0 ? origin : HistoryPageSize;

    private void UpdateHistoryNavigation(long offset, long count)
    {
        bool previousHadFocus = _historyPrevious.HasFocus();
        bool nextHadFocus = _historyNext.HasFocus();
        _historyPrevious.Disabled = offset == 0;
        _historyNext.Disabled = offset + HistoryPageLength(offset, _historyPageOrigin) >= count;
        _historyLatest.Disabled = _historySessions.Selected < 0;
        if (ReadingHistory && ((previousHadFocus && _historyPrevious.Disabled) ||
            (nextHadFocus && _historyNext.Disabled)))
            _historyText.GrabFocus();
    }

    private async Task RenderHistoryAsync(bool latest = false, long? firstOverride = null, int? originOverride = null)
    {
        long request = ++_historyRequest;
        _historyLoading = true;
        _historyViews = null;
        _historyText.Text = _historySessions.Selected < 0 ? "尚无记录。" : "正在读取记录…";
        if (_historySessions.Selected < 0)
        {
            _historyLocation.Text = "尚无记录";
            _historyLocation.TooltipText = "";
            _historyLoading = false;
            UpdateHistoryNavigation(0, 0);
            return;
        }
        string path = _historyPaths[_historySessions.Selected];
        var live = NextBridge.Journal;
        long first = firstOverride ?? _historyOffset;
        int origin = originOverride ?? _historyPageOrigin;
        bool showPreview = _showHistoryPerformancePreview;
        bool scrollHistory = _scroll is not null;
        try
        {
            var result = await Task.Run(() =>
            {
                using var archive = live?.Path == path ? null : PresentationJournal.OpenReadOnly(path);
                var journal = archive ?? live!;
                long count = journal.Count;
                long lastPage = count == 0 ? 0 : (count - 1) / HistoryPageSize * HistoryPageSize;
                bool ordinaryLatest = latest || first >= count;
                long offset = ordinaryLatest ? lastPage : Math.Max(0, first);
                int pageOrigin = ordinaryLatest ? 0 : origin;
                var page = journal.ReadPage(offset, HistoryPageLength(offset, pageOrigin));
                // The reading view shows what was printed, including text later
                // removed. It is not a replay of the final on-screen state.
                var printed = page.Where(e => e.Kind == "append" && (!scrollHistory || !MapOutput(e.Source?.Function)));
                string narrative = string.Join("\n", printed.Select(e => e.Text));
                string preview = showPreview ? string.Join("\n", printed.Select(RenderVerifiedKojoLine)) : narrative;
                string trace = string.Join("\n", page.Select(e =>
                    $"#{e.Sequence} {e.Kind} {e.Source?.File}:{e.Source?.Line} {e.Source?.Function}" +
                    (e.Count > 0 ? $" · {e.Count} 行" : "") + $"\n{e.Text}" +
                    (e.State is null ? "" : $"请求 {e.State.RequestId} · {e.State.InputType}")));
                return (Offset: offset, Origin: pageOrigin, Count: count, Length: page.Count,
                    Narrative: narrative, Trace: trace, Preview: preview);
            });
            if (request != _historyRequest || !IsInsideTree()) return;
            _historyOffset = result.Offset;
            _historyPageOrigin = result.Origin;
            UpdateHistoryNavigation(result.Offset, result.Count);
            _historyLocation.Text = result.Length == 0 ? "尚无记录" :
                $"记录 {result.Offset + 1}–{result.Offset + result.Length} / 共 {result.Count} 条";
            _historyLocation.TooltipText = path;
            _historyViews = (
                string.IsNullOrWhiteSpace(result.Narrative) ? "本页没有正文，可翻页或查看技术记录。" : result.Narrative,
                result.Length == 0 ? "尚无记录。" : result.Trace,
                string.IsNullOrWhiteSpace(result.Preview) ? "本页没有正文，可翻页或查看技术记录。" : result.Preview);
            ApplyHistoryView();
        }
        catch (Exception error)
        {
            if (request == _historyRequest && IsInsideTree())
            {
                UpdateHistoryNavigation(0, 0);
                _historyLocation.Text = "无法读取记录";
                _historyLocation.TooltipText = path;
                _historyText.Text = "无法读取记录：" + error.Message;
            }
        }
        finally
        {
            if (request == _historyRequest) _historyLoading = false;
        }
    }
}
