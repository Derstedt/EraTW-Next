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
            Paper=At(this,new ScrollPaper(),230,786,1460,270);
            Speaker=AddLabel(this,"",352,742,210,48,26,_inkLabels);
            Passage=At(this,new RichTextLabel { BbcodeEnabled=false, AutowrapMode=TextServer.AutowrapMode.WordSmart,
                ScrollActive=true, SelectionEnabled=true, MouseForcePassScrollEvents=false,
                FocusMode=FocusModeEnum.All, AccessibilityName="当前对白" },308,818,1090,154);
            Passage.AddThemeFontOverride("normal_font",_song);
            Passage.AddThemeStyleboxOverride("normal",new StyleBoxEmpty());
            Passage.AddThemeConstantOverride("line_separation",6);
            Passage.GuiInput += e => {
                if (e is InputEventMouseButton {ButtonIndex:MouseButton.Left} or InputEventKey) RoutePage(e,Passage);
            };
            _mode=AddLabel(this,"",0,989,194,42,17,_accentLabels);
            _hint=AddLabel(this,"",0,983,222,54,17,_mutedLabels,align:HorizontalAlignment.Center);
            _answerLabel=AddLabel(this,"",0,937,194,38,18,_accentLabels);
            _answer=At(this,new LineEdit { Name="ScrollInput", ClearButtonEnabled=true },0,937,420,38);
            _answer.TextSubmitted += _ => SendAnswer(_frame);
            _sendAnswer=KeyButton(this,"提交答案",0,937,94,38,()=>SendAnswer(_answerPress),19);
            _sendAnswer.ButtonDown += ()=>_answerPress=_frame;

            DialogueInput=At(this,new LineEdit { Name="DialogueInput", MaxLength=220, ClearButtonEnabled=true,
                PlaceholderText="自由发言（本地）  ·  /编号或名称查行动", AccessibilityName="本地发言与离线指令检索",
                MouseForcePassScrollEvents=false },0,989,600,42);
            DialogueInput.TextSubmitted += _=>SendDialogue(false);
            DialogueSend=KeyButton(this,"发送",0,989,76,42,()=>SendDialogue(false),19);
            DialogueSend.Name="DialogueSend";
            _commandSearch=KeyButton(this,"AI 指令",0,989,94,42,()=>SendDialogue(true),19);
            _commandSearch.TooltipText="离线检索当前行动，不调用联网模型；点选结果才执行。";
            _returnStory=KeyButton(this,"返回剧情",0,989,100,42,ShowOriginal,19);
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
                !_answer.IsVisibleInTree() || _answer.HasImeText() ||
                frame.InputType is not ("IntValue" or "StrValue" or "AnyValue")) return;
            string value=_answer.Text;
            if (frame.InputType=="IntValue" && value.Length>0 && !long.TryParse(value,out _)) return;
            string input=long.TryParse(value,out var number) ? number.ToString(System.Globalization.CultureInfo.InvariantCulture) : value;
            if (!ScrollChoiceAllowed(frame,value) || !ScrollChoiceAllowed(frame,input)) return;
            if (_owner.Submit(frame,value)) { CancelGesture(); _answer.Clear(); }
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
            DialogueInput.Clear();
            DisplayPassage();
            DialogueInput.GrabFocus();
        }

        internal void FocusWait()
        {
            if (_answer.Visible && !_veil.Visible && _frame.Choices.Length==0) _answer.GrabFocus();
            else GrabFocus();
        }

        private void LayoutReading(float x,float width)
        {
            Paper.Position=new Vector2(x,786); Paper.Size=new Vector2(width,270);
            Speaker.Position=new Vector2(x+122,742);
            Passage.Position=new Vector2(x+78,818); Passage.Size=new Vector2(width-370,_answer.Visible?111:154);
            _mode.Position=new Vector2(x+78,989);
            _hint.Position=new Vector2(x+width-252,983);
            _answerLabel.Position=new Vector2(x+78,937);
            _answer.Position=new Vector2(x+280,937); _answer.Size=new Vector2(width-748,38);
            _sendAnswer.Position=new Vector2(x+width-460,937);
            DialogueInput.Position=new Vector2(x+280,989); DialogueInput.Size=new Vector2(width-832,42);
            DialogueSend.Position=new Vector2(x+width-544,989);
            _commandSearch.Position=new Vector2(x+width-460,989);
            _returnStory.Position=new Vector2(x+width-358,989);
        }

        private void ResetReading(string name,string raw)
        {
            _original=raw;
            Speaker.Text=name;
            _storyMode=Menu ? _options.Count>0 ? $"可选行动  ·  {_options.Count}" : "输入" : name.Length>0?"对白":raw.Length>0?"剧情":"继续";
            if (_frame.TimeoutMs>0 && NextBridge.Latest is { AuthorShowsTimer:true }) _storyMode+="  ·  限时";
            _answer.Visible=_sendAnswer.Visible=_frame.InputType is "IntValue" or "StrValue" or "AnyValue" &&
                _frame.FunctionName is not ("COM400" or "SKIP_MOVE") && !_frame.AtBuiltInTitle;
            if (_frame.Choices.Length==0 && Menu) _answer.Visible=_sendAnswer.Visible=true;
            _answerLabel.Visible=_answer.Visible;
            _answerLabel.Text=_frame.InputType=="IntValue"?"游戏编号":"游戏答题";
            _answer.PlaceholderText=_frame.InputType=="IntValue"?"输入编号":"输入答案";
            _storyHint=Menu ? _options.Count>0?"点选行动":"回车提交答案" : "点击 / 回车   翻页\n上滚   回看";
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
            Passage.Deselect(); Passage.ScrollToLine(0);
        }

        private void ShowOriginal()
        {
            _localWords="";
            DisplayPassage(); FocusWait();
        }

        internal void CancelGesture() { _armed=null; _answerPress=null; _drag=null; }
        internal void TrialAdvance() => TurnPage(false);

        private void TurnPage(bool backwards)
        {
            if (!_owner.ScrollReady() || _veil.Visible || DialogueInput.HasImeText() ||
                DialogueInput.Text.Length>0 || Passage.GetSelectedText().Length>0) return;
            if (_localWords.Length>0) { ShowOriginal(); return; }
            if (Menu) return;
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
            if (!_owner.ScrollReady() || Menu || _veil.Visible || DialogueInput.HasFocus()) { _armed=null; return; }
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
