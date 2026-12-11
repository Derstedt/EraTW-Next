using System;
using System.Linq;
using EraTW.Next.Runtime;
using Godot;

namespace EraTW.Next.Player;

/// <summary>Presentation only. No variable mutation, rule evaluation or raw legacy references.</summary>
public partial class DialogueView : Control
{
    public event Action<InputTicket, string> InputSelected;
    private RichTextLabel _text;
    private Label _speaker;
    private Label _diagnostic;
    private HFlowContainer _choices;
    private LineEdit _input;
    private Button _submit;
    private Button _history;
    private TextureRect _background;
    private TextureRect _portrait;
    private AudioStreamPlayer _audio;
    private RuntimeFrame _frame;
    private bool _showHistory;
    private PresentationDirector _director;

    public override void _Ready()
    {
        SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        MouseFilter = MouseFilterEnum.Ignore;
        _background = new TextureRect { MouseFilter = MouseFilterEnum.Ignore,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize, StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered };
        AddChild(_background); _background.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _portrait = new TextureRect { MouseFilter = MouseFilterEnum.Ignore,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize, StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered };
        AddChild(_portrait);
        _portrait.AnchorLeft = 0.55f; _portrait.AnchorRight = 1; _portrait.AnchorTop = 0.1f; _portrait.AnchorBottom = 0.8f;
        _audio = new AudioStreamPlayer(); AddChild(_audio);
        var panel = new PanelContainer(); AddChild(panel);
        panel.AnchorLeft = 0.03f; panel.AnchorRight = 0.97f; panel.AnchorTop = 0.55f; panel.AnchorBottom = 0.97f;
        var margin = new MarginContainer(); panel.AddChild(margin);
        foreach (string side in new[] { "left", "right", "top", "bottom" }) margin.AddThemeConstantOverride("margin_" + side, 14);
        var box = new VBoxContainer(); margin.AddChild(box);
        var heading = new HBoxContainer(); box.AddChild(heading);
        _speaker = new Label { Text = "旁白", SizeFlagsHorizontal = SizeFlags.ExpandFill }; heading.AddChild(_speaker);
        _history = new Button { Text = "查看完整历史" }; heading.AddChild(_history);
        _history.Pressed += () => { _showHistory = !_showHistory; RenderText(); };
        _text = new RichTextLabel { BbcodeEnabled = false, SizeFlagsVertical = SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(0, 100), ScrollFollowing = true };
        box.AddChild(_text);
        _choices = new HFlowContainer(); box.AddChild(_choices);
        var inputRow = new HBoxContainer(); box.AddChild(inputRow);
        _input = new LineEdit { SizeFlagsHorizontal = SizeFlags.ExpandFill, PlaceholderText = "输入原引擎要求的值" };
        inputRow.AddChild(_input);
        _submit = new Button { Text = "继续 / 提交" }; inputRow.AddChild(_submit);
        _submit.Pressed += SubmitText; _input.TextSubmitted += _ => SubmitText();
        _diagnostic = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart }; box.AddChild(_diagnostic);
    }

    public void ResetForGame(string gameRoot)
    {
        _frame = null; _text.Text = "正在加载…"; _background.Texture = null; _portrait.Texture = null; _audio.Stop();
        _director = new PresentationDirector(gameRoot, _background, _portrait, _audio, this);
        _diagnostic.Text = _director.LoadError ?? "演出未配置时保留旁白；复杂旧页面可切换原生兼容视图。";
    }

    public void Apply(RuntimeFrame frame)
    {
        _frame = frame;
        RenderText();
        foreach (Node child in _choices.GetChildren()) { _choices.RemoveChild(child); child.QueueFree(); }
        _input.Editable = frame.Prompt?.NeedsValue == true;
        _submit.Disabled = frame.Prompt is null;
        if (frame.Prompt is not null)
        {
            var ticket = frame.Prompt.Ticket;
            foreach (var choice in frame.Rows.SelectMany(x => x.Choices).DistinctBy(x => (x.Value, x.Label)))
            {
                var button = new Button { Text = choice.Label };
                string value = choice.Value;
                button.Pressed += () => InputSelected?.Invoke(ticket, value);
                _choices.AddChild(button);
            }
        }
        try { _speaker.Text = _director?.Apply(frame.Source?.Function) ?? "旁白"; }
        catch (Exception error)
        {
            _diagnostic.Text = "演出资源错误（游戏规则仍由原引擎继续）：" + error.Message;
            GD.PrintErr(error);
        }
    }

    private void RenderText()
    {
        if (_frame is null) return;
        var rows = _frame.Rows.Where(x => !string.IsNullOrWhiteSpace(x.Text));
        _text.Text = string.Join("\n", (_showHistory ? rows : rows.TakeLast(8)).Select(x => x.Text));
        _history.Text = _showHistory ? "返回当前片段" : "查看完整历史";
    }

    private void SubmitText()
    {
        if (_frame?.Prompt is not null)
            InputSelected?.Invoke(_frame.Prompt.Ticket, _frame.Prompt.NeedsValue ? _input.Text : "");
    }
}
