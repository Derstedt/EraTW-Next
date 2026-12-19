#nullable enable
using System;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Label _hint=null!, _mode=null!, _answerLabel=null!;
        private LineEdit _answer=null!, DialogueInput=null!;
        private Button _sendAnswer=null!, DialogueSend=null!, _commandSearch=null!, _returnStory=null!;
        private string _original="", _localWords="", _storyMode="", _storyHint="";
        private NativeFrame? _armed, _answerPress;
        private Vector2 _down;
        private ulong _quietUntil;
        private Key? _advanceKey;

        private void BuildReading()
        {
            BuildPlayback();
            Passage = ScrollBody(_reading, 211, 30, 1498, 194);
            Passage.Name = "BetaPassage";
            Passage.FocusMode = FocusModeEnum.All;
            Passage.AccessibilityName = "当前对白";
            Passage.AddThemeFontOverride("normal_font", _song);
            Passage.AddThemeColorOverride("font_shadow_color", new Color(0, 0, 0, .82f));
            Passage.AddThemeConstantOverride("shadow_offset_x", 1);
            Passage.AddThemeConstantOverride("shadow_offset_y", 1);
            Passage.GuiInput += e => {
                if (e is InputEventMouseButton {ButtonIndex:MouseButton.Left} or InputEventKey) RoutePage(e, Passage);
            };
            _mode = AddLabel(_reading, "", 738, 238, 250, 36, 16, _accentLabels, true);
            _hint = AddLabel(_reading, "", 1375, 228, 334, 52, 16, _mutedLabels, true, HorizontalAlignment.Right);
            _answerLabel = AddLabel(_reading, "", 211, 178, 110, 38, 17, _accentLabels, true);
            _answer = At(_reading, new LineEdit { Name = "ScrollInput", ClearButtonEnabled = true }, 331, 178, 734, 38);
            _sendAnswer = KeyButton(_reading, "提交答案", 1080, 178, 122, 38, () => SendAnswer(_answerPress), 19);
            _sendAnswer.ButtonDown += () => _answerPress = _frame;
            DialogueInput = At(_intent, new LineEdit { Name = "DialogueInput", MaxLength = 220, ClearButtonEnabled = true,
                PlaceholderText = "自由发言（本地） · /编号或名称查行动", AccessibilityName = "本地发言与离线指令检索",
                MouseForcePassScrollEvents = false }, 12, 12, 412, 42);
            DialogueInput.TextSubmitted += _ => SendDialogue(false);
            DialogueSend = KeyButton(_intent, "发送", 430, 12, 68, 42, () => SendDialogue(false));
            DialogueSend.Name = "DialogueSend";
            _commandSearch = KeyButton(_intent, "AI 指令", 504, 12, 84, 42, () => SendDialogue(true));
            _commandSearch.TooltipText = "离线检索当前行动，不调用联网模型；点选结果才执行。";
            KeyButton(_intent, "折叠", 594, 12, 62, 42, () => ToggleIntent(false));
            _returnStory = KeyButton(_reading, "返回剧情", 1078, 238, 106, 36, ShowOriginal);
            foreach (var input in new[]{_answer,DialogueInput})
            {
                input.AddThemeFontOverride("font",_song);
                input.AddThemeFontSizeOverride("font_size",18);
                input.FocusEntered += CancelGesture;
                input.GuiInput += e => {
                    if (e is not InputEventKey { Keycode:Key.Escape, Pressed:true, Echo:false } || _veil.Visible) return;
                    if (input.HasImeText()) input.CancelIme();
                    else GrabFocus();
                    input.AcceptEvent();
                };
            }
        }

        private void SendAnswer(NativeFrame? frame)
        {
            if (frame is null || !ReferenceEquals(frame,_frame) || !_owner.ScrollReady() || _veil.Visible ||
                !_answer.IsVisibleInTree() || _answer.HasImeText() || OutsideDialog ||
                frame.InputType is not ("IntValue" or "StrValue" or "AnyValue")) return;
            string value=_answer.Text;
            if (frame.InputType=="IntValue" && value.Length>0 && !long.TryParse(value,out _)) return;
            string input=long.TryParse(value,out var number) ? number.ToString(System.Globalization.CultureInfo.InvariantCulture) : value;
            if (!ScrollChoiceAllowed(frame,value) || !ScrollChoiceAllowed(frame,input)) return;
            if (_owner.Submit(frame,value)) { LeaveScrollWait(); _answer.Clear(); }
        }

        // Local speech and lookup never enter the VM input mailbox.
        private void SendDialogue(bool search)
        {
            if (!_owner.ScrollReady() || _veil.Visible || !DialogueInput.IsVisibleInTree() ||
                DialogueInput.HasImeText() || _answer.HasImeText()) return;
            CancelGesture();
            string text=DialogueInput.Text.Trim();
            if (search || text.StartsWith('/'))
            {
                SearchActions(text.StartsWith('/') ? text[1..].Trim() : text);
                return;
            }
            if (text.Length==0)
            {
                _hint.Text="请输入发言或 /指令";
                DialogueInput.GrabFocus();
                return;
            }
            _localWords=text;
            SetReadingVisible(true);
            DialogueInput.Clear();
            DisplayPassage();
            ToggleIntent(false);
        }

        internal void FocusWait()
        {
            if (_veil.Visible) FocusOverlay(false);
            else if (_answer.IsVisibleInTree() && _frame.Choices.Length==0) _answer.GrabFocus();
            else GrabFocus();
        }

        private void ResetReading(string name,string raw)
        {
            _original=raw;
            _reading.Show(); _showText.Hide(); _audioKey.Show();
            _intentKey.Visible = !Menu;
            Speaker.Text=name;
            _storyMode=Menu ? _options.Count>0 ? $"可选行动  ·  {_options.Count}" : "输入" : name.Length>0?"对白":raw.Length>0?"剧情":"继续";
            if (_frame.TimeoutMs>0 && NextBridge.Latest is { AuthorShowsTimer:true }) _storyMode+="  ·  限时";
            _answer.Visible=_sendAnswer.Visible=_frame.InputType is "IntValue" or "StrValue" or "AnyValue" &&
                _frame.FunctionName is not ("COM400" or "SKIP_MOVE") && !_frame.AtBuiltInTitle;
            if (_frame.Choices.Length==0 && Menu) _answer.Visible=_sendAnswer.Visible=true;
            _answerLabel.Visible=_answer.Visible;
            _answerLabel.Text=_frame.InputType=="IntValue"?"游戏编号":"游戏答题";
            _answer.PlaceholderText=_frame.InputType=="IntValue"?"输入编号":"输入答案";
            _storyHint=Menu ? _options.Count>0?"点选行动":"点击提交答案" : "点击 / 回车   翻页\n上滚   回看";
            Passage.Size = new Vector2(1498, _answer.Visible ? 132 : 194);
            DisplayPassage();
        }

        private void DisplayPassage()
        {
            bool local=_localWords.Length>0;
            Speaker.Visible=!local && Speaker.Text.Length>0;
            Paper.SetLook(_night,_still,Speaker.Visible);
            _returnStory.Visible=local;
            _mode.Text=local?"我的发言  ·  本地":_storyMode;
            _hint.Text=local?"仅当前等待可见\n未提交游戏输入":_storyHint;
            Passage.Text=local?"我　"+_localWords:_original;
            _letters = _rest = 0;
            Passage.VisibleCharacters = !Menu && !local && _original.Length > 0 && _rate > 0 ? 0 : -1;
            Passage.Deselect(); Passage.ScrollToLine(0);
        }

        private void ShowOriginal()
        {
            _localWords="";
            ToggleIntent(false);
            DisplayPassage(); RevealPassage(); FocusWait();
        }

        internal void CancelGesture() { _armed=null; _answerPress=null; _drag=null; }
        internal void LeaveScrollWait()
        {
            CancelGesture();
            CancelBetaAdvice();
            PlayBetaEffect("clear");
        }

        internal void TrialAdvance() => TurnPage(false);

        private void TurnPage(bool backwards)
        {
            if (!_owner.ScrollReady() || BetaBlocked || !_reading.Visible || Passage.GetSelectedText().Length>0) return;
            if (DialogueInput.Text.Length>0)
            {
                ShowBetaMessage("意图中还有草稿。按 Tab 展开，发送或清空后再继续。");
                return;
            }
            if (_localWords.Length>0) { ShowOriginal(); return; }
            if (Menu || !backwards && RevealPassage()) return;
            var bar=(_notice.Visible && Passage.Text.Length==0 ? _noticeBody : Passage).GetVScrollBar();
            if (backwards && bar.Value>1 || !backwards && bar.Value+bar.Page+1<bar.MaxValue)
            {
                bar.Value+=(backwards?-1:1)*Math.Max(1,bar.Page-32); return;
            }
            if (backwards) { History(); return; }
            _owner.DispatchScroll(_frame,null);
        }

        public override void _GuiInput(InputEvent e) => RoutePage(e,this);

        private void RoutePage(InputEvent e,Control surface)
        {
            if (!_owner.ScrollReady() || Menu || BetaBlocked || !_reading.Visible) { _armed=null; return; }
            if (e is InputEventKey key && surface.HasFocus() && !key.Echo &&
                (key.Keycode is Key.Space or Key.Enter or Key.KpEnter ||
                 _frame.InputType=="AnyKey" && (key.Pressed ? key.Unicode>=32 && !key.CtrlPressed && !key.AltPressed
                     : key.Keycode==_advanceKey)))
            {
                if (key.Pressed) { _armed=_frame; _advanceKey=key.Keycode; }
                else { bool valid=_advanceKey==key.Keycode && ReferenceEquals(_armed,_frame); _armed=null; if(valid) TurnPage(false); }
                surface.AcceptEvent(); return;
            }
            if (e is not InputEventMouseButton m) return;
            if (!new Rect2(Vector2.Zero,surface.Size).HasPoint(m.Position)) { _armed=null; return; }
            ulong now=Time.GetTicksMsec();
            if (m.ButtonIndex is MouseButton.WheelDown or MouseButton.WheelUp && m.Pressed)
            {
                bool ready=now>=_quietUntil; _quietUntil=now+280; _armed=null;
                if (ready) TurnPage(m.ButtonIndex==MouseButton.WheelUp);
            }
            else if (m.ButtonIndex==MouseButton.Left)
            {
                if (m.Pressed)
                {
                    _advanceKey=null; _down=m.Position;
                    _armed=!m.DoubleClick ? _frame : null;
                    surface.GrabFocus();
                }
                else
                {
                    bool valid=_advanceKey is null && ReferenceEquals(_armed,_frame) && _down.DistanceTo(m.Position)<7;
                    _armed=null;
                    if (valid) TurnPage(false);
                }
            }
            if (surface==this) AcceptEvent();
        }
    }
}
