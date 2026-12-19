#nullable enable
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Panel _statusBar = null!;
        private Label _statusSummary = null!;
        private Button _playerKey = null!, _actorKey = null!, _audioKey = null!, _saveKey = null!;
        internal bool HasBackdrop => _sky.IsVisibleInTree() && _sky.Texture is not null;

        private void BuildStatusTools()
        {
            // Share the existing workbench dialogs, controls and their focus scopes.
            _statusBar = CreateChrome(this, 728, 24, 400, 76, out _, false);
            MoveChild(_statusBar, _veil.GetIndex());
            _playerKey = KeyButton(_statusBar, "玩家", 8, 8, 70, 36,
                () => _owner._playerInfo.Button.EmitSignal(BaseButton.SignalName.Pressed), 17);
            _actorKey = KeyButton(_statusBar, "人物", 83, 8, 70, 36,
                () => _owner._targetInfo.Button.EmitSignal(BaseButton.SignalName.Pressed), 17);
            _saveKey = KeyButton(_statusBar, "存读档", 158, 8, 86, 36, () => {
                if (!_owner._checkpoints.Disabled) _owner._checkpointPanel.PopupCentered();
            }, 17);
            var art = _owner.FindChild("MediaOpen", true, false) as Button;
            KeyButton(_statusBar, "美术", 249, 8, 68, 36,
                () => art?.EmitSignal(BaseButton.SignalName.Pressed), 17).Visible = art is not null;
            _audioKey = KeyButton(_statusBar, "静音", 322, 8, 70, 36, () => {
                if (ReadGameMute() is not { } muted || !_owner.TrySetGameMute(!muted)) return;
                _audioKey.Text = muted ? "静音" : "开声";
            }, 17);
            _statusSummary = AddLabel(_statusBar, "", 10, 45, 380, 26, 16, _accentLabels,
                align: HorizontalAlignment.Center);
        }

        private void SyncStatusTools(NativeFrame frame)
        {
            _owner.RenderInfo(frame);
            _playerKey.Disabled = !_owner._playerInfo.Button.Visible;
            _actorKey.Disabled = !_owner._targetInfo.Button.Visible;
            _saveKey.Disabled = !EmueraThread.instance.NextHasCheckpointProfile;
            _audioKey.Disabled = ReadGameMute() is null;
            _audioKey.Text = ReadGameMute() == true ? "开声" : "静音";
            var master = NativeStatus.ReadNumber(frame, "master");
            var target = frame.Region?.People.FirstOrDefault(p => p.IsTarget && p.Index != master);
            var relation = target is null ? null : ProjectObservedRelationships(target);
            var location = frame.Region?.Current;
            _statusSummary.Text = target is not null
                ? $"{target.Name}   ·   好感 {relation?.Affection?.ToString() ?? "—"}   ·   信任 {relation?.Trust?.ToString() ?? "—"}"
                : location?.Room is not null ? $"{location.Name}   ·   在场 {frame.Region!.People.Length} 人"
                : "东方绘卷";
            _statusSummary.TooltipText = _statusSummary.Text;
        }

        private void TintStatusTools()
        {
            if (_statusBar is null) return;
            var p = CurrentLook;
            _statusBar.AddThemeStyleboxOverride("panel", Box(ScaleAlpha(p.ChromeBg), p.ChromeBorder, 1, 6, 0, 0, p.ChromeShadow, 10));
            _statusBar.GetChild<Control>(0).QueueRedraw();
        }
    }
}
