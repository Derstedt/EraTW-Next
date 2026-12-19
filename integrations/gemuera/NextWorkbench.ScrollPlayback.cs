#nullable enable
using System;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Button _auto = null!, _intentKey = null!, _showText = null!;
        private Control _reading = null!;
        private Panel _intent = null!;
        private float _letters, _rest;
        private int _rate = 36;
        private bool OutsideDialog => _owner.ReadingHistory || _owner.EditingPalette || _owner.MediaPanelOpen ||
            _owner._checkpointPanel.Visible || _owner._checkpointAction is { IsCompleted: false } ||
            _owner._playerInfo.Dialog.Visible || _owner._targetInfo.Dialog.Visible;
        internal bool BetaBlocked => _veil.Visible || OutsideDialog || _intent.Visible ||
            _answer.HasFocus() || DialogueInput.HasFocus() || _answer.HasImeText() || DialogueInput.HasImeText();
        internal bool BetaAutoEnabled { get; private set; }
        internal bool BetaAutoPaused => BetaBlocked || !_owner.ScrollReady() || !_reading.Visible;

        private void BuildPlayback()
        {
            _reading = At(this, new Control { Name = "BetaReading", MouseFilter = MouseFilterEnum.Ignore }, 0, 786, 1920, 294);
            var scrim = At(_reading, new ColorRect { Name = "BetaScrim", MouseFilter = MouseFilterEnum.Ignore }, 0, 0, 1920, 294);
            scrim.Material = new ShaderMaterial { Shader = new Shader { Code = """
                shader_type canvas_item;
                void fragment() {
                    COLOR = vec4(0.035, 0.029, 0.052, 0.88 * (1.0 - pow(1.0 - UV.y, 4.0)));
                }
                """ } };
            Paper = At(_reading, new ScrollPaper(), 0, 0, 1920, 294);
            Speaker = AddLabel(_reading, "", 223, -32, 180, 32, 20, _inkLabels);
            Speaker.AddThemeFontOverride("font", _bold);
            KeyButton(_reading, "回顾", 1366, -36, 67, 36, History).AccessibilityName = "历史";
            _auto = KeyButton(_reading, "自动", 1435, -36, 67, 36, () => {
                BetaAutoEnabled = !BetaAutoEnabled;
                _rest = 0;
                GrabFocus();
                Refresh();
                ShowBetaMessage(BetaAutoEnabled ? "自动阅读 · 只滚动本页，等待仍需手动确认" : "自动阅读已关闭");
            });
            _auto.Name = "BetaAuto";
            KeyButton(_reading, "快进", 1504, -36, 67, 36, () => { RevealPassage(); GrabFocus(); });
            KeyButton(_reading, "隐藏", 1573, -36, 67, 36, () => SetReadingVisible(false));
            _showText = KeyButton(this, "显示正文", 1580, 932, 127, 40, () => SetReadingVisible(true));
            _showText.Hide();
            _intentKey = KeyButton(this, "意图", 599, 1024, 66, 36, () => ToggleIntent(!_intent.Visible));
            _intent = CreateChrome(this, 1236, 664, 668, 66, out _, false);
            _intent.Name = "BetaIntent";
            _intent.Hide();
        }

        private void SetReadingVisible(bool visible)
        {
            _reading.Visible = visible;
            _showText.Visible = !visible;
            _audioKey.Visible = visible;
            CancelGesture();
            GrabFocus();
        }

        private void ToggleIntent(bool open)
        {
            CancelGesture();
            _intent.Visible = open;
            if (open) DialogueInput.GrabFocus();
            else if (IsVisibleInTree()) GrabFocus();
        }

        private bool RevealPassage()
        {
            if (Passage.VisibleCharacters < 0) return false;
            Passage.VisibleCharacters = -1;
            _rest = 0;
            return true;
        }

        // Only animate text and move the RichTextLabel viewport. No VM transition.
        private void TickReading(float dt)
        {
            if (BetaAutoPaused) return;
            if (Passage.VisibleCharacters >= 0)
            {
                _letters += dt * _rate;
                if (_rate == 0 || _letters >= Passage.GetTotalCharacterCount()) RevealPassage();
                else Passage.VisibleCharacters = (int)_letters;
                return;
            }
            if (!BetaAutoEnabled || Menu || _localWords.Length != 0 || Passage.GetSelectedText().Length > 0) return;
            _rest += dt;
            if (_rest < 1.2f) return;
            var bar = Passage.GetVScrollBar();
            if (bar.Value + bar.Page < bar.MaxValue) bar.Value += dt * 30;
        }

        internal bool RouteBetaInput(InputEvent input)
        {
            if (!IsVisibleInTree() || OutsideDialog || !_owner.ScrollReady()) return false;
            bool cancel = IsReadingPanelCancel(input) || input is InputEventMouseButton { ButtonIndex: MouseButton.Right, Pressed: true };
            if (cancel && !input.IsEcho())
            {
                if (_veil.Visible) CloseOverlay();
                else if (_answer.HasImeText() || DialogueInput.HasImeText()) return false;
                else if (_intent.Visible) ToggleIntent(false);
                else if (!_reading.Visible) SetReadingVisible(true);
                else if (_notice.Visible) { _notice.Hide(); GrabFocus(); }
                else return false;
                return true;
            }
            if (input is not InputEventKey key) return false;
            if (key.Keycode == Key.Tab && !key.CtrlPressed && !key.AltPressed && !_veil.Visible)
            {
                if (key.Pressed && !key.Echo && !_answer.HasImeText() && !DialogueInput.HasImeText()) ToggleIntent(!_intent.Visible);
                return true;
            }
            if (_veil.Visible && key.Keycode == Key.Tab)
            {
                if (key.Pressed && !key.Echo)
                {
                    var focused = GetViewport().GuiGetFocusOwner();
                    var next = key.ShiftPressed ? focused?.FindPrevValidFocus() : focused?.FindNextValidFocus();
                    if (next is not null && _veil.IsAncestorOf(next)) next.GrabFocus();
                    else FocusOverlay(key.ShiftPressed);
                }
                return true;
            }
            if (key.Keycode is not (Key.Enter or Key.KpEnter or Key.Space)) return false;
            if (_veil.Visible || !_reading.Visible) { CancelGesture(); return true; }
            if (_answer.HasFocus() || DialogueInput.HasFocus())
            {
                CancelGesture();
                // Space and IME composition belong to the editor; Enter never submits a native answer.
                return _answer.HasFocus() && key.Keycode != Key.Space && !_answer.HasImeText();
            }
            return _intent.Visible;
        }
    }
}
