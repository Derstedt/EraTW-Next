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
    private Window _historyWindow = null!;
    private OptionButton _historySessions = null!;
    private RichTextLabel _historyText = null!;
    private Label _historyLocation = null!;
    private readonly List<string> _historyPaths = new();
    private long _historyOffset;
    private long _historyRequest;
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
        _historySessions.ItemSelected += index => { _historyOffset = 0; _ = RenderHistoryAsync(); };
        layout.AddChild(_historySessions);
        _historyLocation = new Label();
        layout.AddChild(_historyLocation);
        _historyText = new RichTextLabel { BbcodeEnabled = false, Threaded = true, SizeFlagsVertical = SizeFlags.ExpandFill };
        layout.AddChild(_historyText);
        var row = new HBoxContainer();
        layout.AddChild(row);
        var previous = new Button { Text = "上一页" };
        var next = new Button { Text = "下一页 / 刷新" };
        previous.Pressed += () => { _historyOffset = Math.Max(0, _historyOffset - HistoryPageSize); _ = RenderHistoryAsync(); };
        next.Pressed += () => { _historyOffset += HistoryPageSize; _ = RenderHistoryAsync(); };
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
        _ = RenderHistoryAsync();
        _historyWindow.PopupCentered();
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
                string reviewed = ReviewStage(journal, page);
                if (reviewed.Length != 0) text += "\n\n\u6f14\u51fa\u5b57\u5e55\uff08\u53ea\u8bfb\uff09\n" + reviewed;
                return (Offset: offset, Count: count, Length: page.Count, Text: text);
            });
            if (request != _historyRequest || !IsInsideTree()) return;
            _historyOffset = result.Offset;
            _historyLocation.Text = $"{result.Offset + 1}–{result.Offset + result.Length} / {result.Count} · {path}";
            _historyText.Text = result.Text;
        }
        catch (Exception error)
        {
            if (request == _historyRequest && IsInsideTree())
                _historyText.Text = "无法读取记录：" + error.Message;
        }
    }
}
