#nullable enable
using System;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record ExitIntent(Guid Session, string Decision, RegionPosition Origin, RegionCandidate Candidate);
    private MapView? _lastObservedMap;
    private Guid _observedSession;
    private ExitIntent? _exitIntent;
    private string? _submittedExit;
    private Button _depart = null!, _cancelDeparture = null!;
    private Label _departureStatus = null!;

    private void BuildMovementControls(VBoxContainer host)
    {
        var bar = _explorationActions = new HBoxContainer();
        _departureStatus = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart,
            SizeFlagsHorizontal = SizeFlags.ExpandFill, Visible = false };
        bar.AddChild(_departureStatus);
        _cancelDeparture = new Button { Name = "CancelWorldExit", Text = "取消选路", Visible = false };
        _cancelDeparture.Pressed += () =>
        {
            ClearExitInspection();
            UpdateDepartureControl();
            _worldHeading.GrabFocus();
        };
        bar.AddChild(_cancelDeparture);
        _depart = new Button { Name = "ConfirmWorldExit", Text = "确认出发", Disabled = true, Visible = false };
        _depart.Pressed += ConfirmObservedExit;
        bar.AddChild(_depart);
        BuildTargetAction(bar);
        host.AddChild(bar);
    }

    private void ResetMovementWorld()
    {
        _exitIntent = null;
        _submittedExit = null;
        _shownTargetIntent = _submittedTarget = null;
        _shownConversation = _submittedConversation = null;
        _conversationBookmark = null;
        _lastObservedMap = null;
        _observedSession = Guid.Empty;
    }

    private static string NativeNumber(long? value) => value?.ToString(CultureInfo.InvariantCulture) ?? "未确认";

    private static string ObservedTravelPlace(RegionPosition? position) =>
        position is { Name: { } name } && !string.IsNullOrWhiteSpace(name) && !name.Any(char.IsControl)
            ? name : position?.Room is { } room ? $"地点 {NativeNumber(room)}" : "未确认";

    private static string ObservedWorldStatus(NativeRegionFrame? region, WorldPage page) =>
        region is not { Status: "observed" } ? page == WorldPage.Atlas
            ? "尚未取得地图与出口观察。可继续使用原生菜单。" : "尚未取得可见人物与状态。可继续使用原生菜单。"
        : region.Movement?.Progress switch
        {
            "in-progress" => "途中 · 按原生菜单处理，尚未确认到达。",
            "arrived" => "原生移动已确认到达；位置以当前观察为准。",
            "interrupted-or-diverted" when page == WorldPage.Atlas =>
                $"上一次行程已中断或改道。当前位置：{ObservedTravelPlace(region.Current)}。可从原生菜单重新选路。",
            "interrupted-or-diverted" => "途中已停止或改道；位置以当前观察为准。",
            _ => page == WorldPage.Atlas && region.Candidates.All(c => c.Kind != "exit")
                ? "已观察当前位置。要选择路线，请先在原生菜单打开移动。"
                : "来自当前原生观察，查看不消耗行动。"
        };

    private void ObserveMovementWorld(NativeFrame frame)
    {
        AdvanceConversationHistory(frame);
        _inlineNativeNotice.Text = frame.Region?.Movement?.Progress == "in-progress"
            ? "途中 · 当前选择由原生处理" : "原生交互 · 请在场景区操作。右侧保留正文，行动按钮暂不接收输入。";
        if (_exitIntent is { } old && (old.Session != frame.SessionId || old.Decision != frame.DecisionId))
            ClearExitInspection();
        if (frame.DecisionId != _submittedExit) _submittedExit = null;
        if (!Exploring || _originalWorld) return;
        PresentObservedWorld(frame);
        _worldStatus.Text = ObservedWorldStatus(frame.Region, _worldPage);
        UpdateDepartureControl();
        UpdateTargetAction();
    }

    private bool _previewOriginalW1Portrait;

    private string? OriginalW1PortraitActor(NativeFrame frame, NativeRegionFrame observed)
    {
        if (!_previewOriginalW1Portrait || frame.Ended || observed.ProfileId != "original-neutral-W1")
            return null;
        // This is the explicit asset binding authored for the original W1 fixture.
        // Require exactly one currently visible instance; TARGET and speech are
        // not identity and the exported layers do not describe game wardrobe.
        var actors = observed.People.Where(p => p.Number == 1).Take(2).ToArray();
        return actors is [var actor] ? actor.Id : null;
    }

    private void PresentObservedWorld(NativeFrame frame)
    {
        if (frame.Region is not { Status: "observed", Current: { } position } observed)
        {
            if (_worldAtlas is not null) { WorldPages.RemoveChild(_worldAtlas); _worldAtlas.QueueFree(); _worldAtlas = null; }
            if (_worldRoster is not null) { WorldPages.RemoveChild(_worldRoster); _worldRoster.QueueFree(); _worldRoster = null; }
            ResetMovementWorld();
            return;
        }

        var nativeTiles = observed.MapMode == "LOCAL" ? observed.Tiles : System.Collections.Immutable.ImmutableArray<RegionTile>.Empty;
        Vector2? Marker(long? area, long? room, string? value)
        {
            if (area is null || room is null || nativeTiles.IsDefaultOrEmpty) return null;
            var coordinates = nativeTiles.Where(t => t.Area == area && t.Room == room &&
                (value is null || t.Value == value)).Select(t => (t.Column, t.Row)).Distinct().Take(2).ToArray();
            if (coordinates.Length != 1) return null;
            var (col, row) = coordinates[0];
            return new((float)col, (float)row);
        }

        var landmarks = nativeTiles.Select(t => new MapLandmark(new(NativeNumber(t.Area), t.Room),
            new((float)t.Column, (float)t.Row), t.Name)).Distinct().ToArray();
        NativeAtlasPlot? plot = null;
        if (landmarks.Length > 0)
        {
            var first = new Vector2(landmarks.Min(p => p.Cell.X), landmarks.Min(p => p.Cell.Y));
            var farCell = new Vector2(landmarks.Max(p => p.Cell.X), landmarks.Max(p => p.Cell.Y));
            plot = new(new Rect2(first, farCell - first), landmarks);
        }

        var exits = observed.Candidates.Where(c => c.Kind == "exit").Select(c => new MapExit(
            c.Area is { } area && c.Room is { } room ? new MapPlace(NativeNumber(area), room) : null,
            c.Label, Marker(c.Area, c.Room, c.Value),
            c.Availability == "gate-denied" ? ExitAccess.Blocked : ExitAccess.Unknown,
            c.Availability == "gate-denied" ? "原生已记录拒绝；没有已核实的消耗。" :
                c.Availability == "gate-accepted-at-sample" ? "原生门禁曾放行；全路线与消耗仍由原生判定。" :
                "原生菜单已提供；通行与消耗尚未核实。",
            c.Unambiguous && c.Area is not null && c.Room is not null ? $"native_{c.ChoiceIndex}" : null)).ToArray();
        var view = new MapView(observed.MapTitle ?? $"区域 {NativeNumber(position.Area)}",
            position.Name ?? (position.Room is null ? "未确认" : $"地点 {NativeNumber(position.Room)}"),
            $"第 {NativeNumber(position.Day)} 日 · 原生时间 {NativeNumber(position.Time)}",
            $"已显示人物：{observed.People.Length}", exits,
            Marker(position.Area, position.Room, null), NativeGeometry: true, Plot: plot);
        if (_worldAtlas is null || _observedSession != frame.SessionId || _lastObservedMap is not { } last ||
            last.Region != view.Region || last.Location != view.Location || last.Time != view.Time ||
            last.People != view.People || last.Origin != view.Origin ||
            !NativeAtlasPlot.Same(last.Plot, view.Plot) || !last.Exits.SequenceEqual(exits))
        {
            if (_worldAtlas is not null) { WorldPages.RemoveChild(_worldAtlas); _worldAtlas.QueueFree(); }
            _worldAtlas = new NextRegionMap { Name = "WorldAtlas", SizeFlagsHorizontal = SizeFlags.ExpandFill,
                SizeFlagsVertical = SizeFlags.ExpandFill, Visible = _worldPage == WorldPage.Atlas };
            WorldPages.AddChild(_worldAtlas);
            _worldAtlas.SetAccent(ChosenAccent);
            _worldAtlas.Build(view);
            _worldAtlas.CandidateSelected += SelectObservedExit;
            _lastObservedMap = view;
            _observedSession = frame.SessionId;
        }
        if (_worldRoster is null)
        {
            _worldRoster = new NextPeoplePanel { Name = "WorldPeopleView", SizeFlagsHorizontal = SizeFlags.ExpandFill,
                SizeFlagsVertical = SizeFlags.ExpandFill, Visible = _worldPage == WorldPage.People };
            WorldPages.AddChild(_worldRoster);
            _worldRoster.Build();
            _worldRoster.SetAccent(ChosenAccent);
            _worldRoster.InspectionChanged += UpdateTargetAction;
        }
        _worldRoster.Present(frame.SessionId, observed.People.Select(p =>
        {
            var states = p.Fields.Where(f => f.Variable == "BASE" && f.Value is not null && f.Indices.Length == 2 &&
                (f.Indices[1] == 0 || f.Indices[1] == 1)).Select(f =>
                    $"{(f.Indices[1] == 0 ? "体力" : "精神")}：{Convert.ToString(f.Value, CultureInfo.InvariantCulture)}");
            var detail = string.Join(" · ", states);
            return new SeenPerson(p.Id, p.Name ?? $"人物 {p.Index}", null, detail.Length == 0 ? null : detail,
                ProjectObservedRelationships(p), ProjectObservedAppearance(observed, p.Id),
                ProjectObservedEquipment(observed, p.Id));
        }).ToArray(), observed.People.FirstOrDefault(p => p.IsTarget)?.Id,
            OriginalW1PortraitActor(frame, observed));
        ShareExplorationBackdrop(_localBackdrop.Texture);
    }

    private static RegionPresentation? ExactPersonPresentation(NativeRegionFrame region, string personId, string kind)
    {
        var entries = region.Presentation.Where(p => p.PersonId == personId &&
            p.Kind == kind && p.Source.Function == kind &&
            !string.IsNullOrEmpty(p.Source.Revision)).Take(2).ToArray();
        return entries is [var entry] && !entry.Lines.IsDefaultOrEmpty ? entry : null;
    }

    private static string ClipObservation(string line, int limit)
    {
        if (line.Length <= limit) return line;
        int end = char.IsHighSurrogate(line[limit - 1]) ? limit - 1 : limit;
        return line[..end] + "…";
    }

    private static string? ProjectObservedAppearance(NativeRegionFrame region, string personId)
    {
        // A printed LOOK_AT excerpt is neither speech attribution nor an asset key.
        var first = ExactPersonPresentation(region, personId, "LOOK_AT")?.Lines
            .FirstOrDefault(line => !string.IsNullOrWhiteSpace(line));
        return first is null ? null : ClipObservation(first, 320);
    }

    private static string? ProjectObservedEquipment(NativeRegionFrame region, string personId)
    {
        // The native output is an observation. Its lines are not inventory
        // identifiers, slot assignments, or executable equipment commands.
        const int maxLines = 6;
        var lines = ExactPersonPresentation(region, personId, "SHOW_EQUIP_2")?.Lines
            .Where(line => !string.IsNullOrWhiteSpace(line)).Take(maxLines + 1).ToArray();
        if (lines is null || lines.Length == 0) return null;
        string excerpt = string.Join("\n", lines.Take(maxLines).Select(line => ClipObservation(line, 160)));
        return lines.Length > maxLines ? excerpt + "\n…" : excerpt;
    }

    private static PersonRelationships? ProjectObservedRelationships(RegionPerson person)
    {
        // Consume only H04's explicitly sourced fields for this inspected
        // person. No symmetry, scale, guessed defaults, or target fallback.
        long? Observed(long slot, string unit)
        {
            var values = person.Fields.Where(f => f.Variable == "CFLAG" && f.Unit == unit &&
                f.Indices.Length == 2 && f.Indices[0] == person.Index && f.Indices[1] == slot &&
                f.Unknown is null && !string.IsNullOrEmpty(f.Source.Revision) &&
                (f.Source.Function == "INFO_TARGET_SITUATION" || slot == 2 && f.Source.Function == "TARGET_CHANGE"))
                .Take(2).ToArray();
            return values is [{ Value: var value }] ? value switch
            {
                long number => number,
                JsonElement json when json.ValueKind == JsonValueKind.Number && json.TryGetInt64(out long number) => number,
                _ => null
            } : null;
        }
        var affection = Observed(2, "native-affection-unit");
        var trust = Observed(4, "native-trust-unit");
        return affection is null && trust is null ? null : new(affection, trust);
    }

    private void SelectObservedExit(string? id)
    {
        _exitIntent = null;
        if (_shown is { DecisionId: { } decision, Region: { Status: "observed", Current: { } place } data } frame &&
            data.Candidates.FirstOrDefault(c => $"native_{c.ChoiceIndex}" == id && c.Kind == "exit") is { } candidate &&
            candidate is { Unambiguous: true, Area: not null, Room: not null } &&
            candidate.Availability is "not-evaluated" or "gate-accepted-at-sample")
            _exitIntent = new(frame.SessionId, decision, place, candidate);
        UpdateDepartureControl();
    }

    private void ClearExitInspection()
    {
        _exitIntent = null;
        if (!_originalWorld) _worldAtlas?.ClearSelection();
    }

    private void UpdateDepartureControl()
    {
        bool selected = !_originalWorld && _worldPage == WorldPage.Atlas && _exitIntent is not null;
        _departureStatus.Visible = selected;
        _cancelDeparture.Visible = selected;
        _depart.Visible = selected;
        _depart.Disabled = !selected || _exitIntent?.Decision == _submittedExit;
        if (selected)
        {
            _departureStatus.Text = $"{_exitIntent!.Candidate.Label} · 通行与消耗由原生判定";
            _depart.Text = "确认出发";
        }
    }

    private void ConfirmObservedExit()
    {
        if (_worldPage != WorldPage.Atlas || _exitIntent is not { } intent || _submittedExit == intent.Decision ||
            ReadingHistory || EditingPalette || NativeSurfaceActive || _transitioning || _closing) return;

        var latest = NextBridge.Latest;
        if (latest is not { Ended: false, RequestId: >= 0, Region: { Status: "observed", Current: { } from } data } ||
            latest.SessionId != intent.Session || latest.DecisionId != intent.Decision ||
            from.Area != intent.Origin.Area || from.Room != intent.Origin.Room ||
            !data.Candidates.Contains(intent.Candidate) || !NextBridge.Choose(intent.Decision, intent.Candidate.Value))
        {
            ClearExitInspection();
            UpdateDepartureControl();
            _worldStatus.Text = "此选项未提交；请重新查看当前路线或使用原生菜单。";
            _worldHeading.GrabFocus();
            return;
        }

        // Queueing is transport only. Preserve the native wait and use
        // observations, not the requested destination, for later display.
        _submittedExit = intent.Decision;
        _exitIntent = null;
        _explorationReturn = new(WorldPage.Atlas, latest.SessionId, latest.RequestId, latest.DecisionId);
        SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true);
        _inlineNativeNotice.Text = "已提交出发请求 · 等待原生确认";
    }
}
