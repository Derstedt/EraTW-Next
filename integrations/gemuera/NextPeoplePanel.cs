#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Globalization;
using Godot;

namespace EraTW.Next.GEmuera;

// Private, read-only view models. Identity is supplied by the observation producer.
internal sealed record PersonRelationships(long? Affection, long? Trust);
internal sealed record SeenPerson(string Id, string Name, string? Role, string? VisibleState,
    PersonRelationships? Relationships = null);

public partial class NextPeoplePanel : VBoxContainer
{
    private static readonly Color Night = new("#152327"), Paper = new("#f2e6d0");
    private static readonly Color Mist = new("#b4c6c0"), Copper = new("#e4b982"), Line = new("#3c5659");
    private readonly Dictionary<string, Button> _buttons = new(StringComparer.Ordinal);
    private Dictionary<string, SeenPerson> _visible = new(StringComparer.Ordinal);
    private readonly Dictionary<string, int> _namesakes = new(StringComparer.Ordinal);
    private Guid _session;
    private WorkbenchSurface.ButtonSkin _rows = null!;
    private string? _paintedSelection;

    internal void SetAccent(Color? custom)
    {
        _rows = new(Night, Paper, Mist, custom ?? Copper, Line, 9, 6);
        foreach (var entry in _buttons) _rows.Apply(entry.Value, entry.Key == InspectedId);
        _paintedSelection = InspectedId;
    }
    private string? _nativeTarget;
    private string? _originalPortraitId;
    private TextureRect _art = null!;
    private Texture2D? _defaultArt;
    private NextPortraitStage _portrait = null!;
    private BoxContainer _columns = null!, _heroComposition = null!;
    private VBoxContainer _dossier = null!;
    private VBoxContainer _roster = null!;
    private Label _heading = null!, _name = null!, _context = null!, _state = null!, _target = null!;

    private VBoxContainer _relationships = null!;
    private Label _relationshipValues = null!;
    internal string? InspectedId { get; private set; }
    internal event Action? InspectionChanged;
    internal bool IsStacked => _columns.Vertical;
    internal void SetNativeActionsForeground(bool compactExpanded) => _art.Visible = !compactExpanded;
    internal Control FocusAnchor => _heading;
    internal string InspectedName => _name.Text;
    internal string VisibleStateText => _state.Text;
    internal string TargetText => _target.Text;
    internal Button Entry(string id) => _buttons[id];

    internal void Build()
    {
        SetAccent(null);
        AddThemeConstantOverride("separation", 14);
        var stamp = LabelFor("同场 · 人物手记", 15, Copper);
        AddChild(stamp);
        _columns = new BoxContainer { SizeFlagsVertical = SizeFlags.ExpandFill };
        _columns.AddThemeConstantOverride("separation", 18);
        AddChild(_columns);

        var shelf = new PanelContainer { CustomMinimumSize = new Vector2(235, 0) };
        shelf.AddThemeStyleboxOverride("panel", Surface(Night, Line));
        _columns.AddChild(shelf);
        var side = new VBoxContainer();
        side.AddThemeConstantOverride("separation", 9);
        shelf.AddChild(side);
        _heading = LabelFor("同场人物", 24, Paper);
        _heading.FocusMode = FocusModeEnum.All;
        _heading.AccessibilityName = "同场人物列表";
        side.AddChild(_heading);
        var list = new ScrollContainer { SizeFlagsVertical = SizeFlags.ExpandFill, FollowFocus = true,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled, CustomMinimumSize = new Vector2(0, 116) };
        side.AddChild(list);
        _roster = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _roster.AddThemeConstantOverride("separation", 6);
        list.AddChild(_roster);

        var frame = new PanelContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill,
            SizeFlagsVertical = SizeFlags.ExpandFill };
        frame.AddThemeStyleboxOverride("panel", Surface(Night, Line));
        _columns.AddChild(frame);
        _heroComposition = new BoxContainer { Name = "PeopleStageComposition" };
        _heroComposition.AddThemeConstantOverride("separation", 20);
        frame.AddChild(_heroComposition);
        _defaultArt = GD.Load<Texture2D>("res://Next/reading-scene-strip.svg");
        _art = new TextureRect { Name = "PeopleSceneImage", Texture = _defaultArt,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize, StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            SizeFlagsHorizontal = SizeFlags.ExpandFill, SizeFlagsVertical = SizeFlags.ExpandFill,
            MouseFilter = MouseFilterEnum.Ignore };
        _heroComposition.AddChild(_art);
        _art.Resized += FitObservedBackdrop;
        _portrait = new NextPortraitStage { Name = "PortraitStage", MouseFilter = MouseFilterEnum.Ignore,
            ClipContents = true, Visible = false };
        _portrait.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _art.AddChild(_portrait);

