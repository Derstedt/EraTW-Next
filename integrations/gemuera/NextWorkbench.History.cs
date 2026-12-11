#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private Window _historyWindow = null!;
    private OptionButton _historySessions = null!;
    private RichTextLabel _historyText = null!;
    private Label _historyLocation = null!;
    private readonly List<string> _historyPaths = new();
    private long _historyOffset;
    private const int HistoryPageSize = 64;

    private void BuildHistory()
    {
        _historyWindow = new Window { Title = "完整演出记录（仅保存在本机）", Size = new Vector2I(900, 600), Visible = false };
        AddChild(_historyWindow);
        _historyWindow.CloseRequested += _historyWindow.Hide;
        var layout = new VBoxContainer();
        layout.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _historyWindow.AddChild(layout);
        _historySessions = new OptionButton();
        _historySessions.ItemSelected += _ => { _historyOffset = 0; RenderHistory(); };
        layout.AddChild(_historySessions);
        _historyLocation = new Label();
        layout.AddChild(_historyLocation);
        _historyText = new RichTextLabel { BbcodeEnabled = false, SizeFlagsVertical = SizeFlags.ExpandFill };
        layout.AddChild(_historyText);
        var row = new HBoxContainer();
        layout.AddChild(row);
        var previous = new Button { Text = "上一页" };
        var next = new Button { Text = "下一页 / 刷新" };
        previous.Pressed += () => { _historyOffset = Math.Max(0, _historyOffset - HistoryPageSize); RenderHistory(); };
        next.Pressed += () => { _historyOffset += HistoryPageSize; RenderHistory(); };
        row.AddChild(previous); row.AddChild(next);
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
        RenderHistory();
        _historyWindow.PopupCentered();
    }

    private void RenderHistory()
    {
        if (_historySessions.Selected < 0) { _historyText.Text = "尚无记录。"; return; }
        string path = _historyPaths[_historySessions.Selected];
        var live = NextBridge.Journal;
        bool isLive = live?.Path == path;
        PresentationJournal? archive = null;
        try
        {
            var journal = isLive ? live! : archive = PresentationJournal.OpenReadOnly(path);
            long count = journal.Count;
            if (_historyOffset >= count) _historyOffset = count == 0 ? 0 : (count - 1) / HistoryPageSize * HistoryPageSize;
            var page = journal.ReadPage(_historyOffset, HistoryPageSize);
            _historyLocation.Text = $"{_historyOffset + 1}–{_historyOffset + page.Count} / {count} · {path}";
            _historyText.Text = string.Join("\n", page.Select(e =>
                $"#{e.Sequence} {e.Kind} {e.Source?.File}:{e.Source?.Line} {e.Source?.Function}\n{e.Text}" +
                (e.State is null ? "" : $"请求 {e.State.RequestId} · {e.State.InputType}")));
        }
        catch (Exception error) { _historyText.Text = "无法读取记录：" + error.Message; }
        finally { archive?.Dispose(); }
    }
}
