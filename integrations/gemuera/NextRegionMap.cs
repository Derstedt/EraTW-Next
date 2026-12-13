#nullable enable
using System;
using System.Collections.Generic;
using Godot;

namespace EraTW.Next.GEmuera;

// Private presentation data, not route rules or a public transport contract.
internal readonly record struct MapPlace(string Region, int LocalId);
internal enum ExitAccess { Available, Blocked, Unknown }
internal sealed record MapExit(MapPlace Destination, string Name, Vector2 Marker, ExitAccess Access, string Detail);
internal sealed record MapView(string Region, string Location, string Time, string People, IReadOnlyList<MapExit> Exits);

public partial class NextRegionMap : VBoxContainer
{
    private static readonly Color Ink = new("#111f23"), PanelInk = new("#18282e"), Grid = new("#293a3d");
    private static readonly Color Paper = new("#f1e5ca"), Mist = new("#abbfbc"), Copper = new("#e6b87c");
    private static readonly Color Teal = new("#80b9a9"), Muted = new("#809195"), Blocked = new("#d59689");
    private static readonly Vector2 Origin = new(.30f, .67f);
    private readonly Dictionary<MapPlace, (Button Map, Button List)> _controls = new();
    private BoxContainer _layout = null!;
    private Control _chart = null!;
    private ScrollContainer _scroll = null!;
    private VBoxContainer _rows = null!;
    private Label _detail = null!;
    private IReadOnlyList<MapExit> _exits = Array.Empty<MapExit>();
    internal MapPlace? Selection { get; private set; }
    internal bool IsStacked => _layout.Vertical;

    internal void Build(MapView view)
    {
        _exits = view.Exits;
        AddThemeConstantOverride("separation", 12);
        AddChild(Caption("地域图志   /   REGION ATLAS", Copper, 15));
        AddChild(Caption(view.Region, Paper, 37));
        AddChild(Caption($"当前位置 · {view.Location}     {view.Time}     {view.People}", Mist, 17));
        _layout = new BoxContainer { SizeFlagsVertical = SizeFlags.ExpandFill };
        _layout.AddThemeConstantOverride("separation", 16);
        AddChild(_layout);

        _chart = new Control { Name = "RouteChart", ClipContents = true, SizeFlagsHorizontal = SizeFlags.ExpandFill,
            SizeFlagsVertical = SizeFlags.ExpandFill, CustomMinimumSize = new Vector2(0, 220) };
        _layout.AddChild(_chart);
        _chart.Draw += DrawChart;
        _chart.Resized += PlaceMarkers;

        var side = new PanelContainer { CustomMinimumSize = new Vector2(284, 0) };
        side.AddThemeStyleboxOverride("panel", Surface(PanelInk, Grid, 16));
        _layout.AddChild(side);
        var rail = new VBoxContainer();
        rail.AddThemeConstantOverride("separation", 10);
        side.AddChild(rail);
        rail.AddChild(Caption("离开此地", Paper, 22));
        _scroll = new ScrollContainer { HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            FollowFocus = true, SizeFlagsVertical = SizeFlags.ExpandFill };
        rail.AddChild(_scroll);
        _rows = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _rows.AddThemeConstantOverride("separation", 5);
        _scroll.AddChild(_rows);
        foreach (var exit in _exits)
        {
            string key = $"{exit.Destination.Region}_{exit.Destination.LocalId}";
            var marker = Entry($"Map_{key}", exit.Name, exit);
            var row = Entry($"List_{key}", $"{Title(exit.Access)}  ·  {exit.Name}", exit);
            _chart.AddChild(marker);
            _rows.AddChild(row);
            _controls.Add(exit.Destination, (marker, row));
        }

        _detail = Caption("选择地点可查看出口信息，不会移动。", Mist, 16);
        _detail.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        AddChild(_detail);
        Resized += Reflow;
        Reflow();
    }

    private static Label Caption(string text, Color color, int size)
    {
        var label = new Label { Text = text };
        label.AddThemeColorOverride("font_color", color);
        label.AddThemeFontSizeOverride("font_size", size);
        return label;
    }

    internal static StyleBoxFlat Surface(Color color, Color edge, int pad)
    {
        var box = new StyleBoxFlat { BgColor = color, BorderColor = edge,
            ContentMarginLeft = pad, ContentMarginRight = pad, ContentMarginTop = pad, ContentMarginBottom = pad };
        box.SetBorderWidthAll(1);
        box.SetCornerRadiusAll(8);
        return box;
    }

