#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        internal Panel WindowPanel => _windowPanel;
        private Panel _windowPanel=null!;
        private Control _trim=null!, _titleBar=null!, _handle=null!;
        private ScrollContainer _port=null!;
        private Control _cards=null!;
        internal Button[] MiniKeys => _items.ToArray();
        private Label _caption=null!, _sourceLabel=null!, _zoomText=null!;
        private Button _smaller=null!, _larger=null!, _dismiss=null!;
        private int _zoom=100;
        private Control? _drag;
        private Vector2 _origin, _initial;

        private void BuildWindow()
        {
            _windowPanel=CreateChrome(_veil,432,145,590,500,out _trim);
            _titleBar=At(_windowPanel,new Control { MouseDefaultCursorShape=CursorShape.Move },12,8,320,59);
            _caption=AddLabel(_titleBar,"",12,3,286,45,24,_accentLabels);
            _sourceLabel=AddLabel(_windowPanel,"",25,68,540,40,17,_mutedLabels);
            _smaller=KeyButton(_windowPanel,"－",0,15,42,40,()=>Zoom(-10));
            _zoomText=AddLabel(_windowPanel,"",0,15,84,40,18,_inkLabels,align:HorizontalAlignment.Center);
            _larger=KeyButton(_windowPanel,"＋",0,15,42,40,()=>Zoom(10));
            _dismiss=KeyButton(_windowPanel,"关闭",0,15,76,40,CloseOverlay,18);
            _port=At(_windowPanel,new ScrollContainer { FollowFocus=true, MouseForcePassScrollEvents=false,
                HorizontalScrollMode=ScrollContainer.ScrollMode.Disabled },24,118,540,336);
            _cards=new Control { SizeFlagsHorizontal=SizeFlags.ExpandFill };
            _port.AddChild(_cards);
            _handle=At(_windowPanel,new Control { MouseDefaultCursorShape=CursorShape.Fdiagsize, TooltipText="拖动调整大小" },0,0,40,40);
            AddLabel(_handle,"◢",0,0,32,32,22,_accentLabels,align:HorizontalAlignment.Center);
            BindFloating(_windowPanel,_titleBar,_handle,new Vector2(504,308),LayoutWindow);
            LayoutWindow();
        }

        private void BindFloating(Panel panel, Control title, Control handle, Vector2 minimum, Action layout)
        {
            title.GuiInput += e=>DragWindow(panel,title,false,minimum,layout,e);
            handle.GuiInput += e=>DragWindow(panel,handle,true,minimum,layout,e);
        }

        private void DragWindow(Panel panel, Control grip, bool resize, Vector2 minimum, Action layout, InputEvent e)
        {
            if (e is InputEventMouseButton {ButtonIndex:MouseButton.Left} click)
            {
                _drag=click.Pressed?grip:null;
                _origin=click.GlobalPosition;
                _initial=resize?panel.Size:panel.Position;
            }
            if (_drag!=grip || e is not InputEventMouseMotion m || (m.ButtonMask & MouseButtonMask.Left)==0) return;
            var target=_initial+m.GlobalPosition-_origin;
            var bounds=panel==_atlas ? new Vector2(Size.X,DialogueInput.Position.Y-8) : Size;
            if (resize) panel.Size=target.Clamp(minimum,bounds-panel.Position);
            else panel.Position=target.Clamp(Vector2.Zero,bounds-panel.Size);
            layout();
        }

        private void LayoutWindow()
        {
            var size=_windowPanel.Size;
            _trim.Size=size; _trim.QueueRedraw();
            _titleBar.Size=new Vector2(size.X-288,56);
            _caption.Size=new Vector2(_titleBar.Size.X-18,44);
            _sourceLabel.Size=new Vector2(size.X-48,40);
            _smaller.Position=new Vector2(size.X-268,15);
            _zoomText.Position=new Vector2(size.X-226,15);
            _larger.Position=new Vector2(size.X-142,15);
            _dismiss.Position=new Vector2(size.X-92,15);
            _handle.Position=size-new Vector2(40,40);
            _port.Size=size-new Vector2(48,162);
            ArrangeKeys();
        }

        private void Zoom(int delta)
        {
            _zoom=Math.Clamp(_zoom+delta,80,160); _zoomText.Text=$"{_zoom}%";
            _smaller.Disabled=_zoom==80; _larger.Disabled=_zoom==160;
            ArrangeKeys();
        }

        private void ArrangeKeys()
        {
            const int gap=5;
            int font=Math.Max(15,17*_zoom/100);
            int width=(int)_port.Size.X-20; // reserve the scrollbar before measuring wrapped labels
            int cols=Math.Max(2,(width+gap)/(6*font+24));
            int cell=(width+gap)/cols-gap, y=0;
            for(int start=0; start<_items.Count; start+=cols)
            {
                int count=Math.Min(cols,_items.Count-start);
                int height=font+17;
                for(int col=0; col<count; col++)
                {
                    var key=_items[start+col];
                    key.AddThemeFontSizeOverride("font_size",font);
                    float measured=_song.GetMultilineStringSize(key.Text,HorizontalAlignment.Center,cell-22,font,-1,
                        TextServer.LineBreakFlag.WordBound|TextServer.LineBreakFlag.Adaptive).Y;
                    height=Math.Max(height,Mathf.CeilToInt(measured)+10);
                }
                for(int col=0; col<count; col++)
                {
                    var key=_items[start+col];
                    key.Position=new Vector2(col*(cell+gap),y);
                    key.Size=new Vector2(cell,height);
                }
                y+=height+gap;
            }
            _cards.CustomMinimumSize=new Vector2(0,Math.Max(0,y-gap));
        }

        // Main-thread handoff: providers can rank displayed choices, never submit arbitrary text.
        internal bool UpdateSuggestions(NativeFrame observed, params int[] indices)
        {
            // The journal deserializes the presented frame; identity is not object identity.
            if (!Menu || !_owner.ScrollReady() || observed.SessionId != _frame.SessionId ||
                observed.RequestId != _frame.RequestId || observed.Revision != _frame.Revision ||
                observed.ContentEpoch != _frame.ContentEpoch || observed.LoadEpoch != _frame.LoadEpoch ||
                observed.DecisionId != _frame.DecisionId || observed.Choices.Length != _frame.Choices.Length ||
                indices.Length > _options.Count || indices.Distinct().Count() != indices.Length) return false;
            var fresh = new Option[indices.Length];
            for (int i=0; i<indices.Length; ++i)
            {
                if ((uint)indices[i] >= (uint)observed.Choices.Length) return false;
                var source = _frame.Choices[indices[i]];
                if (source != observed.Choices[indices[i]]) return false;
                if (_options.FirstOrDefault(o => ReferenceEquals(o.Choice,source)) is not { } item) return false;
                fresh[i]=item;
            }
            _suggestions=fresh;
            if (_showingAdvice && _windowPanel.IsVisibleInTree()) OpenList(true);
            return true;
        }
        private Option[]? _suggestions;
        private bool _showingAdvice;

        private string _searchNote="";

        private void SearchActions(string query)
        {
            if (!_owner.ScrollReady() || _veil.Visible) return;
            var frame=_frame;
            bool byNumber=long.TryParse(query,out _);
            var indices=Enumerable.Range(0,_options.Count).Where(i=>query.Length>0 &&
                (byNumber ? _options[i].Choice.Value==query :
                    _options[i].Title.Contains(query,StringComparison.OrdinalIgnoreCase))).ToArray();
            if (Menu && !UpdateSuggestions(frame,indices)) return;
            _searchNote=_options.Count==0 ? "当前等待没有行动。" : query.Length==0 ? "请输入编号或名称。" :
                indices.Length==0 ? "没有匹配，请换个关键词。" : $"匹配 {indices.Length} 项，点选才执行。";
            OpenList(true);
            // A submitted slash command is no longer a speech draft. In particular
            // it must not keep TurnPage blocked after closing a no-actions WAIT.
            if (_windowPanel.IsVisibleInTree() && DialogueInput.Text.TrimStart().StartsWith('/'))
                DialogueInput.Clear();
        }

        private void OpenList(bool suggest)
        {
            if (!_owner.ScrollReady()) return;
            CancelGesture(); _settings.Hide(); _veil.Show(); _windowPanel.Show();
            _showingAdvice=suggest;
            _caption.Text=suggest?"AI 建议  ·  离线检索":"全部行动";
            _sourceLabel.Text=suggest ? "不调用联网模型  ·  "+_searchNote :
                _options.Count==0?"此刻没有可选行动。":$"当前选项  ·  {_options.Count}";
            ClearButtons(_items);
            var frame=_frame;
            foreach (var o in suggest ? _suggestions ?? Array.Empty<Option>() : _options.AsEnumerable())
            {
                var card=KeyButton(_cards,o.Title,0,0,0,0,()=>{
                    if (_veil.Visible && _windowPanel.Visible) _owner.DispatchScroll(frame,o.Choice);
                },19,_items);
                card.SetMeta("native_value",o.Choice.Value);
                card.Disabled=!ScrollChoiceAllowed(frame,o.Choice.Value);
                card.AutowrapMode=TextServer.AutowrapMode.WordSmart;
                card.TooltipText=o.Title;
                card.MouseForcePassScrollEvents=true;
            }
            Refresh(); Zoom(0); _port.ScrollVertical=0; _dismiss.GrabFocus();
        }
    }
}
