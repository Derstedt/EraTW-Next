#nullable enable
using System;
using System.Globalization;
using System.Linq;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private static readonly string[] BetaEffects =
            ["gloom_filter", "vignette_pulse", "blood_splash", "screen_shake"];

        // Observe, unlike the journal/display frame, includes the immutable input authority.
        // Keep the original observation through cancellation, load and a replay attempt.
        private sealed record BetaTicket(NativeFrame Observed, int[] Choices, CancellationToken Stop);
        private BetaTicket? _betaHeld;
        private CancellationTokenSource? _betaStop;
        private EmueraThread.BetaRender? _betaDisplay;
        internal int BetaAppliedCount { get; private set; }
        internal int BetaDroppedCount { get; private set; }

        private bool BetaCurrent(NativeFrame observed) => IsVisibleInTree() && !BetaBlocked &&
            _owner.ScrollReady() && _frame.SessionId == observed.SessionId &&
            _frame.RequestId == observed.RequestId && _frame.Revision == observed.Revision &&
            _frame.DecisionId == observed.DecisionId && _frame.LoadEpoch == observed.LoadEpoch &&
            _frame.ContentEpoch == observed.ContentEpoch;

        private BetaTicket? CaptureBetaAdvice()
        {
            if (NextBridge.Observe() is not { DecisionId: { Length: > 0 } decision,
                InputControl: { Owner: "player", Pending: false, Permit: null },
                Region.Status: "observed" } observed || !BetaCurrent(observed)) return null;

            CancelBetaAdvice();
            // Keep original choice indices, even if some buttons were omitted or reordered.
            int[] choices = Menu ? Enumerable.Range(0, observed.Choices.Length).Where(i =>
            {
                var c = observed.Choices[i];
                return i < _frame.Choices.Length && _frame.Choices[i] == c &&
                    _options.Any(o => ReferenceEquals(o.Choice, _frame.Choices[i]) &&
                        o.Group is not ("其他指令" or "切换对象")) &&
                    !string.IsNullOrWhiteSpace(c.Label) && ScrollChoiceAllowed(observed, c.Value) &&
                    (observed.InputType is not ("IntValue" or "StrValue") || NativeDecision.Allows(observed, decision, c.Value));
            }).ToArray() : [];
            _betaStop = new();
            VisibilityChanged += CancelBetaAdvice;
            TreeExiting += CancelBetaAdvice;
            _veil.VisibilityChanged += CancelBetaAdvice;
            DialogueInput.FocusEntered += CancelBetaAdvice;
            _answer.FocusEntered += CancelBetaAdvice;
            return new(observed, choices, _betaStop.Token);
        }

        private void CancelBetaAdvice()
        {
            if (_betaStop is not { } stop) return;
            _betaStop = null;
            _betaDisplay = null;
            VisibilityChanged -= CancelBetaAdvice;
            TreeExiting -= CancelBetaAdvice;
            _veil.VisibilityChanged -= CancelBetaAdvice;
            DialogueInput.FocusEntered -= CancelBetaAdvice;
            _answer.FocusEntered -= CancelBetaAdvice;
            stop.Cancel();
            stop.Dispose();
        }

        internal bool HoldBetaAdvice()
        {
            if (CaptureBetaAdvice() is not { } ticket) return false;
            _betaHeld = ticket;
            return true;
        }

        internal string ReleaseBetaAdvice(string json) => _betaHeld is { } held
            ? CompleteBetaAdvice(held, json) : DropBetaAdvice("invalid");

        private Option BetaOption(int index) => _options.First(o => ReferenceEquals(o.Choice, _frame.Choices[index]));

        private void RequestBetaAdvice()
        {
            if (CaptureBetaAdvice() is not { } ticket) return;
            const string optIn = "--next-beta-local-port=";
            var ports = Godot.OS.GetCmdlineUserArgs().Where(a => a.StartsWith(optIn, StringComparison.Ordinal)).ToArray();
            if (ports.Length == 1 && ushort.TryParse(ports[0][optIn.Length..], NumberStyles.None,
                CultureInfo.InvariantCulture, out var port) && port > 0)
            {
                _ = RequestLocalBetaAdvice(ticket, port);
                return;
            }

            // Deterministic on-device ranking: prefer advertised interactions, then menu order.
            var advertised = ticket.Observed.Region!.Candidates
                .Where(c => c.Availability == "advertised" && c.Unambiguous).Select(c => c.ChoiceIndex).ToHashSet();
            var actions = ticket.Choices.OrderByDescending(i => advertised.Contains(i))
                .ThenByDescending(i => BetaOption(i).Interaction).Take(3).ToArray();
            string json = actions.Length > 0 ? JsonSerializer.Serialize(new { suggested_actions = actions }) :
                JsonSerializer.Serialize(new { suggested_actions = actions, overlay = "vignette_pulse",
                    text = Menu ? "此刻没有可推荐的行动，请按原提示操作。" : "静听片刻，让这句话在心里多停一会儿。" });
            CompleteBetaAdvice(ticket, json, "离线");
        }

        private static string BetaPrompt(BetaTicket ticket)
        {
            // RegionPerson.Id embeds the session GUID. Only the actual numeric character index is needed.
            var ids = ticket.Observed.Region!.People.Select(p => p.Index).Distinct().ToArray();
            var scope = JsonSerializer.Serialize(new { character_ids = ids, choice_indices = ticket.Choices,
                overlays = BetaEffects });
            var example = JsonSerializer.Serialize(new { suggested_actions = ticket.Choices.Take(1).ToArray(),
                overlay = BetaEffects[1], text = "…" });
            return scope + "\n仅返回 JSON。可选：当前行动索引（零基）、单个特效、一句纯文本。正例：" + example +
                "。反例：{\"suggested_actions\":[-1],\"submit\":true}。禁止代选、修改或其他字段。";
        }

        // Only a player click plus an explicit port enables this loopback-only adapter.
        // No endpoint discovery, redirect, proxy, credentials, transcript, labels or save data.
        private async Task RequestLocalBetaAdvice(BetaTicket ticket, ushort port)
        {
            const int timeoutMs = 8000;
            long started = System.Environment.TickCount64;
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(ticket.Stop);
            deadline.CancelAfter(timeoutMs);
            string? reply = null;
            try
            {
                using var client = new System.Net.Http.HttpClient(new SocketsHttpHandler {
                    AllowAutoRedirect = false, UseProxy = false, UseCookies = false, ActivityHeadersPropagator = null
                }) { MaxResponseContentBufferSize = 32768 };
                string body = JsonSerializer.Serialize(new { model = "local", stream = false, max_tokens = 256,
                    messages = new[] { new { role = "user", content = BetaPrompt(ticket) } } });
                using var content = new StringContent(body, Encoding.UTF8, "application/json");
                using var response = await client.PostAsync($"http://127.0.0.1:{port}/v1/chat/completions", content, deadline.Token);
                response.EnsureSuccessStatusCode();
                using var envelope = JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync(deadline.Token),
                    new JsonDocumentOptions { MaxDepth = 16 });
                if (envelope.RootElement.TryGetProperty("choices", out var choices) && choices.GetArrayLength() > 0 &&
                    choices[0].TryGetProperty("message", out var message) && message.TryGetProperty("content", out var value))
                    reply = value.GetString();
            }
            catch (Exception error) when (error is HttpRequestException or OperationCanceledException or
                JsonException or InvalidOperationException or System.IO.IOException or ArgumentException)
            { /* Never display provider errors or untrusted response bodies. */ }

            // Resume on Godot's captured main context; a late success cannot overtake a deadline.
            if (!Godot.GodotObject.IsInstanceValid(this)) return;
            bool expired = deadline.IsCancellationRequested || System.Environment.TickCount64 - started >= timeoutMs;
            CompleteBetaAdvice(ticket, expired ? null : reply, "本机");
        }

        private static EmueraThread.BetaRender? ParseBetaAdvice(BetaTicket ticket, string? json)
        {
            if (string.IsNullOrWhiteSpace(json) || json.Length > 8192) return null;
            string body = json.Trim();
            if (body.Length >= 6 && body.StartsWith("```", StringComparison.Ordinal) && body.EndsWith("```", StringComparison.Ordinal))
            {
                body = body[3..^3].Trim();
                if (body.StartsWith("json", StringComparison.OrdinalIgnoreCase)) body = body[4..].TrimStart();
            }
            try
            {
                using var doc = JsonDocument.Parse(body, new JsonDocumentOptions { AllowTrailingCommas = true, MaxDepth = 12 });
                var root = doc.RootElement;
                if (root.ValueKind != JsonValueKind.Object) return null;
                var actions = new System.Collections.Generic.List<int>();
                if (root.TryGetProperty("suggested_actions", out var list) && list.ValueKind == JsonValueKind.Array)
                    foreach (var item in list.EnumerateArray())
                    {
                        if (item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out int i) &&
                            ticket.Choices.Contains(i) && !actions.Contains(i)) actions.Add(i);
                    }
                string? overlay = root.TryGetProperty("overlay", out var effect) && effect.ValueKind == JsonValueKind.String &&
                    effect.GetString() is { } name && BetaEffects.Contains(name) ? name : null;
                string? text = root.TryGetProperty("text", out var line) && line.ValueKind == JsonValueKind.String
                    ? line.GetString()?.Trim() : null;
                if (text is not { Length: > 0 and <= 120 } || text.Any(ch => char.IsControl(ch) ||
                    char.GetUnicodeCategory(ch) == UnicodeCategory.Format || ch is '[' or ']' or '<' or '>' or '\uFFFD')) text = null;
                return actions.Count == 0 && overlay is null && text is null ? null : new(actions.ToArray(), overlay, text);
            }
            catch (Exception error) when (error is JsonException or InvalidOperationException or ArgumentException)
            { return null; }
        }

        private string DropBetaAdvice(string reason)
        {
            ++BetaDroppedCount;
            Godot.GD.Print("ERATW_BETA_ADVICE_DROP:" + reason);
            return reason;
        }

        private string CompleteBetaAdvice(BetaTicket ticket, string? json, string source = "建议")
        {
            var candidate = ParseBetaAdvice(ticket, json);
            var observed = ticket.Observed;
            bool current = !ticket.Stop.IsCancellationRequested && BetaCurrent(observed);
            string result = EmueraThread.instance.CommitNextBetaAdvice(observed, current, candidate, ref _betaDisplay);
            if (result != "applied")
            {
                if (result == "invalid") ShowBetaMessage("暂时没有可用建议，可继续当前操作。");
                return DropBetaAdvice(result);
            }

            // Drain the committed slot synchronously. No modal, input dispatch or story redisplay.
            var display = _betaDisplay!;
            _betaDisplay = null;
            if (display.Actions.Length != 0 && !UpdateSuggestions(observed, display.Actions)) return DropBetaAdvice("stale");
            string hint = string.Join("、", display.Actions.Take(3).Select(i => BetaOption(i).Title));
            if (display.Text is not null) hint += (hint.Length == 0 ? "" : " · ") + display.Text;
            if (display.Overlay is not null) PlayBetaEffect(display.Overlay);
            if (hint.Length != 0) ShowBetaMessage(source + " · " + hint);
            ++BetaAppliedCount;
            return result;
        }

        private string BetaModPreview()
        {
            // tools/authoring/render_proposal.py: status() hashes sorted, compact JSON for
            // an empty author workspace. Generate only FIELDS values from the player's controls.
            var stock = new { motif = "off", paper = "system", portrait = "center" };
            var baseline = JsonSerializer.SerializeToUtf8Bytes(new { generation = 0, profile = stock });
            string revision = Convert.ToHexString(SHA256.HashData(baseline)).ToLowerInvariant();
            var changes = new { paper = _night ? "night" : "warm", motif = _still ? "static" : "subtle" };
            string draft = JsonSerializer.Serialize(new { version = 1, @base = revision, changes });
            var diff = new {
                paper = new { @from = stock.paper, to = changes.paper },
                motif = new { @from = stock.motif, to = changes.motif }
            };
            return "外观提案 · 当前纸色与动效（只读）\n" + draft +
                "\nDiff · 相对空白作者工作区\n" + JsonSerializer.Serialize(diff) +
                "\n切换纸色或动效后可重新预览。不安装，不修改游戏。";
        }
    }
}
