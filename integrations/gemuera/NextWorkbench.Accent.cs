#nullable enable
using System;
using System.Globalization;
using Godot;

public partial class NextWorkbench
{
    private Color? _appliedAccent, _draftAccent;
    private bool _accentValid = true, _typingAccentProgrammatically;
    private LineEdit _accentInput = null!;
    private Label _accentHint = null!;
    private ColorRect _accentSwatch = null!;
    private Button _paletteApply = null!, _paletteSave = null!, _accentReset = null!;
    private Color? ChosenAccent => EditingPalette ? _draftAccent : _appliedAccent;

    private static double AccentLuminance(Color color)
    {
        static double Channel(double v) => v <= .04045 ? v / 12.92 : Math.Pow((v + .055) / 1.055, 2.4);
        return .2126 * Channel(color.R) + .7152 * Channel(color.G) + .0722 * Channel(color.B);
    }

    private static double AccentContrast(Color a, Color b)
    {
        double x = AccentLuminance(a), y = AccentLuminance(b);
        return (Math.Max(x, y) + .05) / (Math.Min(x, y) + .05);
    }

    private static double RailAccentContrast(Color custom, ReadingPalette p) =>
        Math.Min(AccentContrast(custom, p.Rail), AccentContrast(custom, p.Button));

    private static double FocusAccentContrast(Color custom, ReadingPalette p) =>
        Math.Min(Math.Min(AccentContrast(custom, p.Rail), AccentContrast(custom, p.Button)),
            Math.Min(AccentContrast(custom, p.Hover), AccentContrast(custom, p.Pressed)));

    private Color RailAccent(ReadingPalette p) => ChosenAccent is { } custom &&
        RailAccentContrast(custom, p) >= 4.5 ? custom : p.Accent;

    private Color FocusAccent(ReadingPalette p) => ChosenAccent is { } custom &&
        FocusAccentContrast(custom, p) >= 3 ? custom : p.Accent;

    private Color ChromeAccent(ReadingPalette p) => ChosenAccent is { } custom &&
        AccentContrast(custom, p.Frame) >= 4.5 ? custom : p.FrameAccent;

    private void BuildAccentEditor(VBoxContainer column)
    {
        var row = new HBoxContainer();
        column.AddChild(row);
        row.AddChild(new Label { Text = "强调色" });
        var swatchFrame = new PanelContainer { CustomMinimumSize = new Vector2(26, 22),
            SizeFlagsVertical = SizeFlags.ShrinkCenter, MouseFilter = MouseFilterEnum.Ignore };
        row.AddChild(swatchFrame);
        _accentSwatch = new ColorRect
        {
            Name = "PaletteAccentSwatch", MouseFilter = MouseFilterEnum.Ignore,
            CustomMinimumSize = new Vector2(20, 16)
        };
        swatchFrame.AddChild(_accentSwatch);
        _accentInput = new LineEdit
        {
            Name = "PaletteAccentInput", MaxLength = 7, PlaceholderText = "#RRGGBB",
            CustomMinimumSize = new Vector2(120, 0), AccessibilityName = "强调色，十六进制 RGB"
        };
        _accentInput.TextChanged += OnAccentTextChanged;
        row.AddChild(_accentInput);
        _accentReset = new Button { Name = "PaletteAccentReset", Text = "预设色" };
        _accentReset.Pressed += () => { _draftAccent = null; ResetAccentField(); ApplyPalette(); };
        row.AddChild(_accentReset);
        _accentHint = new Label
        {
            Name = "PaletteAccentHint", AutowrapMode = TextServer.AutowrapMode.WordSmart
        };
        column.AddChild(_accentHint);
    }

    private static string FormatAccent(Color color) => "#" + color.ToHtml(false).ToUpperInvariant();

    private static bool TryParseAccent(string? text, out Color color)
    {
        color = default;
        if (text is not { Length: 7 } || text[0] != '#' || !uint.TryParse(text.AsSpan(1),
            NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out _)) return false;
        color = new Color(text);
        return true;
    }

    private void ResetAccentField()
    {
        _accentValid = true;
        _typingAccentProgrammatically = true;
        _accentInput.Text = _draftAccent is { } c ? FormatAccent(c) : "";
        _typingAccentProgrammatically = false;
    }

    private void OnAccentTextChanged(string text)
    {
        if (!EditingPalette || _typingAccentProgrammatically) return;
        _accentValid = TryParseAccent(text, out Color accent);
        if (_accentValid)
        {
            _draftAccent = accent;
            ApplyPalette();
        }
        else RefreshAccentFeedback();
    }

    private void RefreshAccentFeedback()
    {
        var p = CurrentPalette;
        _accentSwatch.Color = ChosenAccent ?? p.Accent;
        _paletteApply.Disabled = !_accentValid;
        _paletteSave.Disabled = _appearancePath is null || !_accentValid;
        if (!_accentValid)
        {
            _accentHint.Text = "请输入完整的 #RRGGBB，或点「预设色」恢复。";
            return;
        }
        if (ChosenAccent is not { } c)
        {
            _accentHint.Text = "使用预设强调色；可输入 #RRGGBB 自订。";
            return;
        }
        double ratio = RailAccentContrast(c, p);
        string measured = ratio.ToString("F2", CultureInfo.InvariantCulture);
        string explanation = ratio < 4.5 || FocusAccentContrast(c, p) < 3
            ? "对比不足；文字或焦点保留易读预设色。"
            : "文字及焦点均达到对比要求。";
        _accentHint.Text = $"强调色对比 {measured}:1 · {explanation}";
    }
}
