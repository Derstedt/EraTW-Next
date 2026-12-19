#nullable enable
using System;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    // Registered only by explicit acceptance opt-in on the authenticated
    // loopback endpoint. Act through actual visible buttons on the UI owner.
    private Task<object> RunTrialAcceptance(JsonElement command)
    {
        var reply = new TaskCompletionSource<object>(TaskCreationOptions.RunContinuationsAsynchronously);
        Callable.From((Action)(async () =>
        {
            try { reply.SetResult(await TrialAcceptanceOnUi(command)); }
            catch (Exception error) { reply.SetException(error); }
        })).CallDeferred();
        return reply.Task;
    }

    private async Task<object> TrialAcceptanceOnUi(JsonElement command)
    {
        string? action = command.GetProperty("action").GetString();
        static bool Visible(Control? node) => node is not null && node.IsVisibleInTree();
        static bool Texture(TextureRect? node) => Visible(node) && node!.Texture is not null;
        static bool Click(Button? node)
        {
            if (!Visible(node) || node!.Disabled) return false;
            node.EmitSignal(BaseButton.SignalName.Pressed);
            return true;
        }
        Button? Key(string text)
        {
            if (_scroll is not { } scroll) return null;
            var scope = scroll.BetaLayerVisible ? scroll.FindChild("BetaVeil", true, false) : scroll;
            return scope?.FindChildren("*", "Button", true, false).OfType<Button>()
                .FirstOrDefault(b => Visible(b) && !b.Disabled && !b.HasMeta("native_index") &&
                    (b.Text == text || b.AccessibilityName == text));
        }
        bool PanelOpen(string name) => Visible(_scroll?.FindChild(name, true, false) as Control);
        var dialogue = _scroll?.FindChild("DialogueInput", true, false) as LineEdit;
        var mapArt = _scroll?.AtlasPanel.FindChild("AtlasIllustratedPaper", true, false) as TextureRect;
        if (action == "snapshot")
            return new { ok = true, request = _shown?.RequestId, revision = _shown?.Revision,
                hud = _scroll?.HudSnapshot(), notice = _scroll?.NoticeVisible == true, story = _scrollText.Length > 0,
                ready = ScrollReady(), history = ReadingHistory, art = MediaPanelOpen,
                epoch = _shown?.LoadEpoch, journal = NextBridge.Journal?.Count, cursor = _cursor,
                speech = _speakingThrough, visibleChars = _scroll?.Passage.VisibleCharacters,
                layer = _scroll?.BetaLayerVisible, profile = _scroll?.BetaProfileVisible,
                settings = PanelOpen("BetaSettings"), report = PanelOpen("BetaReport"),
                theme = _scroll?.BetaThemeName, effect = _scroll?.BetaEffectActive,
                blocked = _scroll?.BetaBlocked, autoEnabled = _scroll?.BetaAutoEnabled,
                autoPaused = _scroll?.BetaAutoPaused, applied = _scroll?.BetaAppliedCount,
                dropped = _scroll?.BetaDroppedCount, missing = _scroll?.BetaMissingChoices,
                decoration = _scroll?.FindChildren("*", "Button", true, false).OfType<Button>()
                    .Any(b => Visible(b) && ScrollView.TrialDecoration(b.Text.TrimStart('★', ' ')) is not null),
                actorInfo = _targetInfo.Dialog.Visible, playerInfo = _playerInfo.Dialog.Visible,
                savePanel = _checkpointPanel.Visible, audio = AudioServer.GetOutputDevice() != "Dummy",
                sceneAudio = _stagePlaying.Count, muted = ReadGameMute(),
                actions = _scroll?.FindChildren("*", "Button", true, false).OfType<Button>()
                    .Where(b => Visible(b) && !b.Disabled && b.HasMeta("native_value"))
                    .Select(b => b.GetMeta("native_value").AsString()).Distinct().ToArray(),
                markup = Visible(_scroll?.Passage) && _scroll!.Passage.Text.Contains("<img", StringComparison.OrdinalIgnoreCase),
                page = _worldPage.ToString(), mode = _surfaceMode.ToString(), purpose = _worldStatus?.Text,
                scroll = Visible(_scroll), atlas = Visible(_scroll?.AtlasPanel),
                atlasArt = Texture(mapArt), mapSource = Texture(mapArt) ? mapArt!.GetMeta("map_source").AsString() : "",
                dialogueInput = Visible(dialogue), size = _scroll?.Passage.GetThemeFontSize("normal_font_size"),
                noticeHeight = _scroll?.FindChild("NoticeGrip", true, false)?.GetParent<Control>().Size.Y,
                actionWindow = Visible(_scroll?.WindowPanel),
                paper = Visible(_scroll?.Paper), speaker = Visible(_scroll?.Speaker) ? _scroll!.Speaker.Text : "",
                mediaScene = MediaSceneKey, mediaActor = MediaActorKey,
                background = _scroll?.HasBackdrop == true || Texture(_mediaBackground) || Texture(_inlinePlaceArtwork),
                portrait = Texture(_scroll?.Lead) || Texture(_mediaPortrait) || Texture(_inlineTargetArt),
                portraitLabel = MediaPortraitLabel,
                reading = (Visible(_transcript) && !string.IsNullOrWhiteSpace(_transcript?.Text)) ||
                    (Visible(_scroll?.Passage) && !string.IsNullOrWhiteSpace(_scroll?.Passage.Text)),
                subtitle = Visible(_stageSubtitle) && !string.IsNullOrWhiteSpace(_stageSubtitle?.Text),
                checkpoints = (Visible(_checkpoints) || Visible(_scroll)) && _checkpoints.Visible && !_checkpoints.Disabled,
                exits = _shown?.Region?.Candidates.Where(item => item.Kind == "exit").Select(item => new {
                    item.ChoiceIndex, item.Label, item.Area, item.Room, item.Unambiguous
                }).ToArray() };
        if (_shown is not { Ended: false, RequestId: >= 0 } frame ||
            frame.RequestId != command.GetProperty("request").GetInt64() ||
            frame.Revision != command.GetProperty("revision").GetInt64() ||
            NextBridge.Latest is not { } latest || latest.SessionId != frame.SessionId || latest.Revision != frame.Revision)
            return new { ok = false, reason = "stale UI frame" };
        switch (action)
        {
            case "focus_enter" when ScrollReady() && _scroll is { BetaBlocked: true }:
                var viewport = GetViewport();
                using (var down = new InputEventKey { Keycode = Godot.Key.Enter, Pressed = true })
                using (var up = new InputEventKey { Keycode = Godot.Key.Enter, Pressed = false })
                {
                    viewport.PushInput(down);
                    viewport.PushInput(up);
                }
                return new { ok = _scroll.BetaBlocked && _submittedRevision != frame.Revision };
            case "hold_advice" when ScrollReady():
                return new { ok = _scroll!.HoldBetaAdvice() };
            case "release_advice" when ScrollReady():
                return new { ok = true, status = _scroll!.ReleaseBetaAdvice(command.GetProperty("text").GetString()!) };
            case "decorations":
                return new { ok = true, aliases = command.GetProperty("labels").EnumerateArray()
                    .Select(x => ScrollView.TrialDecoration(x.GetString()!)).ToArray() };
            case "capture":
                // The test runner supplies an isolated directory, never a path from the socket.
                string? folder = System.Environment.GetEnvironmentVariable("ERATW_TRIAL_FRAMES");
                if (string.IsNullOrEmpty(folder) || !System.IO.Path.IsPathFullyQualified(folder))
                    return new { ok = false, reason = "capture not enabled" };
                // A minimized window may never send FramePostDraw. Request a fresh frame
                // on the render owner instead of stranding the loopback control task.
                if (GetWindow().Mode == Window.ModeEnum.Minimized)
                    return new { ok = false, reason = "window minimized" };
                RenderingServer.ForceDraw();
                if (_shown != frame || !NextBridge.Matches(frame.SessionId, frame.RequestId, frame.Revision))
                    return new { ok = false, reason = "frame changed while drawing" };
                using (var pixels = GetViewport().GetTexture().GetImage())
                {
                    string file = $"{frame.RequestId}-{Time.GetTicksUsec()}.png";
                    return new { ok = pixels.SavePng(System.IO.Path.Combine(folder, file)) == Error.Ok, file };
                }
            case "compose" when ScrollReady() && Visible(dialogue):
                dialogue!.GrabFocus();
                dialogue.Text = command.GetProperty("text").GetString() ?? "";
                dialogue.EmitSignal(LineEdit.SignalName.TextSubmitted, dialogue.Text);
                return new { ok = _submittedRevision != frame.Revision && NextBridge.Matches(frame.SessionId, frame.RequestId, frame.Revision) };
            case "resize_notice" when ScrollReady() && _scroll!.NoticeVisible:
                if (_scroll!.FindChild("NoticeGrip", true, false) is not Control grip) return new { ok = false };
                var at = grip.GetGlobalRect().GetCenter();
                var to = at + new Vector2(42, 80);
                using (var down = new InputEventMouseButton { ButtonIndex = MouseButton.Left, GlobalPosition = at, Pressed = true })
                using (var drag = new InputEventMouseMotion { GlobalPosition = to, ButtonMask = MouseButtonMask.Left })
                using (var up = new InputEventMouseButton { ButtonIndex = MouseButton.Left, GlobalPosition = to })
                {
                    grip.EmitSignal(Control.SignalName.GuiInput, down);
                    grip.EmitSignal(Control.SignalName.GuiInput, drag);
                    grip.EmitSignal(Control.SignalName.GuiInput, up);
                }
                return new { ok = grip.GetGlobalRect().GetCenter().DistanceTo(to) < 1 };
            case "key" when ScrollReady():
                return new { ok = Click(Key(command.GetProperty("text").GetString()!)) };
            case "dismiss":
                if (_scroll is { BetaLayerVisible: true }) _scroll.CloseOverlay();
                else if (ReadingHistory) CloseHistory();
                else if (_checkpointPanel.Visible) _checkpointPanel.Hide();
                else if (_playerInfo.Dialog.Visible) _playerInfo.Dialog.Hide();
                else if (_targetInfo.Dialog.Visible) _targetInfo.Dialog.Hide();
                else if (MediaPanelOpen) _mediaPanel!.EmitSignal(Window.SignalName.CloseRequested);
                else return new { ok = false };
                return new { ok = true };
            case "choose" when ScrollReady() && !Visible(_scroll!.AtlasPanel):
                string value = command.GetProperty("value").GetString()!;
                var scope = Visible(_scroll!.WindowPanel) ? (Control)_scroll.WindowPanel : _scroll;
                var option = scope.FindChildren("*", "Button", true, false).OfType<Button>()
                    .FirstOrDefault(b => Visible(b) && !b.Disabled && b.HasMeta("native_value") &&
                        b.GetMeta("native_value").AsString() == value);
                if (option is null) return new { ok = false, reason = "no enabled choice control" };
                option.GrabFocus();
                return new { ok = Click(option) && _submittedRevision == frame.Revision };
            case "choose":
                return new { ok = false, reason = "native choice blocked by current surface", art = MediaPanelOpen,
                    atlas = Visible(_scroll?.AtlasPanel), checkpoint = _checkpointPanel.Visible };
            case "advance" when ScrollReady() && frame.InputType is "EnterKey" or "AnyKey":
                _scroll!.TrialAdvance();
                return new { ok = true, submitted = _submittedRevision == frame.Revision };
            case "atlas":
                return new { ok = Click(_worldOpen) && _worldPage == WorldPage.Atlas };
            case "reading":
                GoToWorld(WorldPage.Reading, true);
                return new { ok = _worldPage == WorldPage.Reading };
            case "move":
                int index = command.GetProperty("index").GetInt32();
                if (_scroll is { } scroll && Visible(scroll.AtlasPanel))
                    return new { ok = Click(scroll.AtlasPanel.FindChild($"ScrollExit_{index}", true, false) as Button)
                        && _submittedRevision == frame.Revision };
                var button = _worldAtlas?.FindChild($"List_native_{index}", true, false) as Button;
                return new { ok = _worldPage == WorldPage.Atlas && Click(button) &&
                    _exitIntent?.Candidate.ChoiceIndex == index && Click(_depart) && _recentExitSubmission?.Request == frame.RequestId };
            case "save":
            case "load":
                int slot = command.GetProperty("slot").GetInt32();
                if (slot < 0 || !(Visible(_scroll) ? _scroll!.TrialOpenCheckpoint() : Click(_checkpoints)))
                    return new { ok = false, reason = "checkpoint toolbar unavailable" };
                if (slot < _manualSlots.Length)
                {
                    if (!Click(_manualSlots[slot]) || _checkpointSlot.Value != slot)
                        return new { ok = false, reason = "gallery slot unavailable" };
                }
                else _checkpointSlot.Value = slot;
                if (!Click(action == "save" ? _saveCheckpoint : _readCheckpoint) || _checkpointAction is not { } pending)
                    return new { ok = false, reason = "checkpoint action unavailable" };
                var completed = await pending;
                _checkpointPanel.Hide();
                return new { ok = completed };
            default:
                return new { ok = false, reason = "unknown acceptance action" };
        }
    }
}
