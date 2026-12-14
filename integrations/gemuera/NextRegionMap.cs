#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;

namespace EraTW.Next.GEmuera;

// Private presentation data, not route rules or a public transport contract.
internal readonly record struct MapPlace(string Region, long LocalId);
internal enum ExitAccess { Available, Blocked, Unknown }
internal sealed record MapExit(MapPlace? Destination, string Name, Vector2? Marker, ExitAccess Access, string Detail, string? CandidateId);
internal sealed record MapLandmark(MapPlace Place, Vector2 Cell, string? Name);
internal sealed record NativeAtlasPlot(Rect2 CellBounds, IReadOnlyList<MapLandmark> Landmarks)
{
    internal static bool Same(NativeAtlasPlot? first, NativeAtlasPlot? second) =>
        first is null ? second is null : second is not null &&
        first.CellBounds == second.CellBounds && first.Landmarks.SequenceEqual(second.Landmarks);
}
internal sealed record AtlasPersonLink(string Id, string Label);
internal sealed record MapView(string Region, string Location, string Time, string People, IReadOnlyList<MapExit> Exits,
    Vector2? Origin = null, bool NativeGeometry = false, NativeAtlasPlot? Plot = null, MapPlace? Current = null,
    IReadOnlyList<AtlasPersonLink>? PeopleLinks = null, int OtherPeople = 0, bool RiverIllustration = false);

public partial class NextRegionMap : VBoxContainer
{
    private static readonly Color Ink = new("#111f23"), PanelInk = new("#18282e"), Grid = new("#293a3d");
    private static readonly Color Paper = new("#f1e5ca"), Mist = new("#abbfbc"), Copper = new("#e6b87c");
    private static readonly Color Teal = new("#80b9a9"), Muted = new("#809195"), Blocked = new("#d59689");
    private static readonly Color DossierPaper = new("#f3e6ca"), DossierInk = new("#232e2b");
    private static readonly Color DossierMuted = new("#4d5348"), DossierEdge = new("#a59773");
    private Vector2? _origin;
    private bool _illustrated;
    private PanelContainer _overview = null!;
    private Button _overviewToggle = null!;
    internal bool OverviewOpen => _overviewToggle.ButtonPressed;
    private Label? _currentLocation;
    private Label _currentContext = null!, _peoplePreview = null!;
    private HBoxContainer _peopleEntries = null!;
    private readonly Dictionary<string, Button> _peopleButtons = new(StringComparer.Ordinal);
    private NativeAtlasPlot? _plot;
    private Button? _focusView, _emptyRouteMenu;
    private Label? _atlasLegend, _selectedLandmark;
    private PanelContainer? _landmarkPaper;
    private bool _nearby;
    private readonly HashSet<MapPlace> _crowded = new();
    private readonly record struct ProjectedMarker(MapPlace Place, Button Button, Rect2 Bounds, bool InView);
    private readonly Dictionary<MapPlace, int> _mapNumbers = new();
    private Color _focusTint = WorkbenchSurface.WorldAccent;

    internal void SetAccent(Color? custom)
    {
        var next = custom ?? Copper;
        if (_focusTint == next) return;
        _focusTint = next;
        if (_chartInk is null) return;
        PaintMapStates(_overviewToggle);
        if (_focusView is not null) PaintMapStates(_focusView);
        if (_emptyRouteMenu is not null) PaintDossierStates(_emptyRouteMenu);
        foreach (var button in _markers.Values) PaintMapStates(button);
        foreach (var button in _candidateRows.Values) PaintDossierStates(button);
        foreach (var button in _peopleButtons.Values) PaintDossierStates(button);
        UpdateSelectionStyles();
    }

    private void PaintMapStates(Button button) =>
        new WorkbenchSurface.ButtonSkin(Ink, Paper, Mist, _focusTint, Grid, 9, 9).Apply(button);

    private void PaintDossierStates(Button button, bool selected = false) =>
        new WorkbenchSurface.ButtonSkin(DossierPaper, DossierInk, DossierMuted, _focusTint, DossierEdge,
            10, 7).Apply(button, selected);