        _dossier = new VBoxContainer { Name = "PeopleDossier" };
        _dossier.AddThemeConstantOverride("separation", 11);
        _heroComposition.AddChild(_dossier);
        _context = LabelFor("", 15, Copper);
        _context.Name = "PeopleInspectionContext";
        _dossier.AddChild(_context);
        _name = LabelFor("", 32, Paper);
        _dossier.AddChild(_name);

        // Keep the actual interaction target apart from the currently
        // inspected person. Neither the portrait nor this card retargets.
        var targetCard = new PanelContainer();
        targetCard.AddThemeStyleboxOverride("panel", Surface(new Color("#213238"), Line));
        _target = LabelFor("", 17, Paper);
        targetCard.AddChild(_target);
        _dossier.AddChild(targetCard);

        _dossier.AddChild(new HSeparator());
        _dossier.AddChild(LabelFor("已观察状态", 15, Copper));
        _state = LabelFor("", 18, Mist);
        _dossier.AddChild(_state);
        _relationships = new VBoxContainer { Visible = false };
        _relationships.AddThemeConstantOverride("separation", 5);
        _dossier.AddChild(_relationships);
        _relationships.AddChild(LabelFor("已观察关系", 15, Copper));
        _relationshipValues = LabelFor("", 18, Mist);
        _relationshipValues.Name = "ObservedPersonRelationships";
        _relationships.AddChild(_relationshipValues);
        if (GetParent() is Control host) host.Resized += Reflow;
        GetWindow().SizeChanged += Reflow;
        Resized += Reflow;
        Reflow();
        RefreshDetails();
    }

    internal void SetReducedMotion(bool reduced) => _portrait.SetReducedMotion(reduced);

    internal void SetObservedBackdrop(Texture2D? image, float opacity)
    {
        // SelfModulate never dims the child portrait or any text.
        _art.SelfModulate = new Color(1, 1, 1, image is null ? 1 : opacity);
        var texture = image ?? _defaultArt;
        if (ReferenceEquals(_art.Texture, texture)) return;
        _art.Texture = texture;
        FitObservedBackdrop();
    }

    private void FitObservedBackdrop()
    {
        if (_art.Texture is not { } texture || _art.Size.X <= 0 || _art.Size.Y <= 0) return;
        float stage = _art.Size.X / _art.Size.Y;
        float image = texture.GetWidth() / (float)texture.GetHeight();
        _art.StretchMode = ReferenceEquals(texture, _defaultArt) || Math.Min(stage / image, image / stage) >= .45f
            ? TextureRect.StretchModeEnum.KeepAspectCovered : TextureRect.StretchModeEnum.KeepAspectCentered;
    }

    internal void ResetInspection()
    {
        InspectedId = null;
        RefreshDetails();
    }

    internal void Present(Guid session, IReadOnlyList<SeenPerson> people, string? nativeTarget,
        string? originalPortraitId = null)
    {
        _originalPortraitId = originalPortraitId;
        if (_session != session)
        {
            _session = session;
            InspectedId = null;
            if (GetViewport().GuiGetFocusOwner() is { } owner && _roster.IsAncestorOf(owner)) _heading.GrabFocus();
            foreach (var stale in _buttons.Values) { _roster.RemoveChild(stale); stale.QueueFree(); }
            _buttons.Clear();
        }
        var ordered = UniquePeople(people);
        _visible = ordered.ToDictionary(person => person.Id, StringComparer.Ordinal);
        _namesakes.Clear();
        foreach (var (id, rank) in NamesakeRanks(ordered)) _namesakes.Add(id, rank);
        _nativeTarget = nativeTarget;
        if (InspectedId is not null && !_visible.ContainsKey(InspectedId)) InspectedId = null;
        foreach (var id in _buttons.Keys.Where(id => !_visible.ContainsKey(id)).ToArray())
        {
            var row = _buttons[id];
            if (row.HasFocus()) _heading.GrabFocus();
            _roster.RemoveChild(row);
            row.QueueFree();
            _buttons.Remove(id);
        }
        int index = 0;
        foreach (var person in ordered)
        {
            if (!_buttons.TryGetValue(person.Id, out var row))
            {
                string id = person.Id;
                row = new Button { Alignment = HorizontalAlignment.Left, ClipText = true,
                    TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis };
                _rows.Apply(row, id == InspectedId);
                row.Pressed += () =>
                {
                    if (!_buttons.TryGetValue(id, out var active) || active != row) return;
                    Inspect(id, focus: false);
                };
                _buttons.Add(id, row);
                _roster.AddChild(row);
            }
            if (row.GetIndex() != index) _roster.MoveChild(row, index);
            index++;
            UpdateRowIdentity(person, row);
        }
        RefreshDetails();
    }

    internal bool Inspect(string id, bool focus)
    {
        if (!_visible.ContainsKey(id) || !_buttons.TryGetValue(id, out var row) || !row.IsVisibleInTree())
            return false;
        InspectedId = id;
        RefreshDetails();
        InspectionChanged?.Invoke();
        if (focus) row.GrabFocus();
        return true;
    }

    internal static SeenPerson[] UniquePeople(IEnumerable<SeenPerson> people) => people
        .Where(person => !string.IsNullOrWhiteSpace(person.Id))
        .GroupBy(person => person.Id, StringComparer.Ordinal).Where(group => group.Count() == 1)
        .Select(group => group.Single()).ToArray();

    internal static Dictionary<string, int> NamesakeRanks(IEnumerable<SeenPerson> people)
    {
        var ranks = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var group in people.GroupBy(person => person.Name.Trim(), StringComparer.Ordinal))
        {
            if (group.Count() < 2) continue;
            int number = 0;
            foreach (var person in group.OrderBy(person => person.Id, StringComparer.Ordinal))
                ranks.Add(person.Id, ++number);
        }
        return ranks;
    }

    internal static string NamesakePrefix(string id, IReadOnlyDictionary<string, int> ranks) =>
        ranks.TryGetValue(id, out int number) ? "同名" + number.ToString(CultureInfo.InvariantCulture) + " · " : "";

    private string NamesakePrefix(SeenPerson person) => NamesakePrefix(person.Id, _namesakes);

    internal string? ObservedDisplayName(string id) => _visible.TryGetValue(id, out var person)
        ? NamesakePrefix(person) + person.Name : null;

    private void UpdateRowIdentity(SeenPerson person, Button row)
    {
        bool viewed = person.Id == InspectedId;
        bool target = person.Id == _nativeTarget;
        string name = person.Role is { Length: > 0 } role ? $"{person.Name}  ·  {role}" : person.Name;
        // Two full prefixes hid even an ordinary name in the wide roster.
        // The short visible cue keeps the row a single read-only button;
        // the complete name and both meanings remain available to assistive tech.
        var prefix = NamesakePrefix(person);
        var state = target && viewed ? "目标/查看 · " : target ? "互动目标 · " : viewed ? "查看中 · " : "";
        var detail = target ? (viewed ? "互动目标、查看中" : "互动目标") : viewed ? "查看中" : "";
        var label = prefix + state + name;
        if (row.Text != label) row.Text = label;
        row.TooltipText = detail.Length == 0 ? prefix + name : $"{prefix}{name} · {detail}";
        row.AccessibilityName = "查看 " + prefix + name;
        row.AccessibilityDescription = detail;
    }

    private void RefreshDetails()
    {
        var inspected = InspectedId is not null ? _visible.GetValueOrDefault(InspectedId) : null;
        bool originalPortrait = _portrait.ShowOriginal(inspected is not null && inspected.Id == _originalPortraitId);
        FitPortraitComposition();
        var target = _nativeTarget is not null ? _visible.GetValueOrDefault(_nativeTarget) : null;
        _context.Text = inspected is null ? "只读查看" : $"正在查看 · {inspected.Role ?? "身份未确认"}";
        if (originalPortrait) _context.Text += " · 原创立绘样例";
        _name.Text = inspected is not null ? NamesakePrefix(inspected) + inspected.Name :
            _visible.Count == 0 ? "此处没有可见人物" : "选择一位同场人物";
        _state.Text = inspected is null ? "—" : inspected.VisibleState ?? "未观察到状态";
        var relationships = inspected?.Relationships;
        _relationships.Visible = relationships is not null;
        string Display(long? value) => value?.ToString(CultureInfo.InvariantCulture) ?? "未观察";
        _relationshipValues.Text = relationships is null ? "" :
            $"好感：{Display(relationships.Affection)}  ·  信任：{Display(relationships.Trust)}";
        _target.Text = target is null ? "当前互动目标：未确认" :
            $"当前互动目标：{NamesakePrefix(target)}{target.Name}{(target.Role is null ? "" : $"（{target.Role}）")}";
        if (_paintedSelection != InspectedId)
        {
            foreach (var entry in _buttons.Where(entry => entry.Key == InspectedId || entry.Key == _paintedSelection))
            {
                _rows.Apply(entry.Value, entry.Key == InspectedId);
                if (_visible.TryGetValue(entry.Key, out var person)) UpdateRowIdentity(person, entry.Value);
            }
            _paintedSelection = InspectedId;
        }
    }

    private void Reflow()
    {
        _columns.Vertical = Math.Min(GetParent() is Control host ? host.Size.X : Size.X, GetViewportRect().Size.X) < 780;
        FitPortraitComposition();
    }

    private void FitPortraitComposition()
    {
        // Use the real root/host width; three cramped side-by-side areas
        // are worse than a short portrait followed by the whole dossier.
        float available = Math.Min(GetParent() is Control host ? host.Size.X : Size.X,
            GetViewportRect().Size.X);
        bool compact = available < 1060;
        _heroComposition.Vertical = compact;
        _dossier.CustomMinimumSize = new Vector2(compact ? 0 : 235, 0);
        _art.CustomMinimumSize = new Vector2(0, _portrait.Visible ? (compact ? 184 : 304) : (compact ? 114 : 218));
    }

    private static Label LabelFor(string caption, int px, Color color)
    {
        var label = new Label { Text = caption, AutowrapMode = TextServer.AutowrapMode.WordSmart };
        label.AddThemeColorOverride("font_color", color);
        label.AddThemeFontSizeOverride("font_size", px);
        return label;
    }

    private static StyleBoxFlat Surface(Color fill, Color edge)
    {
        var box = new StyleBoxFlat { BgColor = fill, BorderColor = edge,
            ContentMarginLeft = 13, ContentMarginRight = 13, ContentMarginTop = 9, ContentMarginBottom = 9 };
        box.SetBorderWidthAll(1);
        box.SetCornerRadiusAll(8);
        return box;
    }
}
