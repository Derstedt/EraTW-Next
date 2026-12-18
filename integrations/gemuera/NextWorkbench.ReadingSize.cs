#nullable enable
using Godot;

public partial class NextWorkbench
{
    private static readonly int[] ReadingSizes = [18, 22, 26, 30, 36];
    private int _readingPoints = ReadingSizes[0];
    private Button _readingSize = null!;
    private ConfirmationDialog _readingDialog = null!;
    private OptionButton _readingPicker = null!;
    private Label _readingSample = null!;

    private void BuildReadingSize()
    {
        _readingDialog = new ConfirmationDialog
        {
            Title = "正文字号", OkButtonText = "应用", CancelButtonText = "取消"
        };
        AddChild(_readingDialog);
        var controls = new VBoxContainer();
        _readingDialog.AddChild(controls);
        _readingPicker = new OptionButton();
        foreach (int points in ReadingSizes)
            _readingPicker.AddItem(points == 36 ? "36（200%）" : points.ToString(), points);
        controls.AddChild(_readingPicker);
        _readingSample = new Label
        {
            Text = "预览：灯影落在纸上。\n[1] 继续阅读",
            AutowrapMode = TextServer.AutowrapMode.WordSmart,
            CustomMinimumSize = new Vector2(300, 100)
        };
        controls.AddChild(_readingSample);
        _readingPicker.ItemSelected += _ => ShowReadingSizePreview();
        _readingDialog.Confirmed += () => ApplyReadingSize(_readingPicker.GetSelectedId());
        ApplyReadingSize(_readingPoints);
    }

    private void OpenReadingSize()
    {
        _readingPicker.Select(System.Array.IndexOf(ReadingSizes, _readingPoints));
        ShowReadingSizePreview();
        _readingDialog.PopupCentered();
    }

    private void ShowReadingSizePreview() =>
        _readingSample.AddThemeFontSizeOverride("font_size", _readingPicker.GetSelectedId());

    private void ApplyReadingSize(int points)
    {
        _readingPoints = points;
        _transcript.AddThemeFontSizeOverride("normal_font_size", points);
        foreach (var choice in _choiceButtons)
            choice.AddThemeFontSizeOverride("font_size", points);
    }
}