    internal void SetOverview(bool open)
    {
        if (_overviewToggle.ButtonPressed != open)
            _overviewToggle.SetPressedNoSignal(open);
        _overviewToggle.Text = open ? "收起总览" : "打开总览";
        _overview.Visible = open;
        Reflow();
    }

    private bool _nativeGeometry;
    private readonly Dictionary<MapPlace, Button> _markers = new();
    private readonly Dictionary<string, Button> _candidateRows = new(StringComparer.Ordinal);
    private IGrouping<MapPlace, MapExit>[] _destinations = [];
    private MapExit? _selection;
    private IReadOnlyList<MapExit> _visibleExits = Array.Empty<MapExit>();
    private BoxContainer _layout = null!;
    private Control _chart = null!, _chartInk = null!;
    private TextureRect _chartBackdrop = null!;
    private ScrollContainer _scroll = null!;
    private VBoxContainer _rows = null!;
    private Label _detail = null!;
    internal MapPlace? Selection => _selection?.Destination;
    internal bool IsStacked => _layout.Vertical;
    internal event Action<string?>? CandidateSelected;
    internal event Action<Button>? OriginalExitMenuRequested;
    internal event Action<string, Button>? PersonRequested;
    internal event Action? PersonFocusWithdrawn;
    private bool NoObservedExitOptions => _nativeGeometry && _visibleExits.Count == 0;

