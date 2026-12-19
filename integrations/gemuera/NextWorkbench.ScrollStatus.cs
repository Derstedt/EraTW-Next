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

        private Control _playerStrip = null!;
        private Label _weather = null!, _playerState = null!, _interaction = null!;
        private readonly Label[] _vitalText = new Label[4];
        private readonly ColorRect[] _vitalBars = new ColorRect[4];
        private static readonly string[] VitalKeys = ["health", "spirit", "energy", "tsp"];
        private static readonly string[] VitalNames = ["体力", "气力", "精力", "TSP"];
        private static readonly string[] WeatherNames = ["晴天", "晴朗", "多云", "阴天", "雨", "大雨", "雾雨", "雾",
            "雪", "暴雪", "细雪", "雾雪", "雨雪交加", "冰雹", "豪雨", "冰雹", "太阳雨", "疏雨", "风雨", "晴岚", "川雾", "无风", "梅雨"];

        private void BuildLocationCard()
        {
            _locPanel = CreateChrome(this, 20, 18, 508, 132, out _locDeco, false);
            _locPanel.Name = "LocationHud";
            _locBar = At(_locPanel, new ColorRect { MouseFilter = MouseFilterEnum.Ignore }, 0, 0, 4, 132);
            _locNameLabel = AddLabel(_locPanel, "", 20, 7, 180, 34, 26, _inkLabels);
            _locTagLabel = AddLabel(_locPanel, "", 21, 41, 186, 24, 18, _mutedLabels);
            AddRule(_locPanel, 211, 14, 1, 46);
            _weather = AddLabel(_locPanel, "", 219, 8, 142, 31, 21, _inkLabels, align: HorizontalAlignment.Center);
            _playerState = AddLabel(_locPanel, "", 218, 40, 146, 25, 18, _accentLabels, align: HorizontalAlignment.Center);
            AddRule(_locPanel, 369, 14, 1, 46);
            _clock = AddLabel(_locPanel, "", 375, 5, 120, 36, 28, _accentLabels, true, HorizontalAlignment.Center);
            _day = AddLabel(_locPanel, "", 373, 40, 126, 25, 18, _inkLabels, align: HorizontalAlignment.Center);
            _playerStrip = At(_locPanel, new Control { MouseFilter = MouseFilterEnum.Ignore }, 20, 71, 468, 61);
            AddRule(_playerStrip, 0, 0, 468);
            Color[] colors = [new("#358168"), new("#487cb3"), new("#b97827"), new("#8a67ae")];
            for (int i = 0; i < VitalKeys.Length; i++)
            {
                float x = i * 120;
                _vitalText[i] = AddLabel(_playerStrip, "", x, 6, 108, 27, 19, _inkLabels);
                var track = At(_playerStrip, new ColorRect { Color = new Color(0.36f,0.32f,0.29f,.22f),
                    MouseFilter = MouseFilterEnum.Ignore }, x, 36, 108, 5);
                _vitalBars[i] = At(track, new ColorRect { Color = colors[i], MouseFilter = MouseFilterEnum.Ignore }, 0, 0, 0, 5);
            }
            _interaction = AddLabel(_locPanel, "", 20, 114, 468, 30, 19, _accentLabels);
            _interaction.MouseFilter = MouseFilterEnum.Stop;
            _locNameLabel.MouseFilter = MouseFilterEnum.Pass;
        }

        private void SetLocationCard(NativeFrame frame, string location, bool title)
        {
            long? Get(string key) => NativeStatus.ReadNumber(frame, key);
            var place = frame.Region?.Current;
            bool inWorld = !title && place?.Room is not null && frame.World?.CharacterCount > 0;
            _locNameLabel.Text = _locNameLabel.TooltipText = location;
            _locTagLabel.Text = title ? "标题" : "开局准备";
            _clock.Text = inWorld && place?.Time is long ticks ? $"{ticks / 60 % 24:00}:{ticks % 60:00}" : "—";
            string season = Get("season") switch { 1 => "春", 2 => "夏", 3 => "秋", 4 => "冬", _ => "" };
            _day.Text = inWorld && place?.Day is long d ? $"{season}  第 {d} 日" : "";
            _playerStrip.Visible = inWorld;
            _weather.Text = _playerState.Text = _interaction.Text = "";
            if (inWorld)
            {
                var sky = Get("weather");
                _weather.Text = Get("weatherEvent") switch {
                    9 => "台风", 10 => "暴风雪", 11 => "钻石尘", 12 => "黄沙", 13 => "烈日", 14 => "极光",
                    > 0 => "异常天气", _ => sky is long n && n < WeatherNames.Length ? WeatherNames[(int)n] : "—"
                };
                if (Get("mealAt") is long meal && Get("elapsed") is long elapsed)
                    _playerState.Text = (meal - elapsed) switch { > 270 => "饱腹", > 180 => "八分饱", > 0 => "普通", _ => "可进食" };
                if (Get("timeStopped") > 0) _playerState.Text += "  ·  时停";
                var who = ReadCharacterText(frame, "masterCallName") ?? "玩家";
                _locTagLabel.Text = Get("alcohol") is long alcohol && alcohol > 0 ? $"{who}  ·  酒气 {alcohol}" : who;
                for (int i = 0; i < VitalKeys.Length; i++)
                {
                    var value = Get(VitalKeys[i]); var limit = Get(VitalKeys[i] + "Max");
                    _vitalText[i].Text = $"{VitalNames[i]}  {value?.ToString() ?? "—"}";
                    var fill = _vitalBars[i];
                    fill.GetParent<Control>().Visible = value.HasValue && limit is > 0;
                    if (value is long v && limit is > 0)
                        fill.Size = new Vector2(108 * System.Math.Clamp((float)v / limit.Value, 0f, 1f), 5);
                }
                var states = new System.Collections.Generic.List<string>();
                if (Get("masterBound") > 0) states.Add("玩家受限");
                if (Get("masterConfined") > 0) states.Add("玩家禁足");
                var actor = frame.Region!.People.FirstOrDefault(p => p.IsTarget && p.Index != Get("master"));
                if (actor is not null)
                {
                    string name = actor.Name ?? "对方";
                    if (Get("targetBound") > 0) states.Add(name + "受限");
                    if (Get("targetConfined") > 0) states.Add(name + "禁足");
                    if (Get("held") > 0) states.Add(name + "抱住了你");
                    if (Get("forced") > 0 || Get("masterMode") == 2 && Get("controlMode") == 3)
                        states.Add($"{name}主导 · 玩家行动受限");
                    else if (Get("counter") > 0) states.Add($"你与{name} · 互动中");
                    if (Get("targetFollow") > 0) states.Add(name + "同行");
                }
                _interaction.Text = string.Join("   ·   ", states);
            }
            _interaction.Visible = _interaction.Text.Length > 0;
            _interaction.TooltipText = _interaction.Text;
            var size = new Vector2(508, !inWorld ? 74 : _interaction.Visible ? 154 : 126);
            _locPanel.Size = _locDeco.Size = size;
            _locBar.Size = new Vector2(4, size.Y);
        }

        internal object HudSnapshot() => new {
            location = _locNameLabel.Text, weather = _weather.Text, clock = _clock.Text, day = _day.Text,
            values = _vitalText.Select(label => label.Text).ToArray(), interaction = _interaction.Text,
            opacity = (_locPanel.GetThemeStylebox("panel") as StyleBoxFlat)?.BgColor.A,
            clear = !_left.Visible || !_locPanel.GetGlobalRect().Intersects(_left.GetGlobalRect())
        };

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
                : location?.Room is not null ? $"在场 {frame.Region!.People.Length} 人"
                : "东方绘卷";
            _statusSummary.TooltipText = _statusSummary.Text;
        }

        private void TintStatusTools()
        {
            if (_statusBar is null) return;
            var p = CurrentLook;
            _locPanel.AddThemeStyleboxOverride("panel", Box(new Color(p.ChromeBg, .70f * _alpha),
                p.ChromeBorder, 1, 7, 0, 0, p.ChromeShadow, 8));
            _locDeco.QueueRedraw();
            _statusBar.AddThemeStyleboxOverride("panel", Box(ScaleAlpha(p.ChromeBg), p.ChromeBorder, 1, 6, 0, 0, p.ChromeShadow, 10));
            _statusBar.GetChild<Control>(0).QueueRedraw();
            _notice.AddThemeStyleboxOverride("panel", Box(ScaleAlpha(p.ChromeBg), p.ChromeBorder, 1, 6, 0, 0, p.ChromeShadow, 10));
            _notice.GetChild<Control>(0).QueueRedraw();
            _noticeBody.AddThemeColorOverride("default_color", p.Ink);
            _noticeBody.AddThemeFontSizeOverride("normal_font_size", System.Math.Clamp(_type - 4, 16, 32));
        }
    }
}
