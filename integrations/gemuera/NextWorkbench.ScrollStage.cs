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
        private Label _clock = null!, _day = null!, _rightTitle = null!, _leftTitle = null!;
        private Panel _settings = null!;
        private Control _veil = null!, _sceneList = null!, _targetList = null!;
        private Button _leftHeight = null!, _rightHeight = null!, _size = null!, _opacity = null!, _motion = null!;
        private bool _leftTall, _rightTall;
        private Button _checkpointSettings = null!;
        internal bool Menu { get; private set; }
        private sealed record Option(NativeChoice Choice, string Title, bool Interaction);
        private readonly List<Option> _options = [];
        private readonly List<Button> _buttons = [];
        private readonly List<Button> _rows = [];
        private readonly List<Button> _items = [];
        private Button KeyButton(Control parent, string label, float x, float y, float w, float h,
            Action click, int size = 20, List<Button>? group = null)
        {
            var button = AddButton(parent, label, x, y, w, h, () => {
                if (!_owner.ScrollReady() || !parent.IsVisibleInTree() ||
                    (_veil.Visible && !_veil.IsAncestorOf(parent))) return;
                click();
            }, size);
            button.MouseForcePassScrollEvents = false;
            (group ?? _buttons).Add(button);
            return button;
        }

        internal void Build(NextWorkbench owner, string? folder)
        {
            _owner = owner;
            Size = new Vector2(1920,1080);
            ClipContents = true;
            MouseForcePassScrollEvents = false;
            FocusMode = FocusModeEnum.All;
            _still = owner.ReduceMotion;
            _sky = MediaLayer(0,0,1920,1080, true);
            _atmosphere = At(this,new Control { MouseFilter=MouseFilterEnum.Ignore },0,0,1920,1080);
            _atmosphere.Draw += DrawStageAtmosphere;
            _listener = MediaLayer(296,178,668,916, false);
            Lead = MediaLayer(958,114,728,976, false);
            _locPanel = CreateChrome(this,38,24,356,76,out _locDeco,false);
            _locBar = At(_locPanel,new ColorRect { MouseFilter=MouseFilterEnum.Ignore },0,0,4,76);
            _locNameLabel = AddLabel(_locPanel,"",22,8,192,38,26,_inkLabels);
            _locTagLabel = AddLabel(_locPanel,"",23,45,190,22,15,_accentLabels);
            AddRule(_locPanel,222,16,1,44);
            _clock = AddLabel(_locPanel,"",236,10,106,32,22,_accentLabels,true,HorizontalAlignment.Center);
            _day = AddLabel(_locPanel,"",236,42,106,24,15,_mutedLabels,align:HorizontalAlignment.Center);
            _topPanel = CreateChrome(this,1462,24,420,60,out _topDeco,false);
            KeyButton(_topPanel,"历史",10,9,86,42,History);
            KeyButton(_topPanel,"全部行动",102,9,116,42,() => OpenList(false));
            KeyButton(_topPanel,"设置",224,9,86,42,OpenSettings);
            KeyButton(_topPanel,"侧栏",316,9,94,42,() => {
                bool open = !_left.Visible && !_right.Visible;
                _left.Visible = _right.Visible = open; LayoutStage();
            });
            _left = CreateChrome(this,20,146,308,508,out _leftDeco);
            _right = CreateChrome(this,1592,146,308,508,out _rightDeco);
            _leftTitle = AddLabel(_left,"",18,12,174,40,22,_accentLabels);
            _rightTitle = AddLabel(_right,"",18,12,174,40,22,_accentLabels);
            _leftHeight = KeyButton(_left,"展开",202,14,88,36,()=>{_leftTall=!_leftTall; LayoutStage();},17);
            _rightHeight = KeyButton(_right,"展开",202,14,88,36,()=>{_rightTall=!_rightTall; LayoutStage();},17);
            _leftTab = KeyButton(this,"‹",328,307,36,98,()=>{_left.Visible=!_left.Visible;LayoutStage();});
            _rightTab = KeyButton(this,"›",1556,307,36,98,()=>{_right.Visible=!_right.Visible;LayoutStage();});
            Control ListArea(Panel side)
            {
                AddRule(side,16,61,276);
                var port = At(side,new ScrollContainer { HorizontalScrollMode=ScrollContainer.ScrollMode.Disabled,
                    FollowFocus=true, MouseForcePassScrollEvents=false },15,76,282,410);
                var body = new Control { SizeFlagsHorizontal=SizeFlags.ExpandFill };
                port.AddChild(body);
                return body;
            }
            _sceneList = ListArea(_left); _targetList = ListArea(_right);
            BuildReading();
            _veil = At(this,new Control { MouseForcePassScrollEvents=false, Visible=false },0,0,1920,1080);
            _veil.VisibilityChanged += () => {
                DialogueInput.Editable=_answer.Editable=!_veil.Visible;
                DialogueSend.Disabled=_commandSearch.Disabled=_sendAnswer.Disabled=_returnStory.Disabled=_veil.Visible;
            };
            _veil.GuiInput += e=> {
                if (e is not InputEventMouseButton { ButtonIndex:MouseButton.Left, Pressed:true }) return;
                _veil.AcceptEvent();
                CloseOverlay();
            };
            _settings = CreateChrome(_veil,1080,116,438,434,out _);
            AddLabel(_settings,"◆   阅读与外观",22,13,292,44,23,_accentLabels);
            KeyButton(_settings,"关闭",333,16,82,38,CloseOverlay,18);
            AddRule(_settings,22,66,392);
            KeyButton(_settings,"朱漆 · 暖绢",22,83,192,48,()=>SetLight(false));
            KeyButton(_settings,"永夜 · 月白",224,83,192,48,()=>SetLight(true));
            KeyButton(_settings,"－",22,146,74,46,()=>ChangeSize(-2));
            _size = KeyButton(_settings,"",105,146,228,46,()=>ChangeSize(22-_type));
            KeyButton(_settings,"＋",342,146,74,46,()=>ChangeSize(2));
            _opacity = KeyButton(_settings,"",22,207,192,48,()=>{_alpha=_alpha>.97f ? .94f : _alpha>.90f ? .86f : 1f;Refresh();},18);
            _motion = KeyButton(_settings,"",224,207,192,48,()=>{_still=!_still;Refresh();},18);
            KeyButton(_settings,"还原阅读设置",22,270,192,46,()=>{_type=22;_alpha=1;_still=owner.ReduceMotion;SetLight(false);},18);
            _checkpointSettings = KeyButton(_settings,"存读档",224,270,192,46,()=>{
                if (!EmueraThread.instance.NextHasCheckpointProfile) return;
                CloseOverlay(); owner._checkpointPanel.PopupCentered();
            },18);
            AddRule(_settings,22,335,392);
            KeyButton(_settings,"兼容模式  ·  原生全视图",22,355,394,52,()=>{
                CloseOverlay(); owner.SetSurfaceMode(SurfaceMode.FullNative,true); owner.SyncScrollView();
            });
            BuildWindow();
            BuildAtlas(folder);
            foreach (var panel in new[]{_left,_right,_locPanel,_topPanel,_settings,_windowPanel})
                panel.MouseForcePassScrollEvents=false;
            BuildStatusTools();
        }

        private TextureRect MediaLayer(float x, float y, float w, float h, bool backdrop) =>
            At(this,new TextureRect {
                MouseFilter=MouseFilterEnum.Ignore, ExpandMode=TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode=backdrop ? TextureRect.StretchModeEnum.KeepAspectCovered : TextureRect.StretchModeEnum.KeepAspectCentered
            },x,y,w,h);

        internal void BindMedia(Texture2D? backdrop, Texture2D? target)
        {
            _sky.Texture=backdrop;
            Lead.Texture=target;
        }

        private void History()
        {
            if (!_owner.ScrollReady()) return;
            CancelGesture();
            _owner.ShowHistoryPage(_owner._historyPaths.Count-1,returnFocus:this);
        }

        private void OpenSettings()
        {
            CancelGesture(); _windowPanel.Hide(); _veil.Show(); _settings.Show();
            _checkpointSettings.Disabled = !EmueraThread.instance.NextHasCheckpointProfile;
            _size.GrabFocus();
        }

        internal bool TrialOpenCheckpoint()
        {
            OpenSettings();
            if (_checkpointSettings.Disabled || !_checkpointSettings.IsVisibleInTree()) return false;
            _checkpointSettings.EmitSignal(BaseButton.SignalName.Pressed);
            return _owner._checkpointPanel.Visible;
        }

        private void CloseOverlay()
        {
            _atlas.Hide(); _veil.Hide(); CancelGesture(); FocusWait();
        }

        private void LayoutStage()
        {
            bool left = _left.Visible && _leftTall, right = _right.Visible && _rightTall;
            void Side(Panel panel, Control deco, Button tab, Button height, Control body, bool tall, bool first)
            {
                panel.Position = new Vector2(panel.Position.X,tall?12:146);
                panel.Size = new Vector2(308,tall?1056:Menu?548:292);
                deco.Size = panel.Size; deco.QueueRedraw();
                body.GetParent<Control>().Size = new Vector2(282,panel.Size.Y-93);
                height.Text=tall?"还原":"全高";
                tab.Position = new Vector2(first?(panel.Visible?328:0):(panel.Visible?1556:1884),panel.Position.Y+90);
                tab.Text = panel.Visible ? first?"‹":"›" : first?"行\n动":"互\n动";
            }
            Side(_left,_leftDeco,_leftTab,_leftHeight,_sceneList,left,true);
            Side(_right,_rightDeco,_rightTab,_rightHeight,_targetList,right,false);
            _locPanel.Position=new Vector2(left?354:38,24);
            _topPanel.Position=new Vector2(right?1146:1462,24);
            float start=left?354:230, end=right?1566:1690;
            LayoutReading(start,end-start);
        }

        internal void Present(NativeFrame frame, bool menu, string speaker, string raw)
        {
            CancelGesture(); _veil.Hide(); _atlas.Hide(); _travel=false; ClearButtons(_items);
            bool sameWait=NativeDecision.KeepsTextDraft(_frame,frame) && _frame.ContentEpoch==frame.ContentEpoch;
            if (!sameWait)
            {
                if (_answer.HasImeText()) _answer.CancelIme();
                if (DialogueInput.HasImeText()) DialogueInput.CancelIme();
                _answer.Clear(); DialogueInput.Clear(); _localWords="";
            }
            _frame=frame; Menu=menu; _suggestions=null; _showingAdvice=false; _searchNote="";
            var region=frame.Region!; var place=region.Current;
            bool title=frame.FunctionName=="SYSTEM_TITLE" || frame.AtBuiltInTitle;
            string location=title ? _owner.MediaSceneLabel : !string.IsNullOrWhiteSpace(place?.Name)
                ? place!.Name! : _owner.MediaSceneKey.Length>0 ? _owner.MediaSceneLabel : "";
            _locale=ScrollPaper.ResolveLocale(location);
            _emblem=ScrollPaper.ResolveEmblem(speaker);
            _locNameLabel.Text=location;
            _locTagLabel.Text=title?"标题":place?.Name is null?"":ScrollPaper.LocaleTag(_locale);
            _clock.Text=!title && place?.Time is long t?$"{t/60:00} : {t%60:00}":"—";
            _day.Text=!title && place?.Day is long d?$"第 {d} 日":"";
            _leftTitle.Text=title?"◆  主菜单":menu?"◆  行动":"◆  场景";
            _rightTitle.Text=Lead.Texture is not null && _owner.MediaActorKey.Length>0 ? _owner.MediaActorLabel : menu?"◆  互动":"◆  对话";
            _options.Clear();
            if (menu)
            {
                foreach (var c in frame.Choices)
                {
                    string label=ScrollText(c.Label);
                    string prefix=$"[{c.Value}]";
                    if (label.StartsWith(prefix,StringComparison.Ordinal) && label.Length>prefix.Length)
                        label=label[prefix.Length..].Trim();
                    if (label.Length==0) label=ScrollText(c.Value);
                    // The 3xx group belongs to SHOW_USERCOM, never a similarly numbered answer.
                    bool interaction=c.Source?.Function=="SHOW_USERCOM" && int.TryParse(c.Value,out int command) &&
                        command is >=300 and <400 || region.Candidates.Any(x=>x.Kind=="target" &&
                            x.ChoiceIndex==_options.Count && x.Value==c.Value && x.Unambiguous);
                    _options.Add(new(c,label,interaction));
                }
            }
            ResetReading(speaker,raw);
            FillSides(); LayoutStage(); Refresh();
            if (IsVisibleInTree() && !(sameWait && (DialogueInput.HasFocus() || _answer.HasFocus()))) FocusWait();
            SyncStatusTools(frame);
        }

        private static void ClearButtons(List<Button> group)
        {
            foreach (var b in group) { b.Disabled=true; b.Hide(); b.QueueFree(); }
            group.Clear();
        }

        private void FillSides()
        {
            ClearButtons(_rows);
            var current=_frame;
            void Fill(Control list, bool right)
            {
                const int keyHeight=34, gap=4, stride=keyHeight+gap;
                int y=0; bool second=false;
                void Row(string title, Action action, bool wide=false, NativeChoice? choice=null)
                {
                    wide |= title.Length>5;
                    if (wide && second) { y+=stride; second=false; }
                    var b=KeyButton(list,title,second?137:0,y,wide?266:129,keyHeight,action,19,_rows);
                    b.ClipText=true; b.TooltipText=title;
                    b.MouseForcePassScrollEvents=true;
                    if (choice is not null)
                    {
                        b.SetMeta("native_value",choice.Value);
                        b.Disabled=!ScrollChoiceAllowed(current,choice.Value);
                    }
                    if (wide || second) y+=stride;
                    second=!wide && !second;
                }
                if (!right)
                {
                    void World(WorldPage page) { _owner.GoToWorld(page,true); _owner.SyncScrollView(); }
                    if (!_owner.OpeningWait && current.World?.CharacterCount is > 0)
                        Row("在场人物",()=>World(WorldPage.People));
                    if (current.Region?.Current?.Area is not null) Row("区域地图",OpenAtlas);
                }
                if (right) Row("AI 建议",()=>SendDialogue(true),true);
                if (Menu)
                {
                    foreach (var opt in _options.Where(o=>o.Interaction==right))
                        Row(opt.Title,()=>_owner.DispatchScroll(current,opt.Choice),choice:opt.Choice);
                    if (!right && _options.Count>0) Row($"全部行动  ·  {_options.Count}",()=>OpenList(false),true);
                }
                else if (right)
                {
                    if (Speaker.Visible)
                    {
                        Row("查看原文",ShowOriginal,true);
                    }
                    Row("历史记录",History,true);
                }
                else Row("阅读设置",OpenSettings,true);
                list.CustomMinimumSize = new Vector2(0,Math.Max(0, y+(second?stride:0)-gap));
                list.GetParent<ScrollContainer>().ScrollVertical=0;
            }
            Fill(_sceneList,false); Fill(_targetList,true);
        }

        private void Refresh()
        {
            var p=CurrentLook;
            ApplyStageLight();
            _size.Text=$"字号   {_type}  ·  复位"; _opacity.Text=$"界面浓度   {_alpha:0%}";
            _motion.Text=_still?"纹饰 · 静止":"纹饰 · 流转";
            Paper.Modulate=new Color(1,1,1,_alpha);
            Paper.SetScene(_locale,_emblem); Paper.SetLook(_night,_still,Speaker.Visible);
            TintAtlas();
            var style=Box(ScaleAlpha(p.ChromeBg),p.ChromeBorder,1,6,0,0,p.ChromeShadow,10);
            foreach (var panel in new[]{_locPanel,_topPanel,_left,_right,_settings,_windowPanel,_atlas})
            {
                panel.AddThemeStyleboxOverride("panel",style);
                panel.GetChild<Control>(0).QueueRedraw();
            }
            _locBar.Color=p.AccentBar;
            foreach(var r in _rules) r.Color=p.Rule;
            foreach(var l in _inkLabels) l.AddThemeColorOverride("font_color",p.Ink);
            foreach(var l in _accentLabels) l.AddThemeColorOverride("font_color",p.AccentText);
            foreach(var l in _mutedLabels) l.AddThemeColorOverride("font_color",p.Muted);
            foreach(var b in _buttons.Concat(_rows).Concat(_items))
            {
                bool marked=b.Text is "交谈" or "移动" or "发送" || b.Text==(_night?"永夜 · 月白":"朱漆 · 暖绢");
                StyleButton(b,marked?p.PrimaryBtnBg:p.SecondaryBtnBg,marked?p.PrimaryBtnBorder:p.SecondaryBtnBorder,
                    marked?p.AccentText:p.Ink,p.AccentText,radius:7);
            }
            foreach (var input in new[]{_answer,DialogueInput})
            {
                input.AddThemeStyleboxOverride("normal",Box(p.InputBg,p.InputBorder,1,5,12));
                input.AddThemeStyleboxOverride("read_only",Box(p.InputBg,p.InputBorder,1,5,12));
                input.AddThemeStyleboxOverride("focus",Box(p.InputBg,p.FocusBorder,1,5,12));
                input.AddThemeColorOverride("font_color",p.Ink);
                input.AddThemeColorOverride("font_uneditable_color",p.Muted);
                input.AddThemeColorOverride("font_placeholder_color",p.InputPlaceholder);
                input.AddThemeColorOverride("caret_color",p.AccentText);
            }
            Speaker.AddThemeColorOverride("font_color",p.SpeakerInk);
            Passage.AddThemeFontSizeOverride("normal_font_size",_type);
            Passage.AddThemeColorOverride("default_color",p.PassageInk);
            _atmosphere.QueueRedraw();
            TintStatusTools();
        }
    }
}
