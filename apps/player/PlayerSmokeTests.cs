using System.Collections.Immutable;
using EraTW.Next.Runtime;
using Godot;

// Runs INSIDE the actual Godot scene tree; not a replacement Python simulation.
public partial class Player
{
    private async Task RunSmokeTestsAsync()
    {
        try
        {
            if (OS.GetCmdlineUserArgs() is ["--self-test", "--q03", var phase])
            {
                await CheckLanternAsync(phase);
                return;
            }
            Start();
            await Until(() => _request?.Prompt.Kind == InputKind.Choice);
            var oldSession = _session!;
            var oldRequest = _request!.RequestId;
            SubmitChoice(0);
            await Until(() => _request is not null && _request.RequestId != oldRequest);
            // AddText updates the document tag stack, not the Text source property.
            CheckUi(_text.GetParsedText().Contains("累计经过 10 分钟"), "Choice did not update visible output exactly once.");
            CheckUi(oldSession.Submit(new(oldSession.Id, oldRequest, "walk")) == SubmitStatus.Duplicate,
                    "Previous button remained valid.");
            Submit("name");
            await Until(() => _request?.Prompt.Kind == InputKind.Text);
            _input.Text = "测试访客";
            SubmitValue();
            await Until(() => _request?.Prompt.Kind == InputKind.Choice);
            CheckUi(_text.GetParsedText().Contains("记录称呼：测试访客"), "Typed input did not reach the driver.");
            Submit("wait");
            await Until(() => _request is null && _prompt.Text.Contains("定时等待"));
            CheckUi(_submit.Disabled && !_input.Editable, "Pure wait allowed input.");
            await Until(() => _request?.Prompt.Kind == InputKind.Choice);
            Submit("quit");
            await Until(() => _terminalShown);
            CheckUi(!_start.Disabled && _stop.Disabled, "Terminal lifecycle did not release controls.");

            await CheckLanternAsync();
            StartDriver(new ManyChoices());
            await Until(() => _request is not null);
            CheckUi(_choiceButtons.Count == PageSize, "Unbounded button allocation.");
            _offset = 32; RenderPrompt();
            CheckUi(_choiceButtons[0].Text == "Choice 32", "Pagination changed stable identity.");
            SubmitChoice(3);
            await Until(() => _terminalShown);
            CheckUi(_text.GetParsedText().Contains("selected:35"), "Page-local index leaked into engine value.");
            CheckUi(_session!.Submit(new(oldSession.Id, oldRequest, "walk")) == SubmitStatus.WrongSession,
                    "Old session input crossed the restart boundary.");

            Start();
            await Until(() => _request is not null);
            Stop();
            await Until(() => _terminalShown);
            CheckUi((await _session!.Completion).Kind == ExitKind.Cancelled, "Stop did not cancel waiting.");
            GD.Print("ERATW_PLAYER_SMOKE:PASS (synthetic UI integration; not ERB compatibility)");
            GetTree().Quit(0);
        }
        catch (Exception error)
        {
            GD.PushError($"ERATW_PLAYER_SMOKE:FAIL {error}");
            await _host.StopAsync(TimeSpan.FromSeconds(3));
            GetTree().Quit(1);
        }
    }

