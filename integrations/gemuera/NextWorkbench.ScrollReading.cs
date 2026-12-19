#nullable enable
using System;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Label _hint=null!, _mode=null!;
        private LineEdit _answer=null!;
        private Button _sendAnswer=null!;
        private string _original="";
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
            Passage.AddThemeConstantOverride("line_separation",14);
            Passage.GuiInput += e => {
                if (e is InputEventMouseButton {ButtonIndex:MouseButton.Left} or InputEventKey) RoutePage(e,Passage);
            };
            _mode=AddLabel(this,"",0,989,234,42,17,_accentLabels);
            _hint=AddLabel(this,"",0,983,222,54,17,_mutedLabels,align:HorizontalAlignment.Center);
            _answer=At(this,new LineEdit { Name="ScrollInput", ClearButtonEnabled=true },0,987,420,44);
            _answer.AddThemeFontOverride("font",_song);
            _answer.AddThemeFontSizeOverride("font_size",21);
            _answer.TextSubmitted += _ => SendAnswer(_frame);
            _sendAnswer=KeyButton(this,"发送",0,987,90,44,()=>SendAnswer(_answerPress),19);
            _sendAnswer.ButtonDown += ()=>_answerPress=_frame;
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

        internal void FocusWait()
        {
            if (_answer.Visible && !_veil.Visible && _frame.Choices.Length==0) _answer.GrabFocus();
            else GrabFocus();
        }

        private void LayoutReading(float x,float width)
        {
            Paper.Position=new Vector2(x,786); Paper.Size=new Vector2(width,270);
            Speaker.Position=new Vector2(x+122,742);
            Passage.Position=new Vector2(x+78,818); Passage.Size=new Vector2(width-370,154);
            _mode.Position=new Vector2(x+78,989);
            _hint.Position=new Vector2(x+width-252,983);
            _answer.Position=new Vector2(x+318,987); _answer.Size=new Vector2(width-690,44);
            _sendAnswer.Position=new Vector2(x+width-360,987);
        }

        private void ResetReading(string name,string raw)
        {
            _original=raw;
            Speaker.Text=name; Speaker.Visible=name.Length>0;
            _mode.Text=Menu ? _options.Count>0 ? $"可选行动  ·  {_options.Count}" : "输入" : Speaker.Visible?"对白":raw.Length>0?"剧情":"继续";
            if (_frame.TimeoutMs>0 && NextBridge.Latest is { AuthorShowsTimer:true }) _mode.Text+="  ·  限时";
            _answer.Visible=_sendAnswer.Visible=_frame.InputType is "IntValue" or "StrValue" or "AnyValue" &&
                _frame.FunctionName is not ("COM400" or "SKIP_MOVE") && !_frame.AtBuiltInTitle;
            if (_frame.Choices.Length==0 && Menu) _answer.Visible=_sendAnswer.Visible=true;
            _answer.PlaceholderText=_frame.InputType=="IntValue"?"输入编号":"输入内容";
            _hint.Text=Menu ? _options.Count>0?"点选行动":"回车发送" : "点击 / 回车   翻页\n上滚   回看";
            Passage.Text=raw;
            Passage.Deselect(); Passage.ScrollToLine(0);
        }

        private void ShowOriginal()
        {
            Passage.Text=_original; Passage.ScrollToLine(0); GrabFocus();
        }

        internal void CancelGesture() { _armed=null; _answerPress=null; _drag=null; }
        internal void TrialAdvance() => TurnPage(false);

        private void TurnPage(bool backwards)
        {
            if (!_owner.ScrollReady() || Menu || _veil.Visible || Passage.GetSelectedText().Length>0) return;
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
            if (!_owner.ScrollReady() || Menu || _veil.Visible) { _armed=null; return; }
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
