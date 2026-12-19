#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private NextWorkbench _owner = null!;
        private NativeFrame _frame = null!;
        private Panel _settings = null!;
        private Control _veil = null!, _sceneList = null!, _targetList = null!;
        private Button _size = null!, _motion = null!, _speed = null!, _checkpointSettings = null!;
        internal bool Menu { get; private set; }
        private sealed record Option(NativeChoice Choice, string Title, bool Interaction, int Index, string Group);
        private readonly List<Option> _options = [];
        private readonly List<Button> _buttons = [];
        private readonly List<Button> _rows = [];
        private readonly List<Button> _items = [];

        private Button KeyButton(Control parent, string label, float x, float y, float w, float h,
            Action click, int size = 17, List<Button>? group = null)
        {
            var button = AddButton(parent, label, x, y, w, h, () => {
                if (!_owner.ScrollReady() || !parent.IsVisibleInTree() || OutsideDialog ||
                    (_veil.Visible && !_veil.IsAncestorOf(parent))) return;
                click();
            }, size);
            button.AccessibilityName = label;
            button.MouseForcePassScrollEvents = false;
            (group ?? _buttons).Add(button);
            return button;
        }

        internal void Build(NextWorkbench owner, string? folder)
        {
            _owner = owner;
            Size = new Vector2(1920, 1080);
            ClipContents = true;
            MouseForcePassScrollEvents = false;
            FocusMode = FocusModeEnum.All;
            _still = owner.ReduceMotion;
            _bold = new FontVariation { BaseFont = _song, VariationEmbolden = .6f };
            LoadScrollPreferences();
            _betaScene = At(this, new Control { Name = "BetaScene", MouseFilter = MouseFilterEnum.Ignore }, 0, 0, 1920, 1080);
            _sky = MediaLayer(-8, -8, 1936, 1096, true);
            BuildCast();
            BuildEffects();
            BuildLocationCard();
            BuildSides();
            BuildReading();
            BuildStatusTools();
            _veil = At(this, new Control { Name = "BetaVeil", MouseFilter = MouseFilterEnum.Stop,
                MouseForcePassScrollEvents = false, Visible = false }, 0, 0, 1920, 1080);
            _veil.VisibilityChanged += () => {
                CancelGesture();
                if (!_veil.Visible && _profileArt is not null) _profileArt.Texture = null;
                DialogueInput.Editable = _answer.Editable = !_veil.Visible;
                DialogueSend.Disabled = _commandSearch.Disabled = _sendAnswer.Disabled = _returnStory.Disabled = _veil.Visible;
            };
            _veil.GuiInput += e => {
                if (e is not InputEventMouseButton { ButtonIndex: MouseButton.Left, Pressed: true }) return;
                _veil.AcceptEvent();
                CloseOverlay();
            };
            BuildWindow();
            BuildAtlas(folder);
            BuildBetaPanels();
            _message = At(this, new Label { Name = "BetaMessage", MouseFilter = MouseFilterEnum.Ignore,
                Visible = false, AutowrapMode = TextServer.AutowrapMode.WordSmart,
                HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center }, 490, 76, 940, 66);
            _message.AddThemeFontOverride("font", _sans);
            _message.AddThemeFontSizeOverride("font_size", 17);
            VisibilityChanged += () => { if (!Visible) { CancelGesture(); PlayBetaEffect("clear"); } };
        }

        private TextureRect MediaLayer(float x, float y, float w, float h, bool backdrop) =>
            At(_betaScene, new TextureRect {
                MouseFilter = MouseFilterEnum.Ignore, ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = backdrop ? TextureRect.StretchModeEnum.KeepAspectCovered : TextureRect.StretchModeEnum.KeepAspectCentered
            }, x, y, w, h);

        internal void BindMedia(Texture2D? backdrop, Texture2D? target)
        {
            _sky.Texture = backdrop;
            if (Lead.Texture == target) return;
            Lead.Texture = target;
            if (_frame is not null && ReferenceEquals(_owner._shown, _frame) && IsVisibleInTree())
            {
                BindCast(_frame);
                ApplyStageLight();
            }
        }

        private void History()
        {
            if (!_owner.ScrollReady()) return;
            CancelGesture();
            CancelBetaAdvice();
            _owner.ShowHistoryPage(_owner._historyPaths.Count - 1, returnFocus: this);
        }

        internal bool TrialOpenCheckpoint()
        {
            OpenSettings();
            if (_checkpointSettings.Disabled || !_checkpointSettings.IsVisibleInTree()) return false;
            _checkpointSettings.EmitSignal(BaseButton.SignalName.Pressed);
            return _owner._checkpointPanel.Visible;
        }

        private void ShowLayer(Panel page)
        {
            CancelGesture();
            if (_intent.Visible) ToggleIntent(false);
            foreach (var panel in new[] { _settings, _windowPanel, _atlas, _actorMenu, _profile, _report })
                panel.Visible = panel == page;
            _veil.Show();
            if (IsVisibleInTree()) FocusOverlay(false);
        }

        private void FocusOverlay(bool reverse)
        {
            var keys = _veil.FindChildren("*", "Button", true, false).OfType<Button>()
                .Where(key => key.IsVisibleInTree() && !key.Disabled && key.FocusMode == FocusModeEnum.All);
            var next = reverse ? keys.LastOrDefault() : keys.FirstOrDefault();
            if (next is not null) next.GrabFocus();
            else GrabFocus();
        }

        internal void CloseOverlay()
        {
            _atlas.Hide();
            _veil.Hide();
            CancelGesture();
            GrabFocus();
        }

        internal void Present(NativeFrame frame, bool menu, string speaker, string raw)
        {
            CancelGesture();
            _veil.Hide(); _atlas.Hide();
            _items.Clear();
            bool sameWait = _frame is not null && _frame.LoadEpoch == frame.LoadEpoch &&
                _frame.ContentEpoch == frame.ContentEpoch && (NativeDecision.KeepsTextDraft(_frame, frame) ||
                NativeDecision.KeepsChoicePage(_frame, frame));
            if (!sameWait || _frame!.Region?.Current?.Room != frame.Region?.Current?.Room ||
                _frame.Region?.Current?.Area != frame.Region?.Current?.Area)
            {
                CancelBetaAdvice();
                PlayBetaEffect("clear");
                _message.Hide();
                _focusPerson = null;
                if (_answer.HasImeText()) _answer.CancelIme();
                if (DialogueInput.HasImeText()) DialogueInput.CancelIme();
                _answer.Clear(); DialogueInput.Clear(); _localWords = "";
                ToggleIntent(false);
            }
            RecordChanges(_frame, frame);
            _frame = frame; Menu = menu; _suggestions = null; _showingAdvice = false; _searchNote = "";
            var place = frame.Region!.Current;
            bool title = frame.FunctionName == "SYSTEM_TITLE" || frame.AtBuiltInTitle;
            string location = title ? _owner.MediaSceneLabel : !string.IsNullOrWhiteSpace(place?.Name)
                ? place!.Name! : _owner.MediaSceneKey.Length > 0 ? _owner.MediaSceneLabel : "";
            _emblem = ScrollPaper.ResolveEmblem(speaker);
            BindCast(frame);
            SetLocationCard(frame, location, title);
            BindOptions(frame);
            ResetReading(speaker, raw);
            SyncStatusTools(frame);
            FillSides(); Refresh();
            if (IsVisibleInTree() && !(sameWait && (DialogueInput.HasFocus() || _answer.HasFocus()))) FocusWait();
        }

        private static void ClearButtons(List<Button> group)
        {
            foreach (var b in group) { b.Disabled = true; b.Hide(); b.QueueFree(); }
            group.Clear();
        }

        private void Refresh()
        {
            var p = CurrentLook;
            var token = BetaThemes[_themeIndex];
            ApplyStageLight();
            _size.Text = $"字号   {_type}  ·  复位";
            _motion.Text = _still ? "减少动态 · 开" : "减少动态 · 关";
            _speed.Text = _rate == 0 ? "正文 · 瞬显" : $"正文 · 每秒 {_rate} 字";
            Paper.SetScene(_locale, _emblem);
            Paper.UseScrim(p.AccentBar);
            Paper.SetLook(_night, _still, Speaker.Visible);
            TintAtlas();
            var style = Box(p.ChromeBg, p.ChromeBorder, token.Width, token.Radius, 0, 0);
            foreach (var panel in new[] { _left, _right, _settings, _windowPanel, _atlas, _actorMenu, _profile, _report, _notice, _intent })
            {
                panel.AddThemeStyleboxOverride("panel", style);
                panel.GetChild<Control>(0).QueueRedraw();
            }
            var island = Box(p.ChromeBg, p.ChromeBorder, 0, token.Radius, 0, 0);
            island.BorderColor = p.ChromeBorder;
            island.BorderWidthBottom = token.Width;
            _locPanel.AddThemeStyleboxOverride("panel", island);
            _topPanel.AddThemeStyleboxOverride("panel", island);
            _message.AddThemeStyleboxOverride("normal", Box(new Color(p.ChromeBg, .95f), radius: token.Radius));
            _message.AddThemeColorOverride("font_color", p.Ink);
            foreach (var r in _rules) r.Color = p.Rule;
            foreach (var l in _inkLabels) l.AddThemeColorOverride("font_color", p.Ink);
            foreach (var l in _accentLabels) l.AddThemeColorOverride("font_color", p.AccentText);
            foreach (var l in _mutedLabels) l.AddThemeColorOverride("font_color", p.Muted);
            foreach (var b in _buttons.Concat(_rows).Concat(_items))
            {
                bool marked = b.Text == BetaThemeName || _categories.Contains(b) && b.Text == _group ||
                    b == _auto && BetaAutoEnabled || b == _agent && _suggestions is { Length: > 0 };
                StyleButton(b, Colors.Transparent, null, marked ? p.AccentText : p.Ink, p.AccentText, 0, token.Radius, marked);
            }
            foreach (var input in new[] { _answer, DialogueInput })
            {
                input.AddThemeStyleboxOverride("normal", Box(p.InputBg, p.InputBorder, 1, token.Radius, 12));
                input.AddThemeStyleboxOverride("read_only", Box(p.InputBg, p.InputBorder, 1, token.Radius, 12));
                input.AddThemeStyleboxOverride("focus", Box(p.InputBg, p.FocusBorder, 1, token.Radius, 12));
                input.AddThemeColorOverride("font_color", p.Ink);
                input.AddThemeColorOverride("font_uneditable_color", p.Muted);
                input.AddThemeColorOverride("font_placeholder_color", p.InputPlaceholder);
                input.AddThemeColorOverride("caret_color", p.Ink);
            }
            Speaker.AddThemeColorOverride("font_color", p.SpeakerInk);
            Passage.AddThemeFontSizeOverride("normal_font_size", _type);
            Passage.AddThemeConstantOverride("line_separation", Mathf.RoundToInt(_type * 1.65f - _song.GetHeight(_type)));
            foreach (var body in new[] { Passage, _noticeBody, _reportText, _profileText })
                body.AddThemeColorOverride("default_color", p.Ink);
            _noticeBody.AddThemeFontSizeOverride("normal_font_size", Math.Clamp(_type - 4, 16, 32));
            TintProfile();
            _owner.TintGallery(p.Ink, p.Muted, p.ChromeBg, p.AccentBar, p.ChromeBorder, token.Radius);
        }
    }
}
