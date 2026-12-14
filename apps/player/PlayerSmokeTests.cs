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

    private async Task CheckLanternAsync()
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
