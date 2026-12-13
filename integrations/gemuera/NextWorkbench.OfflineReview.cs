#nullable enable
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record ReviewTools(string Python, string Root, string Endpoint, string Database, string Profile, string Library);
    private sealed record ReviewRoot(Guid Session, long Epoch, long Root, long Command, long First);
    private sealed record ReviewTicket(NativeFrame Frame, ReviewRoot Root, long Generation);
    private ReviewTools? _reviewTools;
    private ReviewRoot? _reviewRoot;
    private ReviewTicket? _reviewTicket;
    private Button? _reviewButton;
    private VBoxContainer _reviewPane = null!;
    private RichTextLabel _reviewText = null!;
    private Label _reviewStatus = null!;
    private Task<string?>? _reviewTask;
    private CancellationTokenSource? _reviewCancel;
    private long _reviewGeneration;
    private string? _reviewFixtureGate, _reviewFixtureOriginal;
    private bool _reviewFixtureStarted, _reviewFixtureShown, _reviewFixtureSlowStarted;
    private ReviewTicket? _reviewFixtureInFlight;

    private void ConfigureOfflineReview()
    {
        var args = OS.GetCmdlineUserArgs();
        string? PathOption(string flag)
        {
            var value = args.FirstOrDefault(a => a.StartsWith(flag + "=", StringComparison.Ordinal))?[(flag.Length + 1)..];
            return value is not null && Path.IsPathFullyQualified(value) ? value : null;
        }
        if (PathOption("--next-review-python") is not { } python || PathOption("--next-review-root") is not { } root ||
            PathOption("--next-control") is not { } endpoint || PathOption("--next-review-database") is not { } db ||
            PathOption("--next-review-profile") is not { } profile || PathOption("--next-review-library") is not { } library)
            return;
        _reviewTools = new(python, root, endpoint, db, profile, library);
        _reviewFixtureGate = PathOption("--next-review-test-gate");
    }

    private void BuildOfflineReview(HBoxContainer heading, VBoxContainer column)
    {
        if (_reviewTools is null) return;
        _reviewButton = new Button { Name = "OfflineReviewOpen", Text = "本地补充", Visible = false,
            TooltipText = "只读取上一段已结算口上的本地审核补充，不改原文或推进游戏。" };
        _reviewButton.Pressed += BeginOfflineReview;
        heading.AddChild(_reviewButton);
        _reviewPane = new VBoxContainer { Name = "OfflineReviewPane", Visible = false };
        _reviewPane.AddThemeConstantOverride("separation", 4);
        _reviewStatus = new Label { Text = "上一段口上 · 本地已审核补充",
            AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _railAccentLabels.Add(_reviewStatus);
        _reviewPane.AddChild(_reviewStatus);
        _reviewText = new RichTextLabel { Name = "OfflineReviewText", BbcodeEnabled = false,
            AutowrapMode = TextServer.AutowrapMode.WordSmart, SelectionEnabled = true,
            CustomMinimumSize = new Vector2(0, 74), AccessibilityName = "本地已审核补充，不是原文" };
        _reviewPane.AddChild(_reviewText);
        column.AddChild(_reviewPane);
    }

    private void ObserveReviewRoot(NativeEvent entry)
    {
        if (entry.Kojo is { Phase: "enter", Event: "COMMAND", EventNumber: 300,
                Source.Function: "KOJO_MESSAGE_SEND", CommandRequestId: { } command } trace &&
            trace.CallId == trace.RootId)
            _reviewRoot = new(entry.SessionId, trace.Epoch, trace.RootId, command, entry.Sequence - 1);
    }

    private bool ReviewAvailable(NativeFrame? live)
    {
        return _reviewTools is not null && _reviewButton is not null && !_closing && !_transitioning &&
            !ReadingHistory && !Exploring && !EditingPalette && _modern.IsVisibleInTree() && _modern.Size.Y >= 470 &&
            _reviewRoot is { } root && live is { Ended: false, RequestId: >= 0, DecisionId: not null,
                Kojo.Status: "observed",
                Region.Action: { Function: "COM300", FollowingTrainWait: not null } action } &&
            _shown?.SessionId == live.SessionId && _shown.RequestId == live.RequestId && _shown.Revision == live.Revision &&
            live.SessionId == root.Session && live.Kojo.Epoch == root.Epoch &&
            action.RequestId == root.Command && action.FollowingRequestId == live.RequestId;
    }

    private static bool ReviewInputClear(NativeFrame live) =>
        NextBridge.Observe() is { InputControl.Pending: false } current &&
        current.SessionId == live.SessionId && current.RequestId == live.RequestId && current.Revision == live.Revision;

    private void FinishOfflineReview()
    {
        _reviewCancel?.Cancel();
        _reviewCancel?.Dispose();
        _reviewCancel = null;
        _reviewTask = null;
        _reviewTicket = null;
        _reviewGeneration++;
        if (_reviewButton is null) return;
        _reviewPane.Hide();
        _reviewText.Text = "";
        _reviewButton.Text = "本地补充";
        _reviewButton.Disabled = false;
        if (_reviewFixtureShown)
        {
            GD.Print("ERATW_OFFLINE_REVIEW_CLEARED:PASS");
            _reviewFixtureShown = false;
        }
    }

    private void BeginOfflineReview()
    {
        if (_reviewTicket is not null) { FinishOfflineReview(); return; }
        var live = NextBridge.Latest;
        if (!ReviewAvailable(live) || live is null || !ReviewInputClear(live)) return;
        var ticket = _reviewTicket = new(live, _reviewRoot!, ++_reviewGeneration);
        var cancel = _reviewCancel = new();
        var tools = _reviewTools!;
        var token = cancel.Token;
        _reviewTask = Task.Run(() => ReadOfflineReviewAsync(tools, ticket, token));
        _reviewButton!.Text = "取消读取";
    }

    private static async Task<string?> ReadOfflineReviewAsync(ReviewTools tools, ReviewTicket ticket, CancellationToken stop)
    {
        var info = new ProcessStartInfo(tools.Python)
        {
            WorkingDirectory = tools.Root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = new UTF8Encoding(false, true)
        };
        foreach (string arg in new[] { "-m", "tools.player_offline_once", "--native-endpoint", tools.Endpoint,
            "--database", tools.Database, "--profile", tools.Profile, "--library", tools.Library }) info.ArgumentList.Add(arg);
        using var shell = new Process { StartInfo = info };
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(stop);
        timeout.CancelAfter(TimeSpan.FromSeconds(8));
        var wait = new { ticket.Frame.SessionId, ticket.Frame.DecisionId, ticket.Frame.RequestId, ticket.Frame.Revision };
        bool started = false;
        try
        {
            if (!(started = shell.Start())) return null;
            shell.BeginErrorReadLine(); // Never render subprocess errors or local paths.
            var root = ticket.Root;
            string request = JsonSerializer.Serialize(new { wait, generation = ticket.Generation, execution = new
                { session = root.Session, epoch = root.Epoch, root = root.Root, command_request = root.Command, first = root.First } });
            await shell.StandardInput.WriteLineAsync(request.AsMemory(), timeout.Token).ConfigureAwait(false);
            shell.StandardInput.Close();
            var buffer = new char[8193];
            int count = await shell.StandardOutput.ReadBlockAsync(buffer.AsMemory(), timeout.Token).ConfigureAwait(false);
            if (count >= buffer.Length) return null;
            await shell.WaitForExitAsync(timeout.Token).ConfigureAwait(false);
            if (shell.ExitCode != 0) return null;
            using var response = JsonDocument.Parse(new string(buffer, 0, count));
            var payload = response.RootElement;
            if (payload.GetProperty("status").GetString() != "ready" ||
                payload.GetProperty("generation").GetInt64() != ticket.Generation) return null;
            var observed = payload.GetProperty("wait");
            if (observed.GetProperty("SessionId").GetGuid() != wait.SessionId ||
                observed.GetProperty("DecisionId").GetString() != wait.DecisionId ||
                observed.GetProperty("RequestId").GetInt64() != wait.RequestId ||
                observed.GetProperty("Revision").GetInt64() != wait.Revision) return null;
            return payload.GetProperty("text").GetString();
        }
        catch (Exception error) when (error is OperationCanceledException or IOException or InvalidOperationException
            or JsonException or System.ComponentModel.Win32Exception or ArgumentException or FormatException
            or UnauthorizedAccessException or System.Collections.Generic.KeyNotFoundException)
        { return null; }
        finally
        {
            if (started)
            {
                try { if (!shell.HasExited) shell.Kill(entireProcessTree: true); }
                catch (Exception error) when (error is InvalidOperationException or System.ComponentModel.Win32Exception or NotSupportedException) { }
            }
        }
    }

    private void PumpOfflineReview()
    {
        if (_reviewButton is null) return;
        var live = NextBridge.Latest;
        bool available = ReviewAvailable(live);
        if (_reviewTicket is { } ticket &&
            (!available || !ReferenceEquals(ticket.Frame, live) || !ReviewInputClear(ticket.Frame)))
            FinishOfflineReview();
        if (!available && _reviewButton.HasFocus() && _modern.IsVisibleInTree() &&
            !ReadingHistory && !EditingPalette && !Exploring) _transcript.GrabFocus();
        _reviewButton.Visible = available;
        if (_reviewTask is { IsCompleted: true } finished && _reviewTicket is { } finishedTicket)
        {
            _reviewTask = null;
            _reviewButton.Disabled = false;
            if (available && ReferenceEquals(finishedTicket.Frame, NextBridge.Latest) &&
                finishedTicket.Generation == _reviewGeneration && ReviewInputClear(finishedTicket.Frame) &&
                finished.GetAwaiter().GetResult() is { Length: > 0 } text)
            {
                _reviewText.Text = text; // Plain text, never BBCode, cues, or original journal data.
                _reviewPane.Show();
                _reviewButton.Text = "收起补充";
                if (_reviewFixtureStarted && !_reviewFixtureShown && _reviewFixtureOriginal == _transcript.Text &&
                    _reviewText.Text == "The sound of the river lingers.")
                {
                    _reviewFixtureShown = true;
                    GD.Print("ERATW_OFFLINE_REVIEW_UI:PASS literal=true originalUntouched=true sameWait=true");
                }
            }
            else FinishOfflineReview();
        }
        if (_reviewFixtureGate is not null && live?.Region?.ProfileId == "original-neutral-H07")
            PumpOfflineReviewFixture(live, available, _reviewFixtureGate);
    }

    private void PumpOfflineReviewFixture(NativeFrame live, bool available, string gate)
    {
        if (_reviewFixtureInFlight is { } earlier)
        {
            if (live.SessionId == earlier.Frame.SessionId && live.RequestId != earlier.Frame.RequestId &&
                _reviewTicket is null && _reviewTask is null && !_reviewPane.Visible && _reviewText.Text.Length == 0)
            {
                _reviewFixtureInFlight = null;
                GD.Print("ERATW_OFFLINE_REVIEW_INFLIGHT:PASS sameSessionNewWait=true oldPaneEmpty=true");
            }
            return;
        }
        if (available && !_reviewFixtureSlowStarted && File.Exists(gate + ".slow"))
        {
            _reviewButton!.EmitSignal(BaseButton.SignalName.Pressed);
            if (_reviewTicket is { } pending)
            {
                _reviewFixtureSlowStarted = true;
                _reviewFixtureInFlight = pending;
            }
        }
        if (available && !_reviewFixtureStarted && File.Exists(gate))
        {
            _reviewFixtureStarted = true;
            _reviewFixtureOriginal = _transcript.Text;
            _reviewButton!.EmitSignal(BaseButton.SignalName.Pressed);
        }
    }
}
