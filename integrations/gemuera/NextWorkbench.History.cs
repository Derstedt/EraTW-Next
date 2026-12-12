#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private Control _historyWindow = null!;
    private PanelContainer _historyPanel = null!;
    private Button _historyOpen = null!;
    private Control[] _historyTabs = [];
    private bool ReadingHistory => _historyWindow is { Visible: true };
    private OptionButton _historySessions = null!;
    private RichTextLabel _historyText = null!;
    private Label _historyLocation = null!;
    private readonly List<string> _historyPaths = new();
    private long _historyOffset;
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
            AccessibilityName = "历史会话", ClipText = true, FitToLongestItem = false
        };
        _historySessions.ItemSelected += index => { _historyOffset = 0; _ = RenderHistoryAsync(); };
        layout.AddChild(_historySessions);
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
        var previous = new Button { Text = "上一页" };
        var next = new Button { Text = "下一页 / 刷新" };
        var back = new Button { Name = "HistoryReturn", Text = "返回游戏" };
        previous.Pressed += () => { _historyOffset = Math.Max(0, _historyOffset - HistoryPageSize); _ = RenderHistoryAsync(); };
        next.Pressed += () => { _historyOffset += HistoryPageSize; _ = RenderHistoryAsync(); };
        back.Pressed += CloseHistory;
        row.AddChild(previous); row.AddChild(next); row.AddChild(back);
        _historyTabs = [_historySessions, _historyText, previous, next, back];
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

    private void ShowHistory()
    {
        if (_historyPaths.Count > 0)
        {
            _historySessions.Select(_historyPaths.Count - 1);
            _historyOffset = 0;
        }
        _historyPanel.AddThemeStyleboxOverride("panel", Surface(CurrentPalette.Rail, 18, 12));
        _historyText.AddThemeFontOverride("normal_font", _transcript.GetThemeFont("normal_font"));
        _historyText.AddThemeFontSizeOverride("normal_font_size", _readingType);
        ReflowHistory();
        _historyWindow.Show();
        _historyText.GrabFocus();
        _ = RenderHistoryAsync();
    }

    private void ReflowHistory()
    {
        var size = GetWindow().Size;
        _historyPanel.CustomMinimumSize = new Vector2(
            Math.Clamp(size.X - 24, 1, 900), Math.Clamp(size.Y - 32, 1, 600));
        _historyPanel.ResetSize();
    }

    private void CloseHistory()
    {
        if (!ReadingHistory) return;
        _historyWindow.Hide();
        _historyOpen.GrabFocus();
    }

    private void HistoryVisibilityChanged()
    {
        Array.Clear(_pressedChoices);
        ApplyNativeInputOwner();
        RenderChoices();
        RenderInput();
    }

    private void RouteHistoryKey(InputEvent @event)
    {
        if (@event is not InputEventKey { Pressed: true } key) return;
        var viewport = GetViewport();
        if (key.IsActionPressed("ui_cancel", true, true))
        {
            if (!key.Echo) CloseHistory();
            viewport.SetInputAsHandled();
            return;
        }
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

    private async Task RenderHistoryAsync()
    {
        long request = ++_historyRequest;
        if (_historySessions.Selected < 0) { _historyText.Text = "尚无记录。"; return; }
        string path = _historyPaths[_historySessions.Selected];
        var live = NextBridge.Journal;
        long first = _historyOffset;
        try
        {
            var result = await Task.Run(() =>
            {
                using var archive = live?.Path == path ? null : PresentationJournal.OpenReadOnly(path);
                var journal = archive ?? live!;
                long count = journal.Count;
                long offset = first >= count ? (count == 0 ? 0 : (count - 1) / HistoryPageSize * HistoryPageSize) : first;
                var page = journal.ReadPage(offset, HistoryPageSize);
                string text = string.Join("\n", page.Select(e =>
                    $"#{e.Sequence} {e.Kind} {e.Source?.File}:{e.Source?.Line} {e.Source?.Function}\n{e.Text}" +
                    (e.State is null ? "" : $"请求 {e.State.RequestId} · {e.State.InputType}")));
                return (Offset: offset, Count: count, Length: page.Count, Text: text);
            });
            if (request != _historyRequest || !IsInsideTree()) return;
            _historyOffset = result.Offset;
            _historyLocation.Text = result.Length == 0 ? "尚无记录" :
                $"第 {result.Offset + 1}–{result.Offset + result.Length} 条 / 共 {result.Count} 条";
            _historyLocation.TooltipText = path;
            _historyText.Text = result.Text;
        }
        catch (Exception error)
        {
            if (request == _historyRequest && IsInsideTree())
                _historyText.Text = "无法读取记录：" + error.Message;
        }
    }
}