    internal void Build(MapView view)
    {
        _visibleExits = view.Exits;
        _origin = view.NativeGeometry ? view.Origin : new Vector2(.30f, .67f);
        _nativeGeometry = view.NativeGeometry;
        _plot = view.Plot;
        _destinations = view.Exits.Where(exit => exit.Destination is not null && exit.Marker is not null &&
            (!view.NativeGeometry || exit.Marker != _origin))
            .GroupBy(exit => exit.Destination!.Value)
            .Where(group => !view.NativeGeometry || group.Select(exit => exit.Marker).Distinct().Count() == 1)
            .ToArray();
        if (view.NativeGeometry)
        {
            // A graphic cell shared by different places offers no safe single
            // chart action. The original list is independent and stays intact.
            _destinations = _destinations.GroupBy(group => group.First().Marker)
                .Where(group => group.Count() == 1).Select(group => group.Single()).ToArray();
            for (int i = 0; i < _destinations.Length; i++) _mapNumbers.Add(_destinations[i].Key, i + 1);
        }
        AddThemeConstantOverride("separation", 10);
        var captionPlate = new PanelContainer { Name = "AtlasTitlePlate" };
        captionPlate.AddThemeStyleboxOverride("panel", Surface(Ink, Grid, 7));
        AddChild(captionPlate);
        var masthead = new HBoxContainer();
        masthead.AddThemeConstantOverride("separation", 12);
        captionPlate.AddChild(masthead);
        var mastheadText = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        masthead.AddChild(mastheadText);
        var title = Caption(view.Region, Paper, 30);
        title.ClipText = true;
        title.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
        title.TooltipText = view.Region;
        mastheadText.AddChild(title);
        _currentContext = Caption("", Mist, 16);
        _currentContext.Name = "AtlasCurrentContext";
        _currentContext.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        mastheadText.AddChild(_currentContext);
        _overviewToggle = new Button
        {
            Name = "AtlasOverviewToggle", Text = "打开总览", ToggleMode = true,
            SizeFlagsVertical = SizeFlags.ShrinkCenter,
            TooltipText = "显示或隐藏人物和出口，不推进游戏。"
        };
        PaintMapStates(_overviewToggle);
        _overviewToggle.Toggled += open =>
        {
            SetOverview(open);
        };
        masthead.AddChild(_overviewToggle);
        _layout = new BoxContainer { SizeFlagsVertical = SizeFlags.ExpandFill };
        _layout.AddThemeConstantOverride("separation", 16);
        AddChild(_layout);

        _chart = new Control { Name = "RouteChart", ClipContents = true, SizeFlagsHorizontal = SizeFlags.ExpandFill,
            SizeFlagsVertical = SizeFlags.ExpandFill, CustomMinimumSize = new Vector2(0, 220) };
        _layout.AddChild(_chart);
        _chart.Draw += () => _chart.DrawRect(new Rect2(Vector2.Zero, _chart.Size), Ink);
        _chartBackdrop = new TextureRect { Name = "AtlasSceneImage", Visible = false, MouseFilter = MouseFilterEnum.Ignore,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize, StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            Modulate = new Color(1, 1, 1, .18f) };
        _chartBackdrop.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _chart.AddChild(_chartBackdrop);
        if (view.RiverIllustration && ResourceLoader.Exists("res://Next/art/river-scroll.png") &&
            GD.Load<Texture2D>("res://Next/art/river-scroll.png") is { } painting)
        {
            _illustrated = true;
            var illustratedPaper = new TextureRect
            {
                Name = "AtlasIllustratedPaper", Texture = painting, MouseFilter = MouseFilterEnum.Ignore,
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered
            };
            illustratedPaper.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
            _chart.AddChild(illustratedPaper);
        }
        // The artwork lives on the stage, not inside an opaque surrounding
        // workbench. The frame is decorative and never participates in hit tests.
        var frame = new Panel { Name = "AtlasStageFrame", MouseFilter = MouseFilterEnum.Ignore };
        var rim = Surface(Colors.Transparent, new Color("#be9b66"), 0);
        rim.SetBorderWidthAll(2);
        rim.SetCornerRadiusAll(3);
        frame.AddThemeStyleboxOverride("panel", rim);
        _chart.AddChild(frame);
        frame.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _chartInk = new Control { MouseFilter = MouseFilterEnum.Ignore };
        _chartInk.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _chartInk.Draw += DrawChart;
        _chart.AddChild(_chartInk);
        _chart.Resized += PlaceMarkers;
        if (view.NativeGeometry && _origin is not null)
        {
            _currentLocation = Caption("当前位置", Paper, 15);
            _currentLocation.Name = "NativeCurrentLocation";
            _currentLocation.AddThemeColorOverride("font_outline_color", Ink);
            _currentLocation.AddThemeConstantOverride("outline_size", 5);
            _currentLocation.MouseFilter = MouseFilterEnum.Ignore;
            _chart.AddChild(_currentLocation);
        }


        var side = _overview = new PanelContainer
        {
            Name = "AtlasOverview", Visible = false, CustomMinimumSize = new Vector2(304, 0)
        };
        side.AddThemeStyleboxOverride("panel", Surface(DossierPaper, DossierEdge, 13));
        _layout.AddChild(side);
        var rail = new VBoxContainer();
        rail.AddThemeConstantOverride("separation", 7);
        side.AddChild(rail);
        var localTitle = Caption(view.Location, DossierInk, 22);
        localTitle.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        rail.AddChild(localTitle);
        _peoplePreview = Caption("", DossierMuted, 15);
        _peoplePreview.Name = "AtlasPeoplePreview";
        _peoplePreview.ClipText = true;
        _peoplePreview.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
        _peoplePreview.MaxLinesVisible = 1;
        _peoplePreview.MouseFilter = MouseFilterEnum.Ignore;
        rail.AddChild(_peoplePreview);
        _peopleEntries = new HBoxContainer { Name = "AtlasPeopleEntries" };
        _peopleEntries.AddThemeConstantOverride("separation", 6);
        rail.AddChild(_peopleEntries);
        UpdateObservedContext(view);
        rail.AddChild(Caption("出口", DossierInk, 19));
        _scroll = new ScrollContainer { HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            FollowFocus = true, SizeFlagsVertical = SizeFlags.ExpandFill };
        rail.AddChild(_scroll);
        _rows = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _rows.AddThemeConstantOverride("separation", 5);
        _scroll.AddChild(_rows);
        if (NoObservedExitOptions)
        {
            _scroll.Hide();
            var explanation = Caption("还没有观察到出口选项。可到原生菜单查看。", DossierInk, 16);
            explanation.Name = "AtlasNoObservedExits";
            explanation.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            rail.AddChild(explanation);
            var entry = _emptyRouteMenu = new Button
            {
                Name = "AtlasOpenOriginalMenu", Text = "打开原生菜单",
                SizeFlagsHorizontal = SizeFlags.ShrinkBegin,
                TooltipText = "仅打开同一原生菜单，不提交游戏选项。"
            };
            PaintDossierStates(entry);
            entry.Pressed += () => OriginalExitMenuRequested?.Invoke(entry);
            rail.AddChild(entry);
        }
        // Action identity is independent of geometry. Rows for missing or
        // repeated IDs remain visible, but they cannot be selected as actions.
        var unique = view.Exits.Where(exit => !string.IsNullOrWhiteSpace(exit.CandidateId))
            .GroupBy(exit => exit.CandidateId!, StringComparer.Ordinal)
            .Where(group => group.Count() == 1).Select(group => group.Key).ToHashSet(StringComparer.Ordinal);
        for (int i = 0; i < view.Exits.Count; i++)
        {
            var exit = view.Exits[i];
            if (exit.CandidateId is not { } id || !unique.Contains(id))
            {
                var uncertain = Caption($"{exit.Name}  ·  无法区分，请用原生菜单", DossierInk, 16);
                uncertain.Name = $"UnresolvedExit_{i}";
                uncertain.AutowrapMode = TextServer.AutowrapMode.WordSmart;
                _rows.AddChild(uncertain);
                continue;
            }
            string prefix = exit.Destination is { } destination && _mapNumbers.TryGetValue(destination, out int number)
                ? $"{number:D2}  " : "";
            var row = Entry($"List_{id}", $"{prefix}{Title(exit.Access)}  ·  {exit.Name}", exit);
            row.ClipText = true;
            row.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
            row.TooltipText = $"{exit.Name} · {Title(exit.Access)}";
            PaintDossierStates(row);
            row.Pressed += () => Select(exit);
            _rows.AddChild(row);
            _candidateRows.Add(id, row);
        }

        foreach (var place in _destinations)
        {
            var first = place.First();
            var count = place.Count();
            var marker = Entry($"Map_{place.Key.Region}_{place.Key.LocalId}",
                view.NativeGeometry ? $"{_mapNumbers[place.Key]:D2}" :
                count == 1 ? first.Name : $"{first.Name}  ·  {count} 条路线", first);
            if (view.NativeGeometry)
            {
                marker.CustomMinimumSize = new Vector2(42, 41);
                marker.Alignment = HorizontalAlignment.Center;
                marker.TooltipText = count == 1 ? first.Name : $"{first.Name} · 多个原生候选，查看列表";
            }
            marker.AccessibilityName = count == 1 ? marker.AccessibilityName : $"{first.Name}，{count} 条路线，查看列表";
            marker.Pressed += () =>
            {
                var known = place.Where(exit => exit.CandidateId is { } id && unique.Contains(id)).ToArray();
                if (!OverviewOpen)
                {
                    SetOverview(true);
                    _overviewToggle.GrabFocus();
                }
                if (count == 1 && known.Length == 1) Select(known[0]);
                else if (known.Length > 0) _candidateRows[known[0].CandidateId!].GrabFocus();
                else _detail.Text = "无法区分这里的行动，请用原生菜单。";
            };
            _chart.AddChild(marker);
            _markers.Add(place.Key, marker);
        }

        if (view.NativeGeometry)
        {
            _landmarkPaper = new PanelContainer { Visible = false, MouseFilter = MouseFilterEnum.Ignore };
            _landmarkPaper.AddThemeStyleboxOverride("panel", Surface(Ink, Copper, 5));
            _selectedLandmark = Caption("", Paper, 15);
            _selectedLandmark.Name = "SelectedAtlasLandmark";
            _selectedLandmark.MouseFilter = MouseFilterEnum.Ignore;
            _landmarkPaper.AddChild(_selectedLandmark);
            _chart.AddChild(_landmarkPaper);

            var keyPlate = new PanelContainer { Name = "AtlasKeyPlate" };
            keyPlate.AddThemeStyleboxOverride("panel", Surface(Ink, Grid, 5));
            AddChild(keyPlate);
            var viewTools = new HBoxContainer();
            viewTools.AddThemeConstantOverride("separation", 12);
            keyPlate.AddChild(viewTools);
            _atlasLegend = Caption(AtlasLegend(), Mist, 14);
            _atlasLegend.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            _atlasLegend.SizeFlagsHorizontal = SizeFlags.ExpandFill;
            viewTools.AddChild(_atlasLegend);
            if (_plot is not null && _origin is not null)
            {
                _focusView = new Button
                {
                    Name = "AtlasFocus", Text = "查看附近", ToggleMode = true,
                    TooltipText = "只改变地图视图；不会改变出口或推进游戏。",
                };
                PaintMapStates(_focusView);
                _focusView.Toggled += nearby =>
                {
                    _nearby = nearby;
                    _focusView.Text = nearby ? "返回全图" : "查看附近";
                    _atlasLegend.Text = AtlasLegend();
                    PlaceMarkers();
                };
                viewTools.AddChild(_focusView);
            }
        }
        _detail = Caption("选择路线可查看出口信息，不会移动。", DossierInk, 16);
        _detail.Name = "ExitDetail";
        _detail.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        _detail.Visible = !NoObservedExitOptions;
        rail.AddChild(_detail);
        Resized += Reflow;
        Reflow();
    }

