#nullable enable
using Godot;

public partial class NextWorkbench
{
    private static readonly int[] ReadingSizes = [18, 22, 26, 30, 36];
    private static readonly int[] ReadingSpacings = [0, 4, 8];
    private static readonly int[] ReadingGutters = [4, 12, 24];
    private int _readingPoints = 18, _readingSpacing = 4, _readingGutter = 12;
    private Button _readingSize = null!;
    private ConfirmationDialog _readingDialog = null!;
    private OptionButton _readingPicker = null!, _spacingPicker = null!, _gutterPicker = null!;
    private MarginContainer _readingMargins = null!, _previewMargins = null!;
    private RichTextLabel _readingSample = null!;

    private void BuildReadingSize()
    {
        _readingDialog = new ConfirmationDialog
        {
            Title = "阅读设置", OkButtonText = "应用", CancelButtonText = "取消"
        };
        AddChild(_readingDialog);
        var controls = new VBoxContainer();
        _readingDialog.AddChild(controls);
        _readingPicker = AddReadingPicker(controls, "字号", ReadingSizes);
        _spacingPicker = AddReadingPicker(controls, "行距", ReadingSpacings);
        _gutterPicker = AddReadingPicker(controls, "页边距", ReadingGutters);
        _previewMargins = new MarginContainer();
        controls.AddChild(_previewMargins);
        _readingSample = new RichTextLabel
        {
            BbcodeEnabled = false, FitContent = true, ScrollActive = false,
            Text = "预览：灯影落在纸上。\n[1] 继续阅读",
            CustomMinimumSize = new Vector2(300, 100)
        };
        _previewMargins.AddChild(_readingSample);
        const string path = "user://next-reading.cfg";
        var settings = new ConfigFile();
        if (settings.Load(path) == Error.Ok)
        {
            _readingPoints = ReadLayoutValue(settings, "points", ReadingSizes, _readingPoints);
            _readingSpacing = ReadLayoutValue(settings, "spacing", ReadingSpacings, _readingSpacing);
            _readingGutter = ReadLayoutValue(settings, "gutter", ReadingGutters, _readingGutter);
        }
        _readingDialog.Confirmed += () =>
        {
            ApplyReadingLayout(_readingPicker.GetSelectedId(), _spacingPicker.GetSelectedId(), _gutterPicker.GetSelectedId());
            WriteReadingValues(settings);
            if (settings.Save(path) != Error.Ok) GD.PushWarning("Reading settings could not be saved.");
        };
        ApplyReadingLayout(_readingPoints, _readingSpacing, _readingGutter);
        var exchange = new HBoxContainer();
        controls.AddChild(exchange);
        AddReadingFileAction(exchange, "导入预览", FileDialog.FileModeEnum.OpenFile, file =>
        {
            var imported = new ConfigFile();
            if (imported.Load(file) != Error.Ok) { GD.PushWarning("Reading layout could not be imported."); return; }
            _readingPicker.Select(System.Array.IndexOf(ReadingSizes,
                ReadLayoutValue(imported, "points", ReadingSizes, _readingPoints)));
            _spacingPicker.Select(System.Array.IndexOf(ReadingSpacings,
                ReadLayoutValue(imported, "spacing", ReadingSpacings, _readingSpacing)));
            _gutterPicker.Select(System.Array.IndexOf(ReadingGutters,
                ReadLayoutValue(imported, "gutter", ReadingGutters, _readingGutter)));
            ShowReadingSizePreview();
        });
        AddReadingFileAction(exchange, "导出布局", FileDialog.FileModeEnum.SaveFile, file =>
        {
            var exported = new ConfigFile();
            WriteReadingValues(exported);
            if (exported.Save(file) != Error.Ok) GD.PushWarning("Reading layout could not be exported.");
        });
    }

    private void WriteReadingValues(ConfigFile output)
    {
        output.SetValue("reading", "points", _readingPoints);
        output.SetValue("reading", "spacing", _readingSpacing);
        output.SetValue("reading", "gutter", _readingGutter);
    }

    private void AddReadingFileAction(HBoxContainer row, string label, FileDialog.FileModeEnum mode,
        System.Action<string> fileSelected)
    {
        var dialog = new FileDialog
        {
            Title = label, Access = FileDialog.AccessEnum.Filesystem, FileMode = mode,
            Filters = ["*.cfg ; Reading layout"]
        };
        _readingDialog.AddChild(dialog);
        dialog.FileSelected += fileSelected.Invoke;
        var button = new Button { Text = label };
        button.Pressed += () => dialog.PopupCenteredRatio(.7f);
        row.AddChild(button);
    }

    private static int ReadLayoutValue(ConfigFile settings, string key, int[] choices, int fallback)
    {
        var value = settings.GetValue("reading", key, fallback);
        if (value.VariantType != Variant.Type.Int) return fallback;
        long number = value.AsInt64();
        foreach (int choice in choices)
            if (choice == number) return choice;
        return fallback;
    }

    private OptionButton AddReadingPicker(VBoxContainer parent, string text, int[] sizes)
    {
        var row = new HBoxContainer();
        parent.AddChild(row);
        row.AddChild(new Label { Text = text });
        var picker = new OptionButton { AccessibilityName = text };
        foreach (int size in sizes)
            picker.AddItem(size == 36 ? "36（200%）" : size.ToString(), size);
        row.AddChild(picker);
        picker.ItemSelected += _ => ShowReadingSizePreview();
        return picker;
    }

    private void OpenReadingSize()
    {
        _readingPicker.Select(System.Array.IndexOf(ReadingSizes, _readingPoints));
        _spacingPicker.Select(System.Array.IndexOf(ReadingSpacings, _readingSpacing));
        _gutterPicker.Select(System.Array.IndexOf(ReadingGutters, _readingGutter));
        ShowReadingSizePreview();
        _readingDialog.PopupCentered();
    }

    private void ShowReadingSizePreview()
    {
        SetReadingText(_readingSample, _readingPicker.GetSelectedId(), _spacingPicker.GetSelectedId());
        SetReadingMargins(_previewMargins, _gutterPicker.GetSelectedId());
    }

    private void ApplyReadingLayout(int points, int spacing, int gutter)
    {
        (_readingPoints, _readingSpacing, _readingGutter) = (points, spacing, gutter);
        SetReadingText(_transcript, points, spacing);
        SetReadingText(_historyText, points, spacing);
        SetReadingMargins(_readingMargins, gutter);
        foreach (var choice in _choiceButtons)
            choice.AddThemeFontSizeOverride("font_size", points);
    }

    private static void SetReadingText(RichTextLabel label, int points, int spacing)
    {
        label.AddThemeFontSizeOverride("normal_font_size", points);
        label.AddThemeConstantOverride("line_separation", spacing);
    }

    private static void SetReadingMargins(MarginContainer margins, int gutter)
    {
        margins.AddThemeConstantOverride("margin_left", gutter);
        margins.AddThemeConstantOverride("margin_right", gutter);
    }
}