    private async Task CheckLanternLayoutAsync(bool narrow)
    {
        // Exercise the actual containers at logical sizes; headless has no physical window.
        var expected = narrow ? new Vector2(720, 600) : new Vector2(1100, 720);
        if (narrow)
        {
            SetAnchorsAndOffsetsPreset(LayoutPreset.TopLeft);
            Size = expected;
            _text.AddThemeFontSizeOverride("normal_font_size", 24);
        }
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var bounds = new Rect2(Vector2.Zero, expected);
        CheckUi(Size == expected && _text.IsVisibleInTree() && bounds.Encloses(_text.GetGlobalRect()),
            $"Unexpected player/text bounds: {Size}, {_text.GetGlobalRect()}");
        var paragraph = _visibleBlocks.Last();
        var parsed = _text.GetParsedText();
        CheckUi(parsed.TrimEnd().EndsWith(paragraph, StringComparison.Ordinal) &&
            paragraph.EndsWith("回到了亭子。", StringComparison.Ordinal), "M05: paragraph not in the control.");
        var scroll = _text.GetVScrollBar();
        if (_text.GetContentHeight() > _text.Size.Y)
        {
            CheckUi(_text.ScrollActive && scroll.IsVisibleInTree(), "M05: no way to reach the final line.");
            scroll.Value = scroll.MaxValue;
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        int end = parsed.TrimEnd().Length - 1;
        int first = _text.GetCharacterLine(end + 1 - "回到了亭子。".Length);
        int last = _text.GetCharacterLine(end);
        CheckUi(first >= 0 && last >= first && _text.GetLineHeight(last) > 0 &&
            _text.GetLineOffset(first) >= scroll.Value - 1 &&
            _text.GetLineOffset(last) + _text.GetLineHeight(last) <= scroll.Value + _text.Size.Y + 1 &&
            Enumerable.Range(0, _text.GetLineCount()).All(i => _text.GetLineWidth(i) <= _text.Size.X),
            $"M05: clipped text (lines {first}-{last}, scroll {scroll.Value}, size {_text.Size}).");
        foreach (var button in _choiceButtons.Take(2))
        {
            CheckUi(button.IsVisibleInTree() && !button.Disabled && button.GetGlobalRect().HasArea() &&
                bounds.Encloses(button.GetGlobalRect()), $"M05: unreachable choice {button.GetGlobalRect()}");
            button.GrabFocus();
            CheckUi(button.HasFocus(), "M05: choice cannot take focus.");
        }
        CheckUi(_request is not null && _visibleBlocks.Count == 3 && !_terminalShown,
            "M05: reading advanced the scene.");
        GD.Print($"M05 logical={Size} font={_text.GetThemeFontSize("normal_font_size")} lines={_text.GetLineCount()} scroll={scroll.Value} choices=2 initial=(0,0)");
    }

    private async Task CheckLanternAsync(string? phase = null)
    {
        async Task Open()
        {
            _lantern.EmitSignal(BaseButton.SignalName.Pressed);
            await Until(() => _request is not null);
            var blocks = _visibleBlocks.ToArray();
            CheckUi(_start.Disabled && _lantern.Disabled && _scene.Text.Contains("傍晚·河堤灯亭 · 值亭人") &&
                _backdrop.Visible && blocks.Length == 3 && blocks[0] == "已执行 0 次｜经过 0 分钟" &&
                blocks[1].StartsWith("值亭人：灯亭还没关。") && blocks[2].Length == 283 + "值亭人：".Length &&
                _text.GetParsedText().Contains("回到了亭子。"), "T05 opening or complete paragraph missing.");
            CheckUi(_choiceButtons.Where(b => b.Visible).Select(b => b.Text)
                .SequenceEqual(new[] { "沿栏杆走一圈", "坐在檐下听水" }), "T05 choices changed.");
        }

        async Task Finish(int slot, InputSubmission? replay = null)
        {
            _choiceButtons[slot].EmitSignal(BaseButton.SignalName.Pressed);
            if (replay is not null)
            {
                // The worker may finish before either immediate replay reaches the gate.
                foreach (string id in new[] { "t05.walk", "t05.listen" })
                    CheckUi(_session!.Submit(replay with { Value = id }) is SubmitStatus.Duplicate or SubmitStatus.Stopped,
                        "T05 replay was not rejected.");
            }
            await Until(() => _terminalShown);
            string line = slot == 0 ? "你看见白绳了。再往前就是桥，回头就还能看见灯。" : "这滴落得慢一点。上一滴已经顺着瓦沟进河了。";
            string state = slot == 0 ? "已执行 1 次｜经过 10 分钟" : "已执行 1 次｜经过 5 分钟";
            CheckUi((await _session!.Completion).Kind == ExitKind.Completed && !_lantern.Disabled && !_start.Disabled &&
                _choiceButtons.All(b => !b.Visible) && _visibleBlocks.Skip(3).SequenceEqual(
                    new[] { "值亭人：" + line, state, "场景结束" }) && _text.GetParsedText().Contains(state),
                "T05 must finish once with the selected line and counters.");
        }

        if (phase is not null)
        {
            CheckUi(phase is "unanswered" or "listen", "Unknown Q03 phase.");
            CheckUi(_session is null && _request is null && !_lantern.Disabled &&
                !_choiceButtons.Any(b => b.Visible), "M07: not a fresh launch.");
            await Open();
            await CheckLanternLayoutAsync(phase == "listen");
            string paragraph = _visibleBlocks.Last()["值亭人：".Length..];
            string digest = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                System.Text.Encoding.UTF8.GetBytes(paragraph))).ToLowerInvariant();
            if (phase == "listen") await Finish(1);
            GD.Print($"M07 pid={System.Environment.ProcessId} {(phase == "listen" ? "(1,5) ended once" : "(0,0) pending at close")}");
            GD.Print($"ERATW_Q03:{phase} {digest}");
            // The driver waits for this process to exit via the real close handler.
            Notification((int)NotificationWMCloseRequest);
            return;
        }

