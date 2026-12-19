#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextPeopleStudy : Control
{
    private readonly Guid _sampleSession = Guid.NewGuid();
    private static readonly SeenPerson FerryKeeper = new("ferry", "青岚", "守渡人", "守在河边，等雾散去。");
    private static readonly SeenPerson Traveller = new("traveller", "青岚", "旅人", null);
    private static readonly SeenPerson Scribe = new("scribe", "携灯的抄书人，在山路尽头等风停的人", "来访", "手里有一盏纸灯。");
    private NextPeoplePanel _panel = null!;

    public override void _Ready()
    {
        GetWindow().ContentScaleMode = Window.ContentScaleModeEnum.Disabled;
        GetWindow().Title = "EraTW-Next · 原创人物查看";
        GetWindow().MinSize = new Vector2I(640, 480);
        var background = new ColorRect { Color = new Color("#101a1e"), MouseFilter = MouseFilterEnum.Ignore };
        background.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        AddChild(background);
        var inset = new MarginContainer
        {
            Theme = new Theme { DefaultFont = new SystemFont
                { FontNames = ["Noto Sans CJK SC", "Microsoft YaHei UI", "Noto Sans"] }, DefaultFontSize = 17 }
        };
        inset.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        foreach (var edge in new[] { "top", "bottom", "left", "right" })
            inset.AddThemeConstantOverride("margin_" + edge, 22);
        AddChild(inset);
        var shell = new VBoxContainer();
        shell.AddThemeConstantOverride("separation", 12);
        inset.AddChild(shell);
        shell.AddChild(new Label { Text = "ERA / TW   ·   原创人物样例   /   不连接游戏" });
        var scroll = new ScrollContainer { SizeFlagsVertical = SizeFlags.ExpandFill, FollowFocus = true,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled };
        shell.AddChild(scroll);
        _panel = new NextPeoplePanel { SizeFlagsHorizontal = SizeFlags.ExpandFill, SizeFlagsVertical = SizeFlags.ExpandFill };
        scroll.AddChild(_panel);
        _panel.Build();
        _panel.Present(_sampleSession, [FerryKeeper, Traveller, Scribe], FerryKeeper.Id);
        if (Array.IndexOf(OS.GetCmdlineUserArgs(), "--next-people-check") >= 0) _ = CheckStudy();
    }

    private async Task CheckStudy()
    {
        static void Expect(bool ok, string failure) { if (!ok) throw new InvalidOperationException(failure); }
        async Task LayoutAt(Vector2I size)
        {
            GetWindow().Size = size;
            for (int i=0; i<4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        try
        {
            await LayoutAt(new(1280,720));
            var a = _panel.Entry(FerryKeeper.Id);
            var point = a.GetGlobalRect().GetCenter();
            foreach (bool down in new[] {true,false})
                GetWindow().PushInput(new InputEventMouseButton
                    { ButtonIndex = MouseButton.Left, Position = point, Pressed = down }, true);
            Expect(!_panel.IsStacked && _panel.InspectedId == FerryKeeper.Id, "Wide pointer did not select the keeper.");
            await LayoutAt(new(720,600));
            var b = _panel.Entry(Traveller.Id);
            b.GrabFocus();
            foreach (bool down in new[] {true,false})
                GetWindow().PushInput(new InputEventKey { Keycode=Key.Enter, Pressed=down },true);
            Expect(_panel.IsStacked && _panel.InspectedId == Traveller.Id &&
                _panel.VisibleStateText == "未观察到状态" && _panel.TargetText.Contains("守渡人"),
                $"Unexpected compact inspection: stacked={_panel.IsStacked}, id={_panel.InspectedId}, " +
                $"state={_panel.VisibleStateText}, target={_panel.TargetText}, focus={b.HasFocus()}, size={_panel.Size}, viewport={GetViewportRect().Size}.");
            _panel.Present(_sampleSession, [Traveller, Scribe, FerryKeeper], FerryKeeper.Id);
            Expect(_panel.InspectedId == Traveller.Id && b.HasFocus() && b.GetIndex() == 0, "Reordering lost identity or focus.");
            _panel.Present(_sampleSession, [Scribe, FerryKeeper], FerryKeeper.Id);
            Expect(_panel.InspectedId is null && _panel.FocusAnchor.HasFocus() && NextBridge.Latest is null,
                "Departed actor was silently substituted, lost focus, or consumed a wait.");
            _panel.Entry(Scribe.Id).EmitSignal(Button.SignalName.Pressed);
            Expect(_panel.InspectedName == Scribe.Name, "Full name was not available after inspection.");
            _panel.Present(Guid.NewGuid(), [FerryKeeper, Traveller], null);
            Expect(_panel.InspectedId is null && _panel.TargetText.EndsWith("未确认"), "New sessions reused old inspection.");
            GD.Print("ERATW_PEOPLE_STUDY:PASS pointer=true keyboard=true sameNamesDistinct=true reorderRetained=true departureRestoresFocus=true unknownPreserved=true newSessionClears=true noVM=true");
            GetTree().Quit();
        }
        catch (Exception error)
        {
            GD.PushError($"ERATW_PEOPLE_STUDY:FAIL {error}");
            GetTree().Quit(1);
        }
    }
}
