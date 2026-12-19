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
        if (action == "snapshot")
            return new { ok = true, request = _shown?.RequestId, revision = _shown?.Revision,
                page = _worldPage.ToString(), mode = _surfaceMode.ToString(), purpose = _worldStatus?.Text,
                mediaScene = MediaSceneKey, mediaActor = MediaActorKey,
                background = Texture(_mediaBackground) || Texture(_inlinePlaceArtwork),
                portrait = Texture(_mediaPortrait) || Texture(_inlineTargetArt),
                portraitLabel = MediaPortraitLabel,
                reading = Visible(_transcript) && !string.IsNullOrWhiteSpace(_transcript?.Text),
                subtitle = Visible(_stageSubtitle) && !string.IsNullOrWhiteSpace(_stageSubtitle?.Text),
                checkpoints = Visible(_checkpoints) && !_checkpoints.Disabled,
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
            case "atlas":
                return new { ok = Click(_worldOpen) && _worldPage == WorldPage.Atlas };
            case "reading":
                GoToWorld(WorldPage.Reading, true);
                return new { ok = _worldPage == WorldPage.Reading };
            case "move":
                int index = command.GetProperty("index").GetInt32();
                var button = _worldAtlas?.FindChild($"List_native_{index}", true, false) as Button;
                return new { ok = _worldPage == WorldPage.Atlas && Click(button) &&
                    _exitIntent?.Candidate.ChoiceIndex == index && Click(_depart) && _recentExitSubmission?.Request == frame.RequestId };
            case "save":
            case "load":
                int slot = command.GetProperty("slot").GetInt32();
                if (slot < 1 || !Click(_checkpoints)) return new { ok = false, reason = "checkpoint toolbar unavailable" };
                _checkpointSlot.Value = slot;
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
