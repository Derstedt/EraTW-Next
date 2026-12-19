#nullable enable
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Panel _statusBar = null!, _notice = null!;
        private RichTextLabel _noticeBody = null!;
        private Button _noticeKey = null!;
        internal bool NoticeVisible => _notice.IsVisibleInTree();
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
            _noticeKey = KeyButton(_statusBar, "消息", 8, 46, 70, 26, () => {
                _notice.Visible = !_notice.Visible;
                FocusWait();
            }, 15);
            _notice = CreateChrome(this, 570, 116, 780, 240, out var rim);
            MoveChild(_notice, _veil.GetIndex());
            _notice.MouseForcePassScrollEvents = false;
            var header = At(_notice, new Control { MouseDefaultCursorShape = CursorShape.Move }, 10, 4, 600, 38);
            AddLabel(header, "◆   当前提示与状态", 12, 0, 254, 38, 19, _accentLabels);
            var fold = KeyButton(_notice, "收起", 684, 6, 76, 32, () => { _notice.Hide(); FocusWait(); }, 17);
            var divider = AddRule(_notice, 18, 44, 744);
            var grip = At(_notice, new Control { Name = "NoticeGrip", MouseDefaultCursorShape = CursorShape.Fdiagsize,
                TooltipText = "拖动调整大小" }, 744, 204, 36, 36);
            AddLabel(grip, "◢", 0, 0, 32, 32, 22, _accentLabels, align: HorizontalAlignment.Center);
            _noticeBody = At(_notice, new RichTextLabel {
                BbcodeEnabled = false, SelectionEnabled = true, ScrollActive = true,
                MouseForcePassScrollEvents = false, AutowrapMode = TextServer.AutowrapMode.WordSmart
            }, 24, 60, 812, 130);
            _noticeBody.AddThemeFontOverride("normal_font", _song);
            _noticeBody.AddThemeStyleboxOverride("normal", new StyleBoxEmpty());
            _noticeBody.AddThemeConstantOverride("line_separation", 4);
            void LayoutNotice()
            {
                var size = _notice.Size;
                rim.Size = size;
                rim.QueueRedraw();
                header.Size = new Vector2(size.X - 114, 38);
                fold.Position = new Vector2(size.X - 94, 6);
                divider.Size = new Vector2(size.X - 36, 1);
                _noticeBody.Position = new Vector2(20, 52);
                _noticeBody.Size = size - new Vector2(44, 86);
                grip.Position = size - new Vector2(36, 36);
            }
            BindFloating(_notice, header, grip, new Vector2(410, 156), LayoutNotice);
            LayoutNotice();
            _statusSummary = AddLabel(_statusBar, "", 82, 45, 310, 26, 16, _accentLabels,
                align: HorizontalAlignment.Center);
        }

        private void SyncStatusTools(NativeFrame frame)
        {
            _owner.RenderInfo(frame);
            var status = _owner._scrollNotice;
            _noticeKey.Disabled = string.IsNullOrWhiteSpace(status);
            bool activity = frame.Choices.Any(c => c.Source?.Function == "SHOW_USERCOM");
            _noticeBody.Text = status;
            _notice.Visible = !_noticeKey.Disabled && !activity && frame.FunctionName != "COM400" &&
                (_owner._scrollText.Length == 0 || Menu);
            _noticeBody.ScrollToLine(0);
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
            _notice.AddThemeStyleboxOverride("panel", Box(ScaleAlpha(p.ChromeBg), p.ChromeBorder, 1, 6, 0, 0, p.ChromeShadow, 10));
            _notice.GetChild<Control>(0).QueueRedraw();
            _noticeBody.AddThemeColorOverride("default_color", p.Ink);
            _noticeBody.AddThemeFontSizeOverride("normal_font_size", System.Math.Clamp(_type - 4, 16, 32));
        }
    }
}