    internal void UpdateObservedContext(MapView view)
    {
        var text = $"当前位置 · {view.Location}     {view.Time}";
        if (_currentContext.Text != text) _currentContext.Text = text;
        var links = view.PeopleLinks ?? [];
        var caption = view.OtherPeople > 0 ? $"同场人物 · 另 {view.OtherPeople} 位" : "同场人物";
        if (_peoplePreview.Text != caption) _peoplePreview.Text = caption;
        foreach (var id in _peopleButtons.Keys.Where(id => !links.Any(link => link.Id == id)).ToArray())
        {
            var old = _peopleButtons[id];
            if (old.HasFocus()) PersonFocusWithdrawn?.Invoke();
            _peopleButtons.Remove(id);
            _peopleEntries.RemoveChild(old);
            old.QueueFree();
        }
        _peoplePreview.Visible = _peopleEntries.Visible = links.Count > 0;
        for (int i = 0; i < links.Count; ++i)
        {
            var link = links[i];
            if (!_peopleButtons.TryGetValue(link.Id, out var button))
            {
                button = new Button { ClipText = true, Alignment = HorizontalAlignment.Left,
                    TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis,
                    SizeFlagsHorizontal = SizeFlags.ExpandFill };
                PaintDossierStates(button);
                button.Pressed += () =>
                {
                    if (_peopleButtons.GetValueOrDefault(link.Id) == button && button.IsVisibleInTree())
                        PersonRequested?.Invoke(link.Id, button);
                };
                _peopleButtons.Add(link.Id, button);
                _peopleEntries.AddChild(button);
            }
            if (button.GetIndex() != i) _peopleEntries.MoveChild(button, i);
            if (button.Text != link.Label)
            {
                button.Text = link.Label;
                button.AccessibilityName = "查看 " + link.Label;
                button.TooltipText = $"查看 {link.Label}（不切换互动目标）";
            }
        }
    }

