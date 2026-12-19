#nullable enable
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private Button _checkpoints = null!, _saveCheckpoint = null!, _readCheckpoint = null!, _readAutomatic = null!;
    private AcceptDialog _checkpointPanel = null!;
    private SpinBox _checkpointSlot = null!;
    private Label _checkpointStatus = null!;
    private Task<bool>? _checkpointAction;
    private bool _checkpointReading;
    private readonly Button[] _manualSlots = new Button[100];
    private PanelContainer _gallerySurface = null!;
    private Label _galleryTitle = null!;
    private Color? _galleryAccent;
    private int? _pendingSlot;


    private void BuildCheckpointPanel(HBoxContainer toolbar)
    {
        _checkpoints = new Button { Text = "存读档", Disabled = true, Visible = false };
        toolbar.AddChild(_checkpoints);
        _checkpointPanel = new AcceptDialog { Name = "BetaGallery", Title = "等待点存档", OkButtonText = "关闭",
            Exclusive = true, Transient = true };
        AddChild(_checkpointPanel);
        var controls = new VBoxContainer();
        _gallerySurface = new PanelContainer();
        _checkpointPanel.AddChild(_gallerySurface);
        _gallerySurface.AddChild(controls);
        controls.AddThemeConstantOverride("separation", 10);
        _galleryTitle = new Label { Text = "手动存档 · 01" };
        controls.AddChild(_galleryTitle);
        var grid = new GridContainer { Columns = 10 };
        grid.AddThemeConstantOverride("h_separation", 6);
        grid.AddThemeConstantOverride("v_separation", 6);
        controls.AddChild(grid);
        _checkpointSlot = new SpinBox { Name = "BetaSlot", MinValue = 0, MaxValue = int.MaxValue, Step = 1, Value = 1 };
        for (int index = 0; index < _manualSlots.Length; index++)
        {
            int slot = index;
            var tile = new Button { Name = $"BetaSlot{slot:00}", Text = $"{slot:00}", AccessibilityName = $"手动槽 {slot:00}",
                CustomMinimumSize = new Vector2(57, 31), ToggleMode = true, ButtonPressed = slot == 1 };
            tile.Pressed += () => {
                _checkpointSlot.Value = slot;
                tile.SetPressedNoSignal(true);
            };
            _manualSlots[index] = tile;
            grid.AddChild(tile);
        }
        _checkpointSlot.ValueChanged += value => {
            _galleryTitle.Text = $"手动存档 · {value:00}";
            for (int i = 0; i < _manualSlots.Length; ++i) _manualSlots[i].SetPressedNoSignal(i == (int)value);
        };
        var legacy = new HBoxContainer();
        controls.AddChild(legacy);
        legacy.AddChild(new Label { Text = "手动槽编号（兼容 99 以上旧档）" });
        legacy.AddChild(_checkpointSlot);
        _checkpointPanel.WindowInput += e => {
            if (e is InputEventMouseButton { ButtonIndex: MouseButton.Right, Pressed: true } || IsReadingPanelCancel(e))
                _checkpointPanel.Hide();
        };
        _checkpointPanel.VisibilityChanged += () => {
            if (_scroll is not { Visible: true } ui || _closing || !IsInsideTree()) return;
            ui.CancelGesture();
            if (!_checkpointPanel.Visible) ui.GrabFocus();
        };
        var actions = new HBoxContainer();
        controls.AddChild(actions);
        _saveCheckpoint = AddCheckpointAction(actions, "保存到手动槽", false, false);
        _readCheckpoint = AddCheckpointAction(actions, "读取手动槽", true, false);
        _readAutomatic = AddCheckpointAction(actions, "读回滚动档", true, true);
        _checkpointStatus = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart,
            CustomMinimumSize = new Vector2(586, 46) };
        controls.AddChild(_checkpointStatus);
        _checkpoints.Pressed += () => _checkpointPanel.PopupCentered();
    }

    private void TintGallery(Color ink, Color muted, Color panel, Color accent, Color border, int radius)
    {
        if (_galleryAccent == accent) return;
        _galleryAccent = accent;
        var surface = Surface(new Color(panel, 1), 14, 12);
        surface.SetCornerRadiusAll(radius);
        _gallerySurface.AddThemeStyleboxOverride("panel", surface);
        _galleryTitle.AddThemeColorOverride("font_color", ink);
        _checkpointStatus.AddThemeColorOverride("font_color", muted);
        var choice = Surface(new Color(accent, .12f), 8, 3);
        choice.SetCornerRadiusAll(radius);
        choice.SetBorderWidthAll(1);
        choice.BorderColor = border;
        var current = Surface(new Color(accent, .62f), 8, 3);
        current.SetCornerRadiusAll(radius);
        foreach (var tile in _manualSlots)
        {
            tile.AddThemeStyleboxOverride("normal", choice);
            tile.AddThemeStyleboxOverride("pressed", current);
            tile.AddThemeColorOverride("font_color", ink);
        }
    }

    private Button AddCheckpointAction(HBoxContainer parent, string text, bool load, bool automatic)
    {
        var button = new Button { Text = text, Disabled = true };
        parent.AddChild(button);
        button.Pressed += () =>
        {
            if (_checkpointAction is not null || _shown is not { } frame || button.Disabled || !_checkpointPanel.Visible) return;
            _checkpointReading = load;
            foreach (var tile in _manualSlots) tile.Disabled = true;
            _pendingSlot = automatic ? null : (int)_checkpointSlot.Value;
            if (load) _scroll?.PlayBetaEffect("clear");
            _checkpointStatus.Text = load ? "正在读取…" : "正在保存…";
            _checkpointAction = EmueraThread.instance.NextRequestCheckpoint(
                frame, _pendingSlot, load);
        };
        return button;
    }

    private void RenderCheckpointPanel()
    {
        if (_checkpoints is null) return;
        if (_checkpointAction is { IsCompleted: true } action)
        {
            bool success = action.IsCompletedSuccessfully && action.Result;
            if (success && _pendingSlot is >= 0 and < 100)
            {
                int slot = _pendingSlot.Value;
                _manualSlots[slot].Text = $"{slot:00} ✓";
                _manualSlots[slot].TooltipText = "本次已成功存取";
            }
            _checkpointStatus.Text = success
                ? (_checkpointReading ? "已恢复到存档等待点。" : "已保存。")
                : (_checkpointReading ? "未读取：当前等待已变化，或档案缺失、不兼容或损坏。现有档案未覆盖。"
                    : "未保存：当前等待不可保存，或档案无法写入。");
            _checkpointAction = null;
            foreach (var tile in _manualSlots) tile.Disabled = false;
        }
        _checkpoints.Visible = _surfaceMode != SurfaceMode.FullNative && EmueraThread.instance.NextHasCheckpointProfile;
        bool usable = _checkpoints.Visible && !_transitioning && !_closing && _presentationFailure is null &&
            _shown is { RequestId: >= 0, Ended: false } && _playerCanSubmit;
        _checkpoints.Disabled = !usable;
        _checkpointSlot.Editable = _checkpointAction is null;
        _saveCheckpoint.Disabled = _readCheckpoint.Disabled = _readAutomatic.Disabled =
            !usable || _checkpointAction is not null;
    }
}
