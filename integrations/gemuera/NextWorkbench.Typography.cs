#nullable enable
using System;
using System.Linq;
using Godot;

public partial class NextWorkbench
{
    private enum BodyTypeface { Sans, Serif }
    private sealed record ResolvedTypeface(Font Font, string EffectiveName, bool UsesFallback);
    private static readonly string[] SansFamilies =
        ["Noto Sans CJK SC", "Source Han Sans SC", "思源黑体", "Microsoft YaHei UI", "Microsoft YaHei",
         "微软雅黑", "PingFang SC", "苹方-简", "SimHei", "黑体"];
    private static readonly string[] SerifFamilies =
        ["Noto Serif CJK SC", "Source Han Serif SC", "思源宋体", "Songti SC", "宋体-简",
         "SimSun", "宋体", "STSong"];
    private BodyTypeface _appliedTypeface;
    private BodyTypeface _draftTypeface;
    private BodyTypeface CurrentTypeface => EditingPalette ? _draftTypeface : _appliedTypeface;
    private ResolvedTypeface _sansTypeface = null!, _serifTypeface = null!;
    private Font? _displayedBodyFont;
    private HBoxContainer _fontEditorRow = null!;
    private Button _fontSans = null!, _fontSerif = null!;
    private Label _fontHint = null!, _fontSample = null!;

    private static ResolvedTypeface ResolveTypeface(string[] installed, string[] ranked, Font fallback)
    {
        foreach (string preferred in ranked)
        {
            string? family = installed.FirstOrDefault(name => name.Equals(preferred, StringComparison.OrdinalIgnoreCase));
            if (family is null) continue;
            var resource = new SystemFont { FontNames = [family], AllowSystemFallback = true };
            string realName = resource.GetFontName();
            bool expectedFamily = ranked.Any(name => realName.Equals(name, StringComparison.OrdinalIgnoreCase) ||
                realName.StartsWith(name + " ", StringComparison.OrdinalIgnoreCase));
            if (expectedFamily && resource.HasChar('月') && resource.HasChar('汉'))
                return new(resource, realName, UsesFallback: false);
            resource.Dispose();
        }
        string fallbackName = fallback.GetFontName();
        return new(fallback, string.IsNullOrWhiteSpace(fallbackName) ? "引擎默认字体" : fallbackName,
            UsesFallback: true);
    }

    private void ConfigureReadingFonts()
    {
        // On Windows, enumerating unrelated font families can trigger a DirectWrite error.
        // Probe the ranked families directly; ResolveTypeface checks the actual name and glyphs.
        string[]? installed = OperatingSystem.IsWindows() ? null : OS.GetSystemFonts();
        _sansTypeface = ResolveTypeface(installed ?? SansFamilies, SansFamilies, _readingTheme.DefaultFont);
        _serifTypeface = ResolveTypeface(installed ?? SerifFamilies, SerifFamilies, _sansTypeface.Font);
    }

    private void BuildReadingFontEditor(VBoxContainer column)
    {
        var row = _fontEditorRow = new HBoxContainer();
        column.AddChild(row);
        row.AddChild(new Label { Text = "阅读字体" });
        _fontSans = new Button { Name = "PaletteFontSans", Text = "黑体", ToggleMode = true };
        _fontSerif = new Button { Name = "PaletteFontSerif", Text = "宋体", ToggleMode = true };
        _fontSans.Pressed += () => PreviewTypeface(BodyTypeface.Sans);
        _fontSerif.Pressed += () => PreviewTypeface(BodyTypeface.Serif);
        row.AddChild(_fontSans);
        row.AddChild(_fontSerif);
        _fontSample = new Label
        {
            Name = "PaletteFontSample", Text = "江月入窗，灯影初明。",
            AutowrapMode = TextServer.AutowrapMode.WordSmart,
            SizeFlagsHorizontal = SizeFlags.ExpandFill
        };
        row.AddChild(_fontSample);
        _fontHint = new Label { Name = "PaletteFontHint", AutowrapMode = TextServer.AutowrapMode.WordSmart };
        column.AddChild(_fontHint);
    }

    private void PreviewTypeface(BodyTypeface choice)
    {
        if (!EditingPalette) return;
        _draftTypeface = choice;
        ApplyReadingTypeface();
        RefreshAccentFeedback();
    }

    private void ApplyReadingTypeface()
    {
        bool serif = CurrentTypeface == BodyTypeface.Serif;
        var resolved = serif ? _serifTypeface : _sansTypeface;
        string requested = serif ? "宋体" : "黑体";
        _fontHint.Text = resolved.UsesFallback
            ? $"所需{requested}不可用，已回退：{resolved.EffectiveName}"
            : $"{requested} · 主字体：{resolved.EffectiveName}";
        _fontSans.SetPressedNoSignal(!serif);
        _fontSerif.SetPressedNoSignal(serif);
        if (ReferenceEquals(_displayedBodyFont, resolved.Font)) return;
        _displayedBodyFont = resolved.Font;
        _transcript.AddThemeFontOverride("normal_font", resolved.Font);
        _fontSample.AddThemeFontOverride("font", resolved.Font);
        _previewChoice.AddThemeFontOverride("font", resolved.Font);
        for (int i = 0; i < _choiceLabels.Length; i++)
        {
            _choiceLabels[i].AddThemeFontOverride("font", resolved.Font);
            MeasureChoice(i);
        }
    }
}