    private string AtlasLegend() => (_illustrated ? "绘卷为插画 · " : "") + (_plot is null
        ? (NoObservedExitOptions ? "位置来自原生观察；当前没有格位资料。" : "尚无原生格位；仍可查看列表。") :
        _crowded.Count > 0 ? "部分地点过密 · 请从出口清单选择" :
        _nearby ? "当前位置附近 · 所有出口仍在清单" : "格位为原生观测，插画不表示路线或距离");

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
        PaintMapStates(button);
        button.AddThemeStyleboxOverride("normal", Surface(Ink, Tone(exit.Access), 9));
        return button;
    }

    internal void SetObservedBackdrop(Texture2D? image, float opacity)
    {
        if (!ReferenceEquals(_chartBackdrop.Texture, image))
        {
            _chartBackdrop.Texture = image;
            _chartBackdrop.Visible = image is not null;
        }
        _chartBackdrop.SelfModulate = new Color(1, 1, 1, opacity);
    }

    internal bool FocusExitRow(string id)
    {
        if (!_candidateRows.TryGetValue(id, out var row) || !row.IsVisibleInTree() || row.Disabled)
            return false;
        row.GrabFocus();
        return row.HasFocus();
    }

    internal void ClearSelection()
    {
        _selection = null;
        UpdateSelectionStyles();
        _detail.Text = "选择路线可查看出口信息，不会移动。";
    }

    private void Select(MapExit exit)
    {
        _selection = exit;
        UpdateSelectionStyles();
        _detail.Text = $"{exit.Name}   ·   {Title(exit.Access)}   /   {exit.Detail}";
        CandidateSelected?.Invoke(exit.CandidateId);
    }

    private void UpdateSelectionStyles()
    {
        foreach (var place in _destinations)
            _markers[place.Key].AddThemeStyleboxOverride("normal",
                Surface(Ink, place.Key == Selection ? Copper : Tone(RouteTone(place)), 9));
        foreach (var item in _visibleExits)
            if (item.CandidateId is { } id && _candidateRows.TryGetValue(id, out var row))
                PaintDossierStates(row, id == _selection?.CandidateId);
        PlaceSelectedLandmark();
        _chartInk.QueueRedraw();
    }

    private void Reflow()
    {
        _layout.Vertical = Size.X < 760;
        bool compactUncharted = _layout.Vertical && NoObservedExitOptions && _plot is null && OverviewOpen;
        // The only useful action precedes scenery on a narrow, empty map.
        // Live atlas layouts still keep the plotted chart first.
        int chartIndex = compactUncharted ? 1 : 0;
        if (_chart.GetIndex() != chartIndex) _layout.MoveChild(_chart, chartIndex);
        _chart.CustomMinimumSize = new Vector2(0, _layout.Vertical
            ? (compactUncharted ? 104 : OverviewOpen ? 172 : 265) : OverviewOpen ? 275 : 350);
        _scroll.CustomMinimumSize = new Vector2(0, _layout.Vertical ? 96 : 0);
        PlaceMarkers();
    }

    private Vector2 ChartPoint(Vector2 coordinate)
    {
        var size = _chart.Size;
        if (_plot is not { } plot) return coordinate * size;
        var bounds = plot.CellBounds;
        var drawable = new Vector2(Math.Max(1, size.X - 148), Math.Max(1, size.Y - 76));
        float scale = Math.Min(drawable.X / Math.Max(1, bounds.Size.X),
            drawable.Y / Math.Max(1, bounds.Size.Y));
        if (_nearby && _origin is { } origin)
            return size * .5f + (coordinate - origin) * (scale * 2);
        return size * .5f + (coordinate - bounds.GetCenter()) * scale;
    }

    private void PlaceMarkers()
    {
        var placements = new ProjectedMarker[_destinations.Length];
        var viewport = new Rect2(Vector2.Zero, _chart.Size);
        for (int i = 0; i < placements.Length; i++)
        {
            var place = _destinations[i];
            var button = _markers[place.Key];
            button.Size = button.GetCombinedMinimumSize();
            var projected = ChartPoint(place.First().Marker!.Value) - button.Size / 2;
            var bounds = new Rect2(_nearby ? projected : ClipToChart(projected, button.Size), button.Size);
            placements[i] = new(place.Key, button, bounds, !_nearby || viewport.Encloses(bounds));
        }

        _crowded.Clear();
        if (_nativeGeometry)
        {
            // Use actual screen-space hit bounds. Different native cells can
            // project to the same pixels; z-order must never choose an exit.
            const int maximumInteractiveMarkers = 256;
            var byLeft = placements.Where(marker => marker.InView).OrderBy(marker => marker.Bounds.Position.X).ToArray();
            if (byLeft.Length > maximumInteractiveMarkers)
            {
                foreach (var marker in byLeft) _crowded.Add(marker.Place);
            }
            else
            {
                for (int i = 0; i < byLeft.Length; i++)
                {
                    for (int j = i + 1; j < byLeft.Length &&
                        byLeft[j].Bounds.Position.X < byLeft[i].Bounds.End.X; j++)
                    {
                        if (!byLeft[i].Bounds.Intersects(byLeft[j].Bounds)) continue;
                        _crowded.Add(byLeft[i].Place);
                        _crowded.Add(byLeft[j].Place);
                    }
                }
            }
        }
        foreach (var marker in placements)
        {
            bool crowded = _crowded.Contains(marker.Place);
            bool visible = marker.InView && !crowded;
            if (!visible && marker.Button.HasFocus())
            {
                var row = crowded ? _visibleExits.Where(exit => exit.Destination == marker.Place)
                    .Select(exit => exit.CandidateId is { } id ? _candidateRows.GetValueOrDefault(id) : null)
                    .FirstOrDefault(candidate => candidate is not null) : null;
                if (row?.IsVisibleInTree() == true) row.GrabFocus();
                else (_focusView ?? _overviewToggle).GrabFocus();
            }
            marker.Button.FocusMode = visible ? FocusModeEnum.All : FocusModeEnum.None;
            marker.Button.Visible = visible;
            marker.Button.Position = marker.Bounds.Position;
        }
        if (_atlasLegend is { } legend) legend.Text = AtlasLegend();
        if (_currentLocation is { } current && _origin is { } origin)
        {
            current.Size = current.GetCombinedMinimumSize();
            current.Position = ClipToChart(ChartPoint(origin) + new Vector2(-current.Size.X * .5f, -34), current.Size);
        }
        PlaceSelectedLandmark();
        _chartInk.QueueRedraw();
    }

    private void PlaceSelectedLandmark()
    {
        if (_landmarkPaper is not { } paper || _selectedLandmark is not { } label) return;
        if (_plot is not { } plot || _selection is not { Destination: { } place, Marker: { } cell } ||
            !_markers.TryGetValue(place, out var marker) || !marker.Visible ||
            plot.Landmarks.Where(observed => observed.Place == place && observed.Cell == cell)
                .Take(2).ToArray() is not [{ Name: { } source }])
        {
            paper.Hide();
            return;
        }
        var name = source.Trim();
        if (name.Length is 0 or > 36 || name.Any(c => char.IsControl(c) || c is '\u2028' or '\u2029' ||
            char.GetUnicodeCategory(c) == System.Globalization.UnicodeCategory.Format))
        {
            paper.Hide();
            return;
        }
        label.Text = name;
        var size = paper.GetCombinedMinimumSize();
        var pin = marker.GetRect();
        const float gap = 5;
        var center = pin.GetCenter();
        Vector2[] positions =
        [
            new(center.X - size.X / 2, pin.End.Y + gap),
            new(center.X - size.X / 2, pin.Position.Y - size.Y - gap),
            new(pin.End.X + gap, center.Y - size.Y / 2),
            new(pin.Position.X - size.X - gap, center.Y - size.Y / 2),
        ];
        var chartBounds = new Rect2(Vector2.Zero, _chart.Size).Grow(-5);
        foreach (var position in positions)
        {
            var bounds = new Rect2(position, size);
            if (!chartBounds.Encloses(bounds) ||
                (_currentLocation is { Visible: true } current && bounds.Intersects(current.GetRect().Grow(3))) ||
                _markers.Values.Any(other => other.Visible && bounds.Intersects(other.GetRect().Grow(3))))
                continue;
            paper.Position = position;
            paper.Size = size;
            paper.Show();
            return;
        }
        paper.Hide(); // Never let an annotation win over usable markers.
    }

    private Vector2 ClipToChart(Vector2 location, Vector2 content) => location.Clamp(new(8, 8),
        new Vector2(Math.Max(8, _chart.Size.X - content.X - 8), Math.Max(8, _chart.Size.Y - content.Y - 8)));

    private void DrawChart()
    {
        // A current backdrop is still useful, but no coordinates means
        // there is no chart to draw in this empty-route state.
        if (NoObservedExitOptions && _plot is null) return;
        var size = _chart.Size;
        for (int i = 1; !_illustrated && i < 12; i++)
        {
            var x = i * size.X / 12;
            _chartInk.DrawLine(new Vector2(x, 0), new Vector2(x, size.Y), Grid);
        }
        for (int i = 1; !_illustrated && i < 8; i++)
        {
            var y = i * size.Y / 8;
            _chartInk.DrawLine(new Vector2(0, y), new Vector2(size.X, y), Grid);
        }
        if (_nativeGeometry)
        {
            // The producer provided original map cells, not terrain or
            // connected edges. Draw non-action landmarks without inventing them.
            if (_plot is { } plot)
                foreach (var landmark in plot.Landmarks)
                    if (landmark.Cell != _origin && (_crowded.Contains(landmark.Place) ||
                        !_destinations.Any(group => group.First().Marker == landmark.Cell)))
                        _chartInk.DrawCircle(ChartPoint(landmark.Cell), 4,
                            landmark.Place == Selection ? Copper : Mist, false, 1, true);
            if (_origin is { } here)
            {
                if (_illustrated) _chartInk.DrawCircle(ChartPoint(here), 16, Ink, false, 4, true);
                _chartInk.DrawCircle(ChartPoint(here), 14, Copper, false, 2, true);
                _chartInk.DrawCircle(ChartPoint(here), 5, Copper);
            }
            return;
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
            _chartInk.DrawPolyline(points, new Color("#36545a"), 1, true);
        }
        if (_origin is not { } origin) return;
        // H04 observes marker coordinates, not route polylines.
        foreach (var place in _destinations)
        {
            var end = place.First().Marker!.Value * size;
            var start = origin * size;
            var bend = new Vector2(end.X * .6f + start.X * .4f, start.Y);
            var access = place.Key == Selection ? _selection!.Access : RouteTone(place);
            var color = place.Key == Selection ? Copper : Tone(access);
            if (access == ExitAccess.Available)
                _chartInk.DrawPolyline([start, bend, end], color, 2, true);
            else
            {
                _chartInk.DrawDashedLine(start, bend, color, 2, 6);
                _chartInk.DrawDashedLine(bend, end, color, 2, 6);
            }
        }
        _chartInk.DrawCircle(origin * size, 17, Copper, false, 2, true);
        _chartInk.DrawCircle(origin * size, 6, Copper, true, -1, true);
        _chartInk.DrawString(GetThemeDefaultFont(), origin * size + new Vector2(-20, 39), "此处",
            HorizontalAlignment.Left, -1, 16, Paper);
    }

    private static ExitAccess RouteTone(IEnumerable<MapExit> exits) =>
        exits.Any(exit => exit.Access == ExitAccess.Available) ? ExitAccess.Available :
        exits.Any(exit => exit.Access == ExitAccess.Unknown) ? ExitAccess.Unknown : ExitAccess.Blocked;

    private static string Title(ExitAccess access) => access switch
    {
        ExitAccess.Available => "可通行", ExitAccess.Blocked => "不可通行", _ => "未确认"
    };
    private static Color Tone(ExitAccess access) => access switch
    {
        ExitAccess.Available => Teal, ExitAccess.Blocked => Blocked, _ => Muted
    };
}
