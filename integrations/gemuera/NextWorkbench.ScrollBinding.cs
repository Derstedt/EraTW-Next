#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private ScrollView? _scroll;
    private NativeFrame? _boundScroll, _scrollWait;
    private long _scrollThrough, _scrollStart;
    private string _scrollText = "", _scrollNotice = "";

    // Only authored speech and interaction sources belong on the dialogue paper.
    // Unknown material remains available in the current information window.
    private static bool StorySource(string? source) => source is not null &&
        (source.StartsWith("M_KOJO_", StringComparison.OrdinalIgnoreCase) ||
         source.StartsWith("KOJO_", StringComparison.OrdinalIgnoreCase) ||
         source.StartsWith("EVENTCOM", StringComparison.OrdinalIgnoreCase) ||
         source.StartsWith("COM", StringComparison.OrdinalIgnoreCase) && source.Length > 3 &&
         source[3..].All(char.IsAsciiDigit) && source != "COM400");

    private static bool MapOutput(string? source) => source is "GETMAP" or "DRAW_MAP" or "DRAW_COLOREDMAP";
    private ScreenLine? _scrollLine;

    private void BuildScrollView()
    {
        if (!MediaEnabled || !OS.GetCmdlineUserArgs().Contains("--next-scroll")) return;
        _fixedCanvasPreview = true;
        _scroll = new ScrollView { Name = "ScrollView", Visible = false };
        AddChild(_scroll);
        MoveChild(_historyWindow, -1);
        _scroll.Build(this, _mediaRoot);
        ApplyNativeSurface();
    }

    private bool MountedScroll(NativeFrame f) => _scroll is not null && MediaEnabled &&
        f.Region is { Status: "observed", ProfileId: "n01-tw-a-4910" };

    // Only the display copy loses missing-sprite placeholders. Values, receipts,
    // the native screen and the ordered history retain the exact strings.
    private static string ScrollText(string text)
    {
        int start = 0;
        while ((start = text.IndexOf("<img ", start, StringComparison.OrdinalIgnoreCase)) >= 0)
        {
            int end = text.IndexOf('>', start);
            if (end < 0) return text[..start].Trim();
            text = text.Remove(start, end - start + 1);
        }
        return text.Trim();
    }

    private void ObserveScrollPrint(NativeEvent entry)
    {
        if (_scroll is null) return;
        if (entry.Kind is "begin" or "clear")
        {
            _scrollWait = null; _scrollLine = null; _scrollText = _scrollNotice = "";
            _scrollStart = _scrollThrough = entry.Sequence;
        }
        if (entry.State is not { RequestId: >= 0 } frame || !MountedScroll(frame)) return;
        bool same = (NativeDecision.KeepsTextDraft(_scrollWait, frame) || NativeDecision.KeepsChoicePage(_scrollWait, frame)) &&
            _scrollWait?.ContentEpoch == frame.ContentEpoch;
        if (!same) _scrollStart = _scrollThrough;
        _scrollThrough = entry.Sequence;
        _scrollWait = frame;
        _scrollLine = null;
        var lines = new System.Collections.Generic.List<string>();
        var notices = new System.Collections.Generic.List<string>();
        // Walk the already mutated screen, not the append log: removed and trimmed
        // lines cannot leak into a later question. Button rows have their own UI.
        for (var node = _screen.Last; node is not null && node.Value.Sequence > _scrollStart; node = node.Previous)
        {
            var line = node.Value;
            if (MapOutput(line.Function)) continue;
            string text = ScrollText(line.Raw);
            if (text.Length == 0 || frame.Choices.Any(c => c.Label.Trim() == text)) continue;
            if (text.Length > 8 && text.All(ch => char.IsWhiteSpace(ch) || "─━═┌┐└┘│├┤┬┴┼+-=|*#_　".Contains(ch))) continue;
            if (line.MenuPreview is not null || (line.Voice is null && !_screenRoles.ContainsKey(line.Sequence) && !StorySource(line.Function)))
            {
                string notice = line.MenuPreview ?? line.Raw;
                notices.Add(ScrollView.TrialDecoration(notice) ?? ScrollText(notice));
                continue;
            }
            if (lines.Count == 0) _scrollLine = line;
            else _scrollLine = null;
            lines.Add(text);
        }
        lines.Reverse();
        _scrollText = string.Join("\n", lines);
        notices.Reverse();
        _scrollNotice = string.Join("\n", notices);

    }

    private bool ScrollSafe(NativeFrame f) => MountedScroll(f) && !NativeSurfaceActive && !Exploring && !ReadingHistory &&
        !EditingPalette && !MediaPanelOpen && !_closing && !_transitioning && _presentationFailure is null &&
        f is { Ended: false, Error: null, RequestId: >= 0, TrialScrollInput: true } &&
        !NeedsNativePresentation(f) && !MustKeepNativeVisible() &&
        _submittedRevision != f.Revision && NextBridge.Matches(f.SessionId, f.RequestId, f.Revision);

    private bool ScrollReady() => _scroll is { Visible: true } && _shown is { } f &&
        ReferenceEquals(_boundScroll, f) && ScrollSafe(f) && _playerCanSubmit && NextBridge.CanSubmitPlayer(f);

    private void SyncScrollView()
    {
        if (_scroll is not { } ui || ReadingHistory || MediaPanelOpen) return;
        bool active = false;
        if (_shown is { } f && ScrollSafe(f))
        {
            active = true;
            ui.BindMedia(_mediaBackground?.Texture, _mediaPortrait?.Texture);
            if (!ReferenceEquals(_boundScroll, f))
            {
                _boundScroll = f;
                bool reading = f.InputType is "EnterKey" or "AnyKey";
                string speaker = reading && _scrollLine is { } line ? LiveSpeakerName(line) ?? "" : "";
                ui.Present(f, !reading, speaker, _scrollText);
                if (TravelReady(f)) ui.BindAtlas(f, true);
            }
        }
        else if (ui.Visible && !NativeSurfaceActive && !Exploring && !EditingPalette && !_closing &&
            _presentationFailure is null && _shown is { Ended: false, Error: null } pending &&
            NextBridge.Latest is not { Ended: true } && MountedScroll(pending))
        {
            // Hold an inert composition while the VM advances or the cursor catches up.
            ui.CancelGesture();
            return;
        }
        if (ui.Visible == active) return;
        _hostArea.GetParent<Control>().Visible = !active;
        ui.Visible = active;
        if (active) ui.FocusWait();
        else
        {
            _boundScroll = null;
            ui.CancelGesture();
            if (NativeSurfaceActive && !_native.InputSuspended) _native.GrabFocus();
            else if (!Exploring && !EditingPalette && !_closing) _transcript.GrabFocus();
        }
    }

    private void DispatchScroll(NativeFrame frame, NativeChoice? selected)
    {
        if (!ReferenceEquals(frame, _shown) || !ScrollReady()) return;
        if (selected is null)
        {
            if (frame.InputType is not ("EnterKey" or "AnyKey") || frame.Choices.Length != 0) return;
        }
        else if (!_scroll!.Menu || !frame.Choices.Any(c => ReferenceEquals(c, selected)) ||
            !ScrollOptionAllowed(frame, selected)) return;
        if (Submit(frame, selected?.Value ?? "")) _scroll!.LeaveScrollWait();
    }

    private static bool ScrollOptionAllowed(NativeFrame frame, NativeChoice choice) =>
        ScrollChoiceAllowed(frame, choice.Value) &&
        (frame.InputType is not ("IntValue" or "StrValue") || frame.DecisionId is not { } id ||
         NativeDecision.Allows(frame, id, choice.Value));

    private static bool ScrollChoiceAllowed(NativeFrame frame, string value)
    {
        var region = frame.Region!;
        foreach (var candidate in region.Candidates.Where(c => c.Value == value))
        {
            if (candidate.Availability == "gate-denied") return false;
            if (candidate.Kind == "exit" && (!candidate.Unambiguous || candidate.Room == region.Current?.Room ||
                ObservedExitPlace(region, candidate) is null)) return false;
        }
        return true;
    }
}
