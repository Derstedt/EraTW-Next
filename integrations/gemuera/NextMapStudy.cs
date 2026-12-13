#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

/// <summary>Original U03 map preview only. Does not open a game or consume native input.</summary>
public partial class NextMapStudy : Control
{
    private static readonly MapPlace UpperFord = new("upper", 7);
    private static readonly MapPlace LowerFord = new("lower", 7);
    private NextRegionMap _map = null!;

    public override void _Ready()
    {
        // Use actual window dimensions, as the reading host does.
        GetWindow().ContentScaleMode = Window.ContentScaleModeEnum.Disabled;
        GetWindow().Title = "EraTW-Next · 原创地图样板";
        GetWindow().MinSize = new Vector2I(640, 480);
        var background = new ColorRect { Color = new Color("#0f181d"), MouseFilter = MouseFilterEnum.Ignore };
        background.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        AddChild(background);
        var inset = new MarginContainer();
        inset.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        foreach (var edge in new[] { "top", "bottom", "left", "right" })
            inset.AddThemeConstantOverride("margin_" + edge, 26);
        inset.Theme = new Theme
        {
            DefaultFont = new SystemFont { FontNames = ["Noto Sans CJK SC", "Microsoft YaHei UI", "Noto Sans"] },
            DefaultFontSize = 17
        };
        AddChild(inset);
        var layout = new VBoxContainer();
        layout.AddThemeConstantOverride("separation", 15);
        inset.AddChild(layout);
        var tag = new Label { Text = "ERA / TW   ·   W1 客户端研究     ｜     原创样例 · 不连接游戏" };
        tag.AddThemeColorOverride("font_color", new Color("#a8b6b1"));
        layout.AddChild(tag);
        _map = new NextRegionMap { Name = "RegionMap", SizeFlagsVertical = SizeFlags.ExpandFill };
        var scroll = new ScrollContainer { SizeFlagsVertical = SizeFlags.ExpandFill, FollowFocus = true,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled };
        layout.AddChild(scroll);
        _map.SizeFlagsHorizontal = SizeFlags.ExpandFill;
        scroll.AddChild(_map);
        _map.Build(new("青雾河谷", "闻雨渡", "暮前 · 16:20", "同场：守渡人（样例）",
        [
            new(UpperFord, "上谷 · 望潮桥", new(.51f, .39f), ExitAccess.Available, "样例路径。这里只查看，不结算。", "upper_7"),
            new(LowerFord, "下谷 · 白石桥", new(.76f, .74f), ExitAccess.Unknown, "尚不确认能否通行；接入游戏后保留原生入口。", "lower_7"),
            new(new MapPlace("upper", 9), "北坡 · 栈道", new(.77f, .28f), ExitAccess.Blocked, "样例中的断桥。", "upper_9")
        ]));
        if (Array.IndexOf(OS.GetCmdlineUserArgs(), "--next-map-check") >= 0) _ = CheckStudy();
    }

    private async Task LayoutAt(Vector2I size)
    {
        GetWindow().Size = size;
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
    }

    private async Task CheckStudy()
    {
        try
        {
            Button Control(string name) => FindChild(name, true, false) as Button ??
                throw new InvalidOperationException($"Missing {name}.");
            void Require(bool ok, string failure) { if (!ok) throw new InvalidOperationException(failure); }

            await LayoutAt(new(1280, 720));
            Require(!_map.IsStacked, "A wide window should keep the exit list beside the chart.");
            var marker = Control("Map_upper_7");
            var point = marker.GetGlobalRect().GetCenter();
            GetWindow().PushInput(new InputEventMouseButton { ButtonIndex = MouseButton.Left, Position = point, Pressed = true }, true);
            GetWindow().PushInput(new InputEventMouseButton { ButtonIndex = MouseButton.Left, Position = point, Pressed = false }, true);
            Require(_map.Selection == UpperFord, "Pointer did not select the visible map marker.");
            await LayoutAt(new(720, 600));
            Require(_map.IsStacked, $"720×600 should stack the chart and exits, not scale a wide viewport (logical width={GetViewportRect().Size.X}).");
            var row = Control("List_lower_7");
            row.GrabFocus();
            GetWindow().PushInput(new InputEventKey { Keycode = Key.Enter, Pressed = true }, true);
            GetWindow().PushInput(new InputEventKey { Keycode = Key.Enter, Pressed = false }, true);
            Require(row.HasFocus() && _map.Selection == LowerFord && NextBridge.Latest is null,
                "Keyboard selection crossed a region or touched native state.");
            Require(GetGlobalRect().Encloses(_map.GetGlobalRect()),
                $"Compact map should fit the 720×600 preview: map={_map.GetGlobalRect()}, window={GetGlobalRect()}.");
            await LayoutAt(new(1280, 720));
            Require(!_map.IsStacked && row.HasFocus() && _map.Selection == LowerFord,
                "Restoring a wide window lost the layout, selection or focused exit.");
            GD.Print("ERATW_MAP_STUDY:PASS pointer=true keyboard=true sameLocalIdDistinct=true noVM=true compact=true restored=true");
            GetTree().Quit();
        }
        catch (Exception error)
        {
            GD.PushError($"ERATW_MAP_STUDY:FAIL {error}");
            GetTree().Quit(1);
        }
    }
}
