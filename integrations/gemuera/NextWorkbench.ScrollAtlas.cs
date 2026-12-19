#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    // This exception is exclusively for the authored map, never the reading/advance path.
    private static NativeChoice? UniqueTravelChoice(NativeFrame frame,string function,string title)
    {
        var matches=frame.Choices.Where(c=>c.Source?.Function==function && c.Label==title).Take(2).ToArray();
        return matches is [var hit] && frame.Choices.Count(c=>c.Value==hit.Value)==1 ? hit : null;
    }

    private bool TravelReady(NativeFrame f)
    {
        if (NativeSurfaceActive || Exploring || ReadingHistory || EditingPalette || _closing || _transitioning ||
            _presentationFailure!=null || MustKeepNativeVisible() || !ReferenceEquals(_shown,f) ||
            _submittedRevision==f.Revision || !NextBridge.Matches(f.SessionId,f.RequestId,f.Revision) ||
            f is not { Ended:false, Error:null, DecisionId:not null, InputType:"IntValue" or "StrValue",
                Region:{ Status:"observed", ProfileId:"n01-tw-a-4910", Current:{Area:not null, Room:not null} } region }) return false;
        if (f.FunctionName=="SKIP_MOVE") return region.Movement is { Progress:"in-progress", Destination:not null } &&
            f.Choices.Length==2 && f.Choices.All(c=>UniqueTravelChoice(f,"SKIP_MOVE",c.Label)!=null);
        return f.FunctionName=="COM400" && region.MapMode=="LOCAL" && !region.Tiles.IsDefaultOrEmpty &&
            region.Candidates.Any(c=>c.Kind=="exit");
    }

    private void SendTravel(NativeFrame frame,NativeChoice selected)
    {
        if (!ReferenceEquals(_boundScroll,frame) || !ScrollReady() || !TravelReady(frame) ||
            !frame.Choices.Any(c=>ReferenceEquals(c,selected)) || frame.Choices.Count(c=>c.Value==selected.Value)!=1 ||
            !ScrollChoiceAllowed(frame,selected.Value) || !NativeDecision.Allows(frame,frame.DecisionId!,selected.Value)) return;
        if (Submit(frame,selected.Value)) _scroll!.LeaveScrollWait();
    }

    private sealed partial class ScrollView
    {
        private Panel _atlas=null!;
        private Control _atlasRim=null!, _atlasTitle=null!, _atlasGrip=null!, _chart=null!;
        private Label _atlasNote=null!, _atlasHeadline=null!;
        private readonly List<Button> _mapKeys=[];
        private readonly List<(Button Button, Vector2 Cell)> _pins=[];
        private Button? _returnKey;
        internal Panel AtlasPanel=>_atlas;
        internal Button[] MapKeys=>_mapKeys.ToArray();

        private void BuildAtlas(string? folder)
        {
            _atlas=CreateChrome(_veil,428,126,1064,724,out _atlasRim);
            _atlas.Hide(); _atlas.MouseForcePassScrollEvents=false;
            _atlasTitle=At(_atlas,new Control {MouseDefaultCursorShape=CursorShape.Move},14,8,850,55);
            _atlasHeadline=AddLabel(_atlasTitle,"",12,1,416,52,25,_accentLabels);
            _atlasNote=AddLabel(_atlas,"",28,65,960,34,18,_inkLabels);
            _chart=At(_atlas,new Control { ClipContents=true, MouseForcePassScrollEvents=false },20,108,1024,572);
            // Local artwork is visual only. Positions and exits always come from the live region.
            string? path=folder is null ? null : Path.Combine(folder,"scroll","gensokyo_map.png");
            if (folder is not null && !File.Exists(path)) path=Path.Combine(folder,"scroll","river-scroll.png");
            if (path is not null && MediaLocalPath(path) && File.Exists(path))
            {
                using var image=Image.LoadFromFile(path);
                if (image is { } && !image.IsEmpty())
                {
                    var paper=new TextureRect { Name="AtlasIllustratedPaper",Texture=ImageTexture.CreateFromImage(image),
                        MouseFilter=MouseFilterEnum.Ignore, ExpandMode=TextureRect.ExpandModeEnum.IgnoreSize,
                        StretchMode=TextureRect.StretchModeEnum.KeepAspectCovered };
                    paper.SetMeta("map_source", Path.GetFileName(path));
                    _chart.AddChild(paper); paper.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
                }
            }
            var rim=new Panel { MouseFilter=MouseFilterEnum.Ignore };
            rim.AddThemeStyleboxOverride("panel",Box(Colors.Transparent,new Color("#be9b66"),2));
            _chart.AddChild(rim); rim.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
            _atlasGrip=At(_atlas,new Control {MouseDefaultCursorShape=CursorShape.Fdiagsize},0,0,40,40);
            AddLabel(_atlasGrip,"◢",0,0,32,32,22,_accentLabels,align:HorizontalAlignment.Center);
            BindFloating(_atlas,_atlasTitle,_atlasGrip,new Vector2(690,420),LayoutAtlas);
        }

        private void OpenAtlas()
        {
            if (!_owner.ScrollReady()) return;
            if (!_owner.TravelReady(_frame) && _frame.Choices.Where(c => c.Source?.Function == "SHOW_USERCOM" &&
                c.Value == "400").Take(2).ToArray() is [var move] && _frame.Choices.Count(c => c.Value == move.Value) == 1 &&
                ScrollOptionAllowed(_frame, move))
            {
                // Only a player click on the location may open the native travel menu.
                _owner.DispatchScroll(_frame, move);
                return;
            }
            if (_frame.Region?.Current is not null) BindAtlas(_frame, _owner.TravelReady(_frame));
            else ShowBetaMessage("当前没有可展示的地图。");
        }

        internal void BindAtlas(NativeFrame f,bool travel)
        {
            CancelGesture();
            var region=f.Region!; var here=region.Current!;
            bool encounter=travel && f.FunctionName=="SKIP_MOVE";
            ShowLayer(_atlas); _showingAdvice=false;
            _atlasHeadline.Text=encounter?"途中  ·  尚未到达":"绘卷  ·  "+ObservedTravelPlace(here);
            _atlasNote.Text=!travel?"只读 · 当前没有移动菜单，合卷后仍在此处。":encounter?
                "途中 · 请选取原生脚本提供的下一步。":"点选地点出发，通行和抵达由原生脚本结算。";
            foreach (var old in _mapKeys) old.Name="Retired_"+old.GetInstanceId();
            ClearButtons(_mapKeys); _pins.Clear(); _returnKey=null;
            Button Make(Control parent,string text,Action action)
            {
                var button=AddButton(parent,ScrollText(text),0,0,154,50,()=>{
                    if (_atlas.IsVisibleInTree() && !OutsideDialog && ReferenceEquals(f,_frame) && _owner.ScrollReady()) action();
                },18);
                button.ClipText=true;
                button.MouseForcePassScrollEvents=false;
                _mapKeys.Add(button);
                return button;
            }
            _atlasNote.Position = new Vector2(28, 65);
            if (encounter)
            {
                foreach(var c in f.Choices)
                    Make(_chart,c.Label,()=>_owner.SendTravel(f,c)).SetMeta("native_value",c.Value);
                _returnKey = Make(_atlas, "关闭", CloseOverlay);
            }
            else
            {
                var backRows = f.Choices.Where(option => option.Value == "70" &&
                    option.Source?.Function == "COM400" && option.Label.Trim().EndsWith("返回", StringComparison.Ordinal)).Take(2).ToArray();
                var back = backRows is [var nativeBack] && f.Choices.Count(c=>c.Value==nativeBack.Value)==1 ? nativeBack : UniqueTravelChoice(f,"COM400","返回");
                _returnKey=Make(_atlas,travel && back!=null?"返回":"关闭",()=>{
                    if (travel && back!=null) _owner.SendTravel(f,back);
                    else if (_owner.ScrollReady()) CloseOverlay();
                });
                if (travel && back!=null) _returnKey.SetMeta("native_value",back.Value);
                if (travel && back != null)
                {
                    var close = Make(_atlas, "关闭", CloseOverlay);
                    close.Size = new Vector2(84, 40);
                    close.Position = new Vector2(14, 64);
                    _atlasNote.Position = new Vector2(106, 65);
                }
                foreach(var tile in region.Tiles.Where(t=>t.Area==here.Area))
                {
                    bool current=tile.Room==here.Room;
                    var candidates=region.Candidates.Where(c=>c.Kind=="exit" && c.Area==tile.Area && c.Room==tile.Room).Take(2).ToArray();
                    NativeChoice? choice=null;
                    if (travel && !current && candidates is [{Unambiguous:true} exit] && (exit.Availability is "not-evaluated" or "gate-accepted-at-sample") &&
                        ObservedExitPlace(region,exit)!=null && exit.Value==tile.Value &&
                        region.Tiles.Count(t=>t.Row==tile.Row && t.Column==tile.Column)==1 &&
                        (uint)exit.ChoiceIndex<(uint)f.Choices.Length && f.Choices[exit.ChoiceIndex].Value==exit.Value && f.Choices[exit.ChoiceIndex].Label==exit.Label && NativeDecision.Allows(f,f.DecisionId!,exit.Value))
                        choice=f.Choices[exit.ChoiceIndex];
                    string name=tile.Name??"未命名";
                    var pin=Make(_chart,current?"此处 · "+name:name,()=>{if (choice!=null) _owner.SendTravel(f,choice);});
                    if (choice is not null)
                    {
                        pin.Name = "ScrollExit_" + candidates[0].ChoiceIndex;
                        pin.SetMeta("native_value",choice.Value);
                    }
                    pin.Disabled=choice==null;
                    pin.TooltipText=current?"当前位置":pin.Disabled?"没有唯一可用出口":"按原生脚本前往 · "+name;
                    _pins.Add((pin,new Vector2(tile.Column,tile.Row)));
                }
            }
            LayoutAtlas(); Refresh();
            if (IsVisibleInTree()) FocusOverlay(false);
        }

        private void LayoutAtlas()
        {
            var size=_atlas.Size;
            _atlasRim.Size=size; _atlasRim.QueueRedraw();
            _atlasTitle.Size=new Vector2(size.X-200,55);
            _atlasNote.Size=new Vector2(size.X-_atlasNote.Position.X-28,34);
            _atlasGrip.Position=size-new Vector2(40,40);
            _chart.Size=size-new Vector2(40,150);
            if (_returnKey!=null) _returnKey.Position=new Vector2(size.X-176,14);
            if (_pins.Count == 0)
            {
                int index = 0;
                foreach (var key in _mapKeys.Where(b => b.GetParent() == _chart))
                    key.Position = _chart.Size * .5f + new Vector2(-166 + index++ * 178, -25);
                return;
            }
            var first=new Vector2(_pins.Min(p=>p.Cell.X),_pins.Min(p=>p.Cell.Y));
            var last=new Vector2(_pins.Max(p=>p.Cell.X),_pins.Max(p=>p.Cell.Y));
            // Project sparse native coordinates independently on both axes. Snap
            // dense neighbours to the nearest unoccupied cell, never a new exit.
            int columns=Math.Max(1,(int)(_chart.Size.X/140));
            int rows=Math.Max(1,(int)(_chart.Size.Y/56));
            while (columns*rows<_pins.Count)
            {
                if (_chart.Size.X/columns > 2*_chart.Size.Y/rows) columns++; else rows++;
            }
            var step=new Vector2(_chart.Size.X/columns,_chart.Size.Y/rows);
            var free=Enumerable.Range(0,columns*rows).Select(i=>new Vector2(i%columns,i/columns)).ToList();
            foreach(var (pin,cell) in _pins)
            {
                var ideal=new Vector2(last.X==first.X ? 0.5f : (cell.X-first.X)/(last.X-first.X),
                    last.Y==first.Y ? 0.5f : (cell.Y-first.Y)/(last.Y-first.Y))*new Vector2(columns-1,rows-1);
                var slot=free.MinBy(p=>((p-ideal)*step).LengthSquared());
                free.Remove(slot);
                pin.Size=step-new Vector2(6,6);
                pin.Position=slot*step+new Vector2(3,3);
            }
        }

        private void TintAtlas()
        {
            var p=CurrentLook;
            foreach(var key in _mapKeys)
            {
                StyleButton(key,new Color(p.ActiveSealBg,1),p.ChromeBorder,p.ActiveText,p.AccentText,radius:8);
                key.AddThemeStyleboxOverride("disabled",Box(new Color(p.ChromeBg,.97f),p.ChromeBorder,1,8));
                key.AddThemeColorOverride("font_disabled_color",p.Muted);
            }
        }
    }
}