        await Open();
        var a = _session!;
        var walk = new InputSubmission(a.Id, _request!.RequestId, "t05.walk");
        foreach (string invalid in new[] { "walk", "rest", "unknown" })
            CheckUi(a.Submit(walk with { Value = invalid }) == SubmitStatus.Invalid, "Unexpected T05 choice accepted.");
        await Finish(0, walk);

        await Open();
        var b = _session!;
        CheckUi(b.Submit(walk) == SubmitStatus.WrongSession &&
            b.Submit(walk with { SessionId = b.Id }) == SubmitStatus.Expired && _visibleBlocks.Count == 3,
            "T05 stale input reached a restarted scene.");
        await Finish(1);

        var palette = _lanternPalette;
        foreach (bool missingSky in new[] { true, false })
        {
            _lanternPalette = missingSky ? (null, palette.Keeper) : (palette.Sky, null);
            await Open();
            CheckUi(_scene.Text.Contains(missingSky ? "背景缺失" : "占位缺失") && _portrait.Visible == missingSky &&
                (!missingSky || _backdrop.Color == Colors.Black), "T05 missing placeholder was not identified.");
            await Finish(0);
        }
        _lanternPalette = palette;

        // Session restart in this process, not an application cold start.
        await Open();
        Stop();
        await Until(() => _terminalShown);
        CheckUi((await _session!.Completion).Kind == ExitKind.Cancelled && _visibleBlocks.Count == 3,
            "Unanswered T05 scene advanced during cancellation.");
        await Open();
        await Finish(1);
        GD.Print("T05 Mock: (1,10) / (1,5); stale, invalid, replay rejected; both fallbacks and session restart OK");
    }

    private async Task Until(Func<bool> predicate)
    {
        var timer = System.Diagnostics.Stopwatch.StartNew();
        while (!predicate())
        {
            if (timer.Elapsed > TimeSpan.FromSeconds(8))
                throw new TimeoutException("Godot scene-tree integration timed out.");
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
    }

    private static void CheckUi(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private sealed class ManyChoices : IRuntimeDriver
    {
        public async Task RunAsync(RuntimePort port, CancellationToken token)
        {
            var choices = Enumerable.Range(0, 50)
                .Select(i => new Choice($"id-{i}", $"Choice {i}", i.ToString())).ToImmutableArray();
            var answer = await port.RequestAsync(new(InputKind.Choice, "many", choices), token);
            await port.WriteTextAsync($"selected:{answer.Value}", token: token);
        }
    }
}
