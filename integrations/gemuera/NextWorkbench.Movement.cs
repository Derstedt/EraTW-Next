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
    private sealed record ExitSubmission(Guid Session, long Request, long Revision, string Decision,
        RegionPosition Origin, RegionCandidate Candidate, string? ObservedPlace);
    private ExitSubmission? _recentExitSubmission;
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
        _cancelDeparture = new Button { Name = "CancelWorldExit", Text = "取消选路", Visible = false,
            TooltipText = "只取消当前选路，留在地图（Esc）。" };
        _cancelDeparture.Pressed += () => CancelObservedExit();
        bar.AddChild(_cancelDeparture);
        _depart = new Button { Name = "ConfirmWorldExit", Text = "确认出发", Disabled = true, Visible = false };
        _depart.Pressed += ConfirmObservedExit;
        bar.AddChild(_depart);
        BuildTargetAction(bar);
        host.AddChild(bar);
        BuildConversationObservation(host);
    }

    private void ResetMovementWorld()
    {
        _exitIntent = null;
        _submittedExit = null;
        _recentExitSubmission = null;
        _shownTargetIntent = _submittedTarget = null;
        _recentTargetSelection = null;
        _shownConversation = _submittedConversation = null;
        _recentConversationSubmission = null;
        _conversationBookmark = null;
        _lastObservedMap = null;
        _observedSession = Guid.Empty;
    }

    private static string NativeNumber(long? value) => value?.ToString(CultureInfo.InvariantCulture) ?? "未确认";

    private static string ObservedTravelPlace(RegionPosition? position) =>
        position is { Name: { } name } && !string.IsNullOrWhiteSpace(name) && !name.Any(char.IsControl)
            ? name : position?.Room is { } room ? $"地点 {NativeNumber(room)}" : "未确认";

    private static RegionAction? ObservedCurrentArrival(NativeRegionFrame? region) =>
        region is { Status: "observed", Current: { Area: { } area, Room: { } room },
            Movement: { Function: "SKIP_MOVE", Progress: "arrived", After.Position: {
                Area: { } arrivedArea, Room: { } arrivedRoom } } arrival } &&
        arrivedArea == area && arrivedRoom == room && arrival.Destination == room ? arrival : null;

    private static string ObservedWorldStatus(NativeRegionFrame? region, WorldPage page) =>
        region is not { Status: "observed" } ? page == WorldPage.Atlas
            ? "尚未取得地图与出口观察。可继续使用原生菜单。" : "尚未取得可见人物与状态。可继续使用原生菜单。"
        : region.Movement?.Progress switch
        {
            "in-progress" => "途中 · 按原生菜单处理，尚未确认到达。",
            "arrived" when ObservedCurrentArrival(region) is not null =>
                $"最近一次原生移动已确认到达：{ObservedTravelPlace(region.Current)}。",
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
        ObserveTargetSelection(frame);
        _inlineNativeNotice.Text = frame.Region?.Movement?.Progress == "in-progress"
            ? EncounterRouteNotice(frame) ?? "途中 · 当前选择由原生处理"
            : IsObservedExitExpired(frame) ? "出发选择已失效，原生未执行。请按当前原生菜单重新选择。"
            : IsObservedConversationExpired(frame) ? "原生未执行对话。原生菜单仍可用，也可返回人物页。"
            : TimedNativeMapNotice(frame) ??
                "原生交互 · 请在场景区操作。右侧保留正文，行动按钮暂不接收输入。";
        if (_exitIntent is { } old && (old.Session != frame.SessionId || old.Decision != frame.DecisionId))
            ClearExitInspection();
        if (frame.DecisionId != _submittedExit) _submittedExit = null;
        if (!Exploring || _originalWorld) return;
        PresentObservedWorld(frame);
        RefreshWorldFallback();
        _worldStatus.Text = TargetSelectionNotice() ?? ObservedWorldStatus(frame.Region, _worldPage);
        UpdateDepartureControl();
        UpdateTargetAction();
    }

    private static string? TimedNativeMapNotice(NativeFrame frame)
    {
        if (frame is not { Ended: false, RequestId: >= 0, TimeoutMs: > 0, FunctionName: "COM400",
            Region: { Status: "observed", MapMode: "LOCAL", Current: { Area: not null, Room: { } room } current } region })
            return null;
        int observed = 0;
        bool hasSharedValue = false;
        foreach (var candidate in region.Candidates)
        {
            if (candidate.Kind != "exit") continue;
            observed++;
            hasSharedValue |= !candidate.Unambiguous;
        }
        if (observed == 0) return null;
        var place = ObservedTravelPlace(current);
        if (!SafeTravelLabel(place)) place = $"地点 {NativeNumber(room)}";
        var guidance = hasSharedValue ? "同值选项请在原生区区分。" : "请在原生区选择。";
        // A row count is not a count of passable routes or distinct places.
        return $"原生限时地图 · 当前位置：{place}\n已观察 {observed} 个原生出口选项，通行由原生判定。{guidance}";
    }

    private static bool MatchesExitReceipt(ExitSubmission sent, NativeInputReceipt receipt) =>
        receipt is { Origin: "external", IntentId: not null } &&
        receipt.SessionId == sent.Session && receipt.RequestId == sent.Request &&
        receipt.Revision == sent.Revision && receipt.DecisionId == sent.Decision &&
        receipt.Value == sent.Candidate.Value;

    private static bool SafeTravelLabel(string value) => value.Length is > 0 and <= 64 &&
        !value.Any(character => char.IsControl(character) || character is '\u2028' or '\u2029' ||
            char.GetUnicodeCategory(character) == UnicodeCategory.Format);

    private static string? ObservedExitPlace(NativeRegionFrame region, RegionCandidate candidate)
    {
        if (!candidate.Unambiguous || candidate.Area is not { } area || candidate.Room is not { } room ||
            string.IsNullOrEmpty(candidate.Source.Revision))
            return null;
        var tiles = region.Tiles.Where(tile => tile.Area == area && tile.Room == room &&
            tile.Value == candidate.Value && tile.Source.File == candidate.Source.File &&
            tile.Source.Revision == candidate.Source.Revision).Take(2).ToArray();
        return tiles is [{ Name: { } name }] && SafeTravelLabel(name.Trim()) ? name.Trim() : null;
    }

    private string? EncounterRouteNotice(NativeFrame frame)
    {
        if (_recentExitSubmission is not { } sent || frame.Ended || frame.SessionId != sent.Session ||
            frame.Region is not { Status: "observed", Movement: {
                Function: "SKIP_MOVE", Progress: "in-progress", After: null,
                Before.Position: { Area: { } area, Room: { } room } origin, Destination: { } destination } moving } ||
            frame.Receipt is not { Outcome: "handled" } receipt || !MatchesExitReceipt(sent, receipt) ||
            moving.RequestId != sent.Request || area != sent.Origin.Area || room != sent.Origin.Room ||
            sent.Candidate.Area != area || sent.Candidate.Room != destination)
            return null;

        string from = ObservedTravelPlace(origin);
        string route = sent.Candidate.Label.Trim();
        if (!SafeTravelLabel(from) || !SafeTravelLabel(route)) return null;
        // Place and original option are different observations. Keep exact
        // author wording without passing it off as a place or arrival.
        string placeLine = sent.ObservedPlace is { } place ? $"   拟到：{place}" : "";
        string routeLine = sent.ObservedPlace == route ? "" : $"\n已选路线：{route}";
        return $"途中 · 尚未确认到达\n出发：{from}{placeLine}{routeLine}\n当前选择由原生处理。";
    }

    private bool IsObservedExitExpired(NativeFrame frame)
    {
        if (_recentExitSubmission is not { } sent || frame.Ended || frame.SessionId != sent.Session)
            return false;
        // Only a refusal for this exact workbench submission can explain
        // why nothing began. Nothing here resends it or changes position.
        return frame.Receipt is { Outcome: "stale-before-consumption", Progress: "rejected-or-failed" } refusal &&
            MatchesExitReceipt(sent, refusal);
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
        var roster = NextPeoplePanel.UniquePeople(observed.People.Select(p =>
        {
            var states = p.Fields.Where(f => f.Variable == "BASE" && f.Value is not null && f.Indices.Length == 2 &&
                (f.Indices[1] == 0 || f.Indices[1] == 1)).Select(f =>
                    $"{(f.Indices[1] == 0 ? "体力" : "精神")}：{Convert.ToString(f.Value, CultureInfo.InvariantCulture)}");
            var detail = string.Join(" · ", states);
            // Native LOOK_AT/SHOW_EQUIP_2 remain in the reading journal.
            // Their return-time target is not the identity at buffer append.
            return new SeenPerson(p.Id, p.Name ?? $"人物 {p.Index}", null,
                detail.Length == 0 ? null : detail, ProjectObservedRelationships(p));
        }));
        var ranks = NextPeoplePanel.NamesakeRanks(roster);
        // The atlas shares the roster's visibility filter, not its target.
        var named = observed.People.Where(p => !string.IsNullOrWhiteSpace(p.Name))
            .Select(p => p.Id).ToHashSet(StringComparer.Ordinal);
        var links = roster.Where(p => named.Contains(p.Id)).Take(2)
            .Select(p => new AtlasPersonLink(p.Id, NextPeoplePanel.NamesakePrefix(p.Id, ranks) + p.Name)).ToArray();
        var view = new MapView(observed.MapTitle ?? $"区域 {NativeNumber(position.Area)}",
            position.Name ?? (position.Room is null ? "未确认" : $"地点 {NativeNumber(position.Room)}"),
            $"第 {NativeNumber(position.Day)} 日 · 原生时间 {NativeNumber(position.Time)}",
            $"已显示人物：{observed.People.Length}", exits,
            Marker(position.Area, position.Room, null), NativeGeometry: true, Plot: plot,
            Current: position.Area is { } currentArea && position.Room is { } currentRoom
                ? new MapPlace(NativeNumber(currentArea), currentRoom) : null,
            PeopleLinks: links, OtherPeople: roster.Length - links.Length,
            RiverIllustration: observed.ProfileId == "original-neutral-W1" && position.Area == 0);
        if (_worldAtlas is null || _observedSession != frame.SessionId || _lastObservedMap is not { } last ||
            last.Region != view.Region || last.Location != view.Location || last.Current != view.Current ||
            last.Origin != view.Origin ||
            !NativeAtlasPlot.Same(last.Plot, view.Plot) || !last.Exits.SequenceEqual(exits))
        {
            bool overviewOpen = _observedSession == frame.SessionId && _worldAtlas?.OverviewOpen == true;
            if (_worldAtlas is { } oldAtlas)
            {
                // A rebuilt list can reuse the same choice index for a
                // different route. Hand keyboard focus to stable map chrome,
                // never to an uninspected replacement row.
                if (_worldPage == WorldPage.Atlas && !NativeSurfaceActive &&
                    oldAtlas.IsVisibleInTree() && _worldHeading.IsVisibleInTree() &&
                    GetViewport().GuiGetFocusOwner() is { } owner && oldAtlas.IsAncestorOf(owner))
                    _worldHeading.GrabFocus();
                WorldPages.RemoveChild(oldAtlas);
                oldAtlas.QueueFree();
            }
            _worldAtlas = new NextRegionMap { Name = "WorldAtlas", SizeFlagsHorizontal = SizeFlags.ExpandFill,
                SizeFlagsVertical = SizeFlags.ExpandFill, Visible = _worldPage == WorldPage.Atlas };
            WorldPages.AddChild(_worldAtlas);
            _worldAtlas.SetAccent(ChosenAccent);
            _worldAtlas.Build(view);
            _worldAtlas.SetOverview(overviewOpen);
            _worldAtlas.CandidateSelected += SelectObservedExit;
            var atlas = _worldAtlas;
            atlas.PersonFocusWithdrawn += () => _worldHeading.GrabFocus();
            atlas.PersonRequested += (id, entry) => OpenAtlasPerson(atlas, id, entry);
            atlas.OriginalExitMenuRequested += entry =>
            {
                if (!ReferenceEquals(atlas, _worldAtlas) || _worldPage != WorldPage.Atlas ||
                    !entry.IsVisibleInTree() || NativeSurfaceActive ||
                    _shown is not { Ended: false, RequestId: >= 0,
                        Region: { Status: "observed", Current: not null } region } shown ||
                    region.Candidates.Any(c => c.Kind == "exit") ||
                    NextBridge.Latest is not { Ended: false } live || live.SessionId != shown.SessionId ||
                    live.RequestId != shown.RequestId || live.Revision != shown.Revision)
                    return;
                OpenOriginalFromExploration(entry);
            };
            _observedSession = frame.SessionId;
        }
        else
        {
            // Clock and roster-only updates do not rebuild interactive atlas
            // nodes. ObserveMovementWorld still clears any expired decision.
            _worldAtlas.UpdateObservedContext(view);
        }
        _lastObservedMap = view;
        if (_worldRoster is null)
        {
            _worldRoster = new NextPeoplePanel { Name = "WorldPeopleView", SizeFlagsHorizontal = SizeFlags.ExpandFill,
                SizeFlagsVertical = SizeFlags.ExpandFill, Visible = _worldPage == WorldPage.People };
            WorldPages.AddChild(_worldRoster);
            _worldRoster.Build();
            _worldRoster.SetAccent(ChosenAccent);
            _worldRoster.SetReducedMotion(ReduceMotion);
            _worldRoster.InspectionChanged += UpdateTargetAction;
            BuildOtherNativeOptions(_worldRoster);
        }
        var target = observed.People.Where(p => p.IsTarget).Take(2).ToArray() is [var uniqueTarget]
            ? uniqueTarget.Id : null;
        _worldRoster.Present(frame.SessionId, roster, target, OriginalW1PortraitActor(frame, observed));
        ShareExplorationBackdrop(_localBackdrop.Texture);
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

    private bool CancelObservedExit()
    {
        if (_originalWorld || _worldPage != WorldPage.Atlas || _exitIntent is not { } inspected ||
            NativeSurfaceActive || ReadingHistory || EditingPalette || _transitioning || _closing)
            return false;

        ClearExitInspection();
        UpdateDepartureControl();
        // A timer redraw can preserve the same decision; a changed menu may
        // reuse a list index, so do not restore focus by index alone.
        if (NextBridge.Latest is { Ended: false, Region: { Status: "observed" } region } live &&
            live.SessionId == inspected.Session && live.DecisionId == inspected.Decision &&
            region.Candidates.Contains(inspected.Candidate) &&
            _worldAtlas?.FocusExitRow($"native_{inspected.Candidate.ChoiceIndex}") == true)
            return true;
        _worldHeading.GrabFocus();
        return true;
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
        _recentExitSubmission = new(latest.SessionId, latest.RequestId, latest.Revision,
            intent.Decision, intent.Origin, intent.Candidate, ObservedExitPlace(data, intent.Candidate));
        _exitIntent = null;
        _explorationReturn = new(WorldPage.Atlas, latest.SessionId, latest.RequestId, latest.DecisionId);
        SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true);
        _inlineNativeNotice.Text = "已提交出发请求 · 等待原生确认";
    }
}
