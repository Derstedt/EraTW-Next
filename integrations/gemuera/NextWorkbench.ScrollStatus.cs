#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Panel _notice = null!;
        private RichTextLabel _noticeBody = null!;
        private Button _noticeKey = null!;
        internal bool NoticeVisible => _notice.IsVisibleInTree();
        private Button _agent = null!, _mapKey = null!;
        private Button _playerKey = null!, _actorKey = null!, _audioKey = null!, _saveKey = null!;
        internal bool HasBackdrop => _sky.IsVisibleInTree() && _sky.Texture is not null;

        private Label _clock = null!, _period = null!, _weather = null!, _day = null!;
        private string _playerState = "", _interaction = "";
        private readonly Label[] _vitalText = new Label[3];
        private readonly ColorRect[] _vitalBars = new ColorRect[2];
        private static readonly string[] VitalKeys = ["health", "spirit", "money", "energy", "tsp"];
        private static readonly string[] VitalNames = ["体力", "气力", "金钱", "精力", "TSP"];
        private readonly Queue<string> _changes = new();
        private static readonly string[] WeatherNames = ["晴天", "晴朗", "多云", "阴天", "雨", "大雨", "雾雨", "雾",
            "雪", "暴雪", "细雪", "雾雪", "雨雪交加", "冰雹", "豪雨", "冰雹", "太阳雨", "疏雨", "风雨", "晴岚", "川雾", "无风", "梅雨"];

        private ColorRect Meter(Control parent, float x, float y, float width)
        {
            var track = At(parent, new ColorRect { Color = new Color(1, 1, 1, .13f),
                MouseFilter = MouseFilterEnum.Ignore }, x, y, width, 4);
            var fill = At(track, new ColorRect { MouseFilter = MouseFilterEnum.Ignore }, 0, 0, 0, 4);
            for (int i = 1; i <= 3; i++)
                At(track, new ColorRect { Color = new Color(1, 1, 1, .25f),
                    MouseFilter = MouseFilterEnum.Ignore }, width * i / 4, 0, 1, 4);
            return fill;
        }

        private void BuildLocationCard()
        {
            _locPanel = CreateChrome(this, 16, 16, 360, 42, out _locDeco, false);
            _locPanel.Name = "LocationHud";
            _period = AddLabel(_locPanel, "", 9, 0, 20, 42, 16, _accentLabels, true);
            _clock = AddLabel(_locPanel, "", 30, 0, 53, 42, 16, _inkLabels, true);
            _day = AddLabel(_locPanel, "", 85, 0, 75, 42, 16, _inkLabels, true);
            _weather = AddLabel(_locPanel, "", 164, 0, 56, 42, 16, _mutedLabels, true);
            _mapKey = KeyButton(_locPanel, "", 220, 0, 140, 42, OpenAtlas);
            _mapKey.Name = "BetaMap";
            _mapKey.AccessibilityName = "区域地图";
            _locNameLabel = AddLabel(_mapKey, "", 4, 0, 129, 42, 21, _inkLabels);
            _locNameLabel.AddThemeFontOverride("font", _bold);

            _topPanel = CreateChrome(this, 1316, 16, 588, 42, out _topDeco, false);
            _topPanel.Name = "VitalsHud";
            for (int i = 0; i < 3; ++i)
            {
                float x = 12 + i * 128;
                _vitalText[i] = AddLabel(_topPanel, "", x, 1, 116, 32, 16, _inkLabels, true);
                if (i < 2) _vitalBars[i] = Meter(_topPanel, x, 33, 112);
            }
            Button Icon(int index, string symbol, string label, Action action)
            {
                var key = KeyButton(_topPanel, symbol, 400 + 46 * index, 2, 42, 38, action, 22);
                key.AccessibilityName = label;
                key.TooltipText = label;
                return key;
            }
            Icon(0, "≡", "日志", () => OpenReport("数据变动日志", ChangeReport())).Name = "BetaLog";
            _saveKey = Icon(1, "▤", "存读档", OpenGallery);
            _saveKey.Name = "BetaSave";
            _agent = Icon(2, "✧", "Agent 建议", () => {
                ToggleIntent(false);
                if (!BetaBlocked) RequestBetaAdvice();
            });
            _agent.Name = "BetaAdvice";
            Icon(3, "⚙", "设置", OpenSettings).Name = "BetaSettingsKey";
        }

        private static long? ReadMetric(NativeFrame frame, string key)
        {
            // Watch profiles may name the same native MONEY:0 cell differently.
            if (key == "money" && frame.World is { } world)
            {
                var balance = world.Values.FirstOrDefault(v => v.Available && v.Variable == "MONEY" && v.Indices is [0]);
                if (balance is not null && long.TryParse(balance.Value?.ToString(), out long value)) return value;
            }
            return NativeStatus.ReadNumber(frame, key);
        }

        private void RecordChanges(NativeFrame? before, NativeFrame after)
        {
            if (before is null || before.SessionId != after.SessionId || before.LoadEpoch != after.LoadEpoch ||
                before.ContentEpoch != after.ContentEpoch)
            {
                _changes.Clear();
                return;
            }
            var values = new List<string>();
            for (int i = 0; i < VitalKeys.Length; i++)
            {
                long? previous = ReadMetric(before, VitalKeys[i]);
                long? current = ReadMetric(after, VitalKeys[i]);
                if (previous.HasValue && current.HasValue && previous != current)
                    values.Add($"{VitalNames[i]} {previous} → {current}");
            }
            if (values.Count == 0) return;
            if (_changes.Count == 100) _changes.Dequeue();
            var pos = after.Region?.Current;
            string at = pos?.Time is long t ? $"第 {pos.Day} 日　{t / 60 % 24:00}:{t % 60:00}" : "";
            _changes.Enqueue($"{at}　{pos?.Name}\n{string.Join("　", values)}");
        }

        private string ChangeReport() => (_changes.Count == 0 ? "当前尚无数值变化。" :
            string.Join("\n\n", _changes.Reverse())) + (_noticeBody.Text.Length > 0 ? "\n\n本次消息\n" + _noticeBody.Text : "");

        private void SetLocationCard(NativeFrame frame, string location, bool title)
        {
            long? Get(string key) => NativeStatus.ReadNumber(frame, key);
            var place = frame.Region?.Current;
            bool inWorld = !title && place?.Room is not null && frame.World?.CharacterCount > 0;
            _locNameLabel.Text = _locNameLabel.TooltipText = location;
            _mapKey.TooltipText = "区域地图 · " + location;
            float length = Math.Clamp(_bold.GetStringSize(location, HorizontalAlignment.Left, -1, 19).X + 24, 86, 140);
            _mapKey.Size = new Vector2(length, 42);
            _locNameLabel.Size = new Vector2(length - 10, 42);
            _locPanel.Size = _locDeco.Size = new Vector2(220 + length, 42);
            _period.Text = inWorld && place?.Time is long time ? time % 1440 is >= 360 and < 1140 ? "☀" : "☾" : "";
            _clock.Text = inWorld && place?.Time is long ticks ? $"{ticks / 60 % 24:00}:{ticks % 60:00}" : "—";
            string season = Get("season") switch { 1 => "春", 2 => "夏", 3 => "秋", 4 => "冬", _ => "" };
            _day.Text = inWorld && place?.Day is long d ? $"{season} 第{d}日" : "";
            _weather.Text = _playerState = _interaction = "";
            foreach (var key in _vitalText) { key.Visible = inWorld; key.Text = ""; }
            foreach (var bar in _vitalBars) bar.GetParent<Control>().Visible = inWorld;
            if (inWorld)
            {
                var sky = Get("weather");
                _weather.Text = Get("weatherEvent") switch {
                    9 => "台风", 10 => "暴风雪", 11 => "钻石尘", 12 => "黄沙", 13 => "烈日", 14 => "极光",
                    > 0 => "异常天气", _ => sky is long n && n >= 0 && n < WeatherNames.Length ? WeatherNames[(int)n] : "—"
                };
                if (Get("mealAt") is long meal && Get("elapsed") is long elapsed)
                    _playerState = (meal - elapsed) switch { > 270 => "饱腹", > 180 => "八分饱", > 0 => "普通", _ => "可进食" };
                if (Get("timeStopped") > 0) _playerState += "  ·  时停";
                if (Get("alcohol") is long alcohol && alcohol > 0) _playerState += $" · 酒气 {alcohol}";
                for (int i = 0; i < _vitalText.Length; i++)
                {
                    long? value = ReadMetric(frame, VitalKeys[i]);
                    _vitalText[i].Text = $"{VitalNames[i]}  {value?.ToString() ?? "—"}";
                    if (i >= _vitalBars.Length) continue;
                    var limit = Get(VitalKeys[i] + "Max");
                    var fill = _vitalBars[i];
                    fill.GetParent<Control>().Visible = value.HasValue && limit is > 0;
                    if (value is long v && limit is > 0)
                        fill.Size = new Vector2(112 * Math.Clamp((float)v / limit.Value, 0f, 1f), 4);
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
                _interaction = string.Join("   ·   ", states);
            }
        }

        internal object HudSnapshot() => new {
            location = _locNameLabel.Text, weather = _weather.Text, clock = _clock.Text, day = _day.Text,
            values = _vitalText.Select(label => label.Text).ToArray(), interaction = _interaction,
            opacity = (_locPanel.GetThemeStylebox("panel") as StyleBoxFlat)?.BgColor.A,
            clear = !_left.Visible || !_locPanel.GetGlobalRect().Intersects(_left.GetGlobalRect())
        };

        private void BuildStatusTools()
        {
            _playerKey = KeyButton(this, "玩家", 211, 1024, 66, 36, () => OpenProfile(null, true));
            _actorKey = KeyButton(this, "人物", 281, 1024, 66, 36, () => OpenProfile(_focusPerson ?? _frame.Region!.People.FirstOrDefault(p => p.Index != NativeStatus.ReadNumber(_frame, "master"))));
            _noticeKey = KeyButton(this, "消息", 351, 1024, 66, 36, () => {
                _notice.Visible = !_notice.Visible;
                CancelGesture(); GrabFocus();
            });
            _allActions = KeyButton(this, "全部行动", 421, 1024, 104, 36, () => OpenList(false));
            _allActions.Name = "BetaAllActions";
            var art = _owner.FindChild("MediaOpen", true, false) as Button;
            if (_owner._mediaPanel is { } media)
                media.VisibilityChanged += () => {
                    if (!IsVisibleInTree() || _owner._closing) return;
                    CancelGesture();
                    if (!media.Visible) GrabFocus();
                };
            KeyButton(this, "美术", 529, 1024, 66, 36, () => {
                ToggleIntent(false); CancelBetaAdvice(); art?.EmitSignal(BaseButton.SignalName.Pressed);
            }).Visible = art is not null;
            _audioKey = KeyButton(this, "语音", 1642, 750, 67, 36, () => {
                if (ReadGameMute() is not { } muted || !_owner.TrySetGameMute(!muted)) return;
                _audioKey.AccessibilityName = muted ? "静音" : "开声";
                _audioKey.TooltipText = muted ? "声音已开启" : "声音已关闭";
                ShowBetaMessage(_audioKey.TooltipText);
            });
            _notice = CreateChrome(this, 570, 150, 780, 240, out var rim);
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
            _audioKey.AccessibilityName = ReadGameMute() == true ? "开声" : "静音";
            _audioKey.TooltipText = ReadGameMute() == true ? "声音已关闭" : "声音已开启";
        }
    }
}
