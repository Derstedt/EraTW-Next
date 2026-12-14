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
