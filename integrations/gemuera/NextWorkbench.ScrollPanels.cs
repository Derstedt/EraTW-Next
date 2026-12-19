#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Panel _profile = null!, _report = null!, _actorMenu = null!;
        private RegionPerson? _inspected;
        private Label _actorMenuName = null!, _monogram = null!;
        internal bool BetaProfileVisible => _profile.IsVisibleInTree();
        internal bool BetaLayerVisible => _veil.IsVisibleInTree();
        private Label _profileName = null!, _reportTitle = null!, _emotion = null!;
        private TextureRect _profileArt = null!;
        private RichTextLabel _profileText = null!, _reportText = null!;
        private readonly ColorRect[] _profileBars = new ColorRect[4];
        private readonly Label[] _metrics = new Label[4];
        private const string ScrollPrefs = "user://next-scroll.cfg";

        private void LoadScrollPreferences()
        {
            using var prefs = new ConfigFile();
            if (prefs.Load(ScrollPrefs) == Error.Ok)
            {
                string id = prefs.GetValue("appearance", "theme", "").AsString();
                _themeIndex = Math.Max(0, Array.FindIndex(BetaThemes, entry => entry.Id == id));
                _type = Math.Clamp(prefs.GetValue("appearance", "size", 21).AsInt32(), 16, 42);
                _rate = Math.Clamp(prefs.GetValue("appearance", "rate", 36).AsInt32(), 0, 90);
                _still = prefs.GetValue("appearance", "still", _still).AsBool();
            }
            (_locale, _night) = (BetaThemes[_themeIndex].Locale, BetaThemes[_themeIndex].Night);
        }

        private void ApplyScrollPreferences(int index)
        {
            _themeIndex = index;
            var theme = BetaThemes[index];
            (_locale, _night) = (theme.Locale, theme.Night);
            Refresh();
            using var prefs = new ConfigFile();
            prefs.SetValue("appearance", "theme", theme.Id);
            prefs.SetValue("appearance", "size", _type);
            prefs.SetValue("appearance", "rate", _rate);
            prefs.SetValue("appearance", "still", _still);
            if (prefs.Save(ScrollPrefs) != Error.Ok) ShowBetaMessage("外观仅在本次游戏生效，未能保存偏好。");
        }

        private RichTextLabel ScrollBody(Control parent, float x, float y, float w, float h)
        {
            var body = At(parent, new RichTextLabel { BbcodeEnabled = false, SelectionEnabled = true,
                ScrollActive = true, MouseForcePassScrollEvents = false, AutowrapMode = TextServer.AutowrapMode.WordSmart }, x, y, w, h);
            body.AddThemeStyleboxOverride("normal", new StyleBoxEmpty());
            body.AddThemeFontOverride("normal_font", _sans);
            body.AddThemeFontSizeOverride("normal_font_size", 16);
            body.AddThemeConstantOverride("line_separation", 6);
            return body;
        }

        private void BuildBetaPanels()
        {
            _settings = CreateChrome(_veil, 490, 230, 940, 620, out _);
            _settings.Name = "BetaSettings";
            AddLabel(_settings, "阅读与外观", 32, 22, 330, 42, 26, _inkLabels);
            KeyButton(_settings, "关闭", 818, 20, 90, 42, CloseOverlay);
            AddRule(_settings, 32, 82, 876);
            for (int i = 0; i < BetaThemes.Length; i++)
            {
                int index = i;
                var key = KeyButton(_settings, BetaThemes[i].Name, 32 + i * 222, 106, 210, 48,
                    () => ApplyScrollPreferences(index), 20);
                key.Name = BetaThemes[i].Id;
            }
            KeyButton(_settings, "－", 32, 194, 55, 44, () => ChangeSize(-1));
            _size = KeyButton(_settings, "字号", 92, 194, 160, 44, () => ChangeSize(21 - _type));
            KeyButton(_settings, "＋", 257, 194, 55, 44, () => ChangeSize(1));
            _motion = KeyButton(_settings, "减少动态", 340, 194, 185, 44, () => {
                _still = !_still; ApplyScrollPreferences(_themeIndex);
            });
            _speed = KeyButton(_settings, "速度", 537, 194, 185, 44, () => {
                _rate = _rate switch { 18 => 36, 36 => 72, 72 => 0, _ => 18 };
                if (_rate == 0) RevealPassage();
                ApplyScrollPreferences(_themeIndex);
            });
            KeyButton(_settings, "还原阅读设置", 734, 194, 174, 44, () => {
                _type = 21; _rate = 36; _still = _owner.ReduceMotion; ApplyScrollPreferences(0);
            });
            AddRule(_settings, 32, 265, 876);
            AddLabel(_settings, "临时演出 · 预览只改变舞台画面", 32, 284, 600, 32, 19, _accentLabels);
            string[] effects = ["gloom_filter", "vignette_pulse", "blood_splash", "screen_shake", "clear"];
            string[] titles = ["阴沉", "心跳", "冲击", "震屏", "清空演出"];
            for (int i = 0; i < effects.Length; ++i)
            {
                string effect = effects[i];
                var key = KeyButton(_settings, titles[i], 32 + i * 177, 334, 166, 46, () => PlayBetaEffect(effect));
                key.Name = effect;
            }
            AddRule(_settings, 32, 412, 876);
            KeyButton(_settings, "Mod 外观", 32, 446, 180, 48, () => OpenReport("Mod 外观 · 差异预览", BetaModPreview()));
            _checkpointSettings = KeyButton(_settings, "存读档", 230, 446, 180, 48, OpenGallery);
            KeyButton(_settings, "兼容模式  ·  原生全视图", 436, 446, 267, 48, () => {
                CloseOverlay(); _owner.SetSurfaceMode(SurfaceMode.FullNative, true); _owner.SyncScrollView();
            });
            AddLabel(_settings, "Tab 展开意图　·　右键或 Esc 收起浮层　·　自动只滚动正文，不代替确认", 32, 539, 876, 38, 17, _mutedLabels, true);

            _report = CreateChrome(_veil, 535, 215, 850, 650, out _);
            _report.Name = "BetaReport";
            _reportTitle = AddLabel(_report, "", 30, 18, 650, 46, 23, _inkLabels);
            KeyButton(_report, "关闭", 730, 18, 94, 42, CloseOverlay);
            AddRule(_report, 30, 76, 790);
            _reportText = ScrollBody(_report, 30, 98, 790, 524);

            _actorMenu = CreateChrome(_veil, 224, 92, 238, 108, out _);
            _actorMenuName = AddLabel(_actorMenu, "", 12, 8, 148, 38, 19, _inkLabels);
            KeyButton(_actorMenu, "关闭", 164, 8, 62, 38, CloseOverlay);
            KeyButton(_actorMenu, "镜头聚焦", 12, 54, 103, 40, () => {
                CloseOverlay();
                if (_inspected is not null) FocusActor(_inspected);
            });
            KeyButton(_actorMenu, "查看档案", 123, 54, 103, 40, () => OpenProfile(_inspected));

            _profile = CreateChrome(_veil, 640, 330, 640, 420, out _);
            _profile.Name = "BetaProfile";
            _profileArt = At(_profile, new TextureRect { ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered, MouseFilter = MouseFilterEnum.Ignore }, 14, 14, 200, 348);
            _monogram = AddLabel(_profile, "", 14, 14, 200, 348, 62, _accentLabels, false, HorizontalAlignment.Center);
            _emotion = AddLabel(_profile, "", 14, 366, 200, 40, 16, _mutedLabels, true, HorizontalAlignment.Center);
            _profileName = AddLabel(_profile, "", 232, 14, 286, 40, 22, _inkLabels);
            KeyButton(_profile, "关闭", 544, 14, 82, 36, CloseOverlay);
            for (int i = 0; i < 4; ++i)
            {
                _metrics[i] = AddLabel(_profile, "", 232, 66 + 43 * i, 380, 25, 16, _inkLabels, true);
                _profileBars[i] = Meter(_profile, 232, 93 + 43 * i, 380);
            }
            _profileText = ScrollBody(_profile, 232, 253, 390, 153);
        }

        private void TintProfile()
        {
            var p = CurrentLook;
            for (int i = 0; i < _profileBars.Length; ++i)
                _profileBars[i].Color = i % 2 == 0 ? p.AccentBar : p.AccentText;
            _vitalBars[0].Color = p.AccentBar;
            _vitalBars[1].Color = p.AccentText;
        }

        private void OpenSettings()
        {
            ShowLayer(_settings);
            _checkpointSettings.Disabled = !EmueraThread.instance.NextHasCheckpointProfile;
            _size.GrabFocus();
        }

        private void OpenGallery()
        {
            if (!EmueraThread.instance.NextHasCheckpointProfile) return;
            CloseOverlay();
            CancelBetaAdvice();
            _owner._checkpointPanel.PopupCentered();
        }

        private void OpenReport(string title, string text)
        {
            _reportTitle.Text = title;
            _reportText.Text = text;
            _reportText.ScrollToLine(0);
            ShowLayer(_report);
        }

        private void OpenActorMenu(RegionPerson actor)
        {
            _inspected = actor;
            _actorMenuName.Text = actor.Name ?? "在场人物";
            ShowLayer(_actorMenu);
        }

        private void OpenProfile(RegionPerson? actor, bool player = false)
        {
            bool target = !player && actor is { IsTarget: true };
            var person = player ? _frame.Region!.People.FirstOrDefault(p => p.Index == NativeStatus.ReadNumber(_frame, "master")) : actor;
            var layer = _cast.FirstOrDefault(pair => pair.Value == person).Key;
            _profileArt.Texture = layer?.Texture;
            _emotion.Text = layer == Lead ? _owner.MediaPortraitLabel : layer is not null ? "在场" : "暂无立绘";
            _profileName.Text = player ? ReadCharacterText(_frame, "masterCallName") ?? "玩家" : actor?.Name ?? "在场人物";
            _monogram.Text = layer is null && _profileName.Text.Length != 0
                ? System.Globalization.StringInfo.GetNextTextElement(_profileName.Text) : "";
            var relation = person is null || player ? null : ProjectObservedRelationships(person);
            long? Vital(int slot, string key)
            {
                if (player) return NativeStatus.ReadNumber(_frame, key);
                if (actor is null) return null;
                var field = actor.Fields.FirstOrDefault(f => f.Variable == "BASE" && f.Unit == "native-base-unit" &&
                    f.Indices.Length == 2 && f.Indices[0] == actor.Index && f.Indices[1] == slot && f.Unknown is null);
                return long.TryParse(field?.Value?.ToString(), out long value) ? value : null;
            }
            void Metric(int i, string name, long? value, long? max = null)
            {
                _metrics[i].Text = $"{name}　{value?.ToString() ?? "—"}" + (max is > 0 ? $" / {max}" : "");
                // Do not invent a maximum or a fraction for unbounded relationship values.
                _profileBars[i].Size = new Vector2(value.HasValue && max is > 0
                    ? 380 * Math.Clamp((float)value.Value / max.Value, 0, 1) : 0, 4);
            }
            Metric(0, "体力", Vital(0, "health"), player ? NativeStatus.ReadNumber(_frame, "healthMax") : null);
            Metric(1, "气力", Vital(1, "spirit"), player ? NativeStatus.ReadNumber(_frame, "spiritMax") : null);
            Metric(2, "好感", relation?.Affection);
            Metric(3, "信赖", relation?.Trust);
            _profileText.Text = player ? _owner._playerInfo.Overview.Text + "\n" + _playerState + "\n" + _interaction :
                actor is null ? "当前没有可确认的在场角色。" : target ? _owner._targetInfo.Overview.Text + "\n" + _interaction : "同场人物 · 镜头焦点不会改变当前游戏对象。";
            _profileText.ScrollToLine(0);
            ShowLayer(_profile);
        }
    }
}