    private Button Entry(string name, string label, MapExit exit)
    {
        var button = new Button { Name = name, Text = label, AccessibilityName = $"{exit.Name}，{Title(exit.Access)}",
            Alignment = HorizontalAlignment.Left };
        button.AddThemeColorOverride("font_color", Paper);
        button.AddThemeColorOverride("font_hover_color", Paper);
        button.AddThemeColorOverride("font_focus_color", Paper);
        button.AddThemeStyleboxOverride("hover", Surface(Grid, Mist, 9));
        button.AddThemeStyleboxOverride("pressed", Surface(Grid, Copper, 9));
        button.AddThemeStyleboxOverride("focus", Surface(new Color(0, 0, 0, 0), Copper, 9));
        button.AddThemeStyleboxOverride("normal", Surface(Ink, Tone(exit.Access), 9));
        button.Pressed += () => Select(exit);
        return button;
    }

    private void Select(MapExit exit)
    {
        Selection = exit.Destination;
        foreach (var item in _exits)
        {
            var pair = _controls[item.Destination];
            var color = item.Destination == Selection ? Copper : Tone(item.Access);
            pair.Map.AddThemeStyleboxOverride("normal", Surface(Ink, color, 9));
            pair.List.AddThemeStyleboxOverride("normal", Surface(Ink, color, 9));
        }
        _detail.Text = $"{exit.Name}   ·   {Title(exit.Access)}   /   {exit.Detail}";
        _chart.QueueRedraw();
    }

    private void Reflow()
    {
        _layout.Vertical = Size.X < 760;
        _chart.CustomMinimumSize = new Vector2(0, _layout.Vertical ? 144 : 220);
        _scroll.CustomMinimumSize = new Vector2(0, _layout.Vertical ? 96 : 0);
        PlaceMarkers();
    }

    private void PlaceMarkers()
    {
        foreach (var exit in _exits)
        {
            var button = _controls[exit.Destination].Map;
            button.Size = button.GetCombinedMinimumSize();
            var point = exit.Marker * _chart.Size - button.Size / 2;
            button.Position = point.Clamp(new Vector2(8, 8),
                new Vector2(Math.Max(8, _chart.Size.X - button.Size.X - 8), Math.Max(8, _chart.Size.Y - button.Size.Y - 8)));
        }
        _chart.QueueRedraw();
    }

    private void DrawChart()
    {
        var size = _chart.Size;
        _chart.DrawRect(new Rect2(Vector2.Zero, size), Ink);
        for (int i = 1; i < 12; i++)
        {
            var x = i * size.X / 12;
            _chart.DrawLine(new Vector2(x, 0), new Vector2(x, size.Y), Grid);
        }
        for (int i = 1; i < 8; i++)
        {
            var y = i * size.Y / 8;
            _chart.DrawLine(new Vector2(0, y), new Vector2(size.X, y), Grid);
        }
        for (int band = 0; band < 6; band++)
        {
            var points = new Vector2[36];
            for (int i = 0; i < points.Length; i++)
            {
                float x = i / (points.Length - 1f);
                var y = .16f + band * .047f + .05f * Mathf.Sin(x * 6 - band * .27f) +
                    .025f * Mathf.Cos(x * 14 + band * .42f);
                points[i] = new Vector2(x, y) * size;
            }
            _chart.DrawPolyline(points, new Color("#36545a"), 1, true);
        }
        foreach (var exit in _exits)
        {
            var end = exit.Marker * size;
            var start = Origin * size;
            var bend = new Vector2(end.X * .6f + start.X * .4f, start.Y);
            var color = exit.Destination == Selection ? Copper : Tone(exit.Access);
            if (exit.Access == ExitAccess.Available)
                _chart.DrawPolyline([start, bend, end], color, 2, true);
            else
            {
                _chart.DrawDashedLine(start, bend, color, 2, 6);
                _chart.DrawDashedLine(bend, end, color, 2, 6);
            }
        }
        _chart.DrawCircle(Origin * size, 17, Copper, false, 2, true);
        _chart.DrawCircle(Origin * size, 6, Copper, true, -1, true);
        _chart.DrawString(GetThemeDefaultFont(), Origin * size + new Vector2(-20, 39), "此处",
            HorizontalAlignment.Left, -1, 16, Paper);
    }

    private static string Title(ExitAccess access) => access switch
    {
        ExitAccess.Available => "可通行", ExitAccess.Blocked => "不可通行", _ => "未确认"
    };
    private static Color Tone(ExitAccess access) => access switch
    {
        ExitAccess.Available => Teal, ExitAccess.Blocked => Blocked, _ => Muted
    };
}
