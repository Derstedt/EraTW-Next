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

    private void BuildCheckpointPanel(HBoxContainer toolbar)
    {
        _checkpoints = new Button { Text = "存读档", Disabled = true, Visible = false };
        toolbar.AddChild(_checkpoints);
        _checkpointPanel = new AcceptDialog { Title = "等待点存档", OkButtonText = "关闭" };
        AddChild(_checkpointPanel);
        var controls = new VBoxContainer();
        _checkpointPanel.AddChild(controls);
        controls.AddChild(new Label { Text = "手动槽编号" });
        _checkpointSlot = new SpinBox { MinValue = 1, MaxValue = int.MaxValue, Step = 1, Value = 1 };
        controls.AddChild(_checkpointSlot);
        var actions = new HBoxContainer();
        controls.AddChild(actions);
        _saveCheckpoint = AddCheckpointAction(actions, "保存到手动槽", false, false);
        _readCheckpoint = AddCheckpointAction(actions, "读取手动槽", true, false);
        _readAutomatic = AddCheckpointAction(actions, "读回滚动档", true, true);
        _checkpointStatus = new Label();
        controls.AddChild(_checkpointStatus);
        _checkpoints.Pressed += () => _checkpointPanel.PopupCentered();
    }

    private Button AddCheckpointAction(HBoxContainer parent, string text, bool load, bool automatic)
    {
        var button = new Button { Text = text, Disabled = true };
        parent.AddChild(button);
        button.Pressed += () =>
        {
            if (_checkpointAction is not null || _shown is not { } frame) return;
            _checkpointReading = load;
            _checkpointStatus.Text = load ? "正在读取…" : "正在保存…";
            _checkpointAction = EmueraThread.instance.NextRequestCheckpoint(
                frame, automatic ? null : (int)_checkpointSlot.Value, load);
        };
        return button;
    }

    private void RenderCheckpointPanel()
    {
        if (_checkpoints is null) return;
        if (_checkpointAction is { IsCompleted: true } action)
        {
            _checkpointStatus.Text = action.IsCompletedSuccessfully && action.Result
                ? (_checkpointReading ? "已恢复到存档等待点。" : "已保存。")
                : (_checkpointReading ? "未读取：当前等待已变化，或档案缺失、不兼容或损坏。现有档案未覆盖。"
                    : "未保存：当前等待不可保存，或档案无法写入。");
            _checkpointAction = null;
        }
        _checkpoints.Visible = _surfaceMode != SurfaceMode.FullNative && EmueraThread.instance.NextHasCheckpointProfile;
        bool usable = _checkpoints.Visible && !_transitioning && !_closing && _presentationFailure is null &&
            _shown is { RequestId: >= 0, Ended: false } && _playerCanSubmit;
        _checkpoints.Disabled = !usable;
        _saveCheckpoint.Disabled = _readCheckpoint.Disabled = _readAutomatic.Disabled =
            !usable || _checkpointAction is not null;
    }
}
