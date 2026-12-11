using System.Collections.Immutable;
using EraTW.Next.Runtime;
using Xunit;

namespace EraTW.Next.Tests;

public sealed class RuntimeSessionTests
{
    private static InputPrompt Prompt(RuntimeSession s, long request = 1) =>
        new(new InputTicket(s.Id, request), "IntValue", true, false, -1, 1);
    private static ImmutableArray<DisplayRow> Rows(string text = "原样保留") =>
        [new DisplayRow(0, text, ImmutableArray<Choice>.Empty)];

    [Fact] public void DifferentStartsHaveDifferentIdentity() =>
        Assert.NotEqual(new RuntimeSession().Id, new RuntimeSession().Id);

    [Theory] [InlineData(0)] [InlineData(-1)]
    public void InvalidCapacityIsRejected(int capacity) =>
        Assert.Throws<ArgumentOutOfRangeException>(() => new RuntimeSession(capacity));

    [Fact] public void NoPromptRejectsInput()
    {
        var s = new RuntimeSession();
        Assert.Equal(SubmitResult.Stale, s.Submit(s.CreateCommand(Prompt(s).Ticket, "1")));
    }

    [Fact] public void OldSessionInputCannotReachNewSession()
    {
        var old = new RuntimeSession(); var next = new RuntimeSession();
        next.ObservePrompt(Prompt(next));
        Assert.Equal(SubmitResult.Stale, next.Submit(old.CreateCommand(Prompt(old).Ticket, "1")));
    }

    [Fact] public void TimerAdvanceRejectsPreviouslyDisplayedChoice()
    {
        var s = new RuntimeSession(); var p = Prompt(s);
        s.ObservePrompt(p); var c = s.CreateCommand(p.Ticket, "1");
        s.ObservePrompt(Prompt(s, 2));
        Assert.Equal(SubmitResult.Stale, s.Submit(c));
    }

    [Fact] public void SlotStaysOccupiedUntilActualExecutionEnds()
    {
        var s = new RuntimeSession(); var p = Prompt(s); s.ObservePrompt(p);
        var c = s.CreateCommand(p.Ticket, "1");
        Assert.Equal(SubmitResult.Queued, s.Submit(c));
        Assert.Same(c, s.TakeInput()); Assert.Null(s.TakeInput());
        s.ObservePrompt(Prompt(s, 2));
        Assert.Equal(SubmitResult.Busy, s.Submit(s.CreateCommand(Prompt(s, 2).Ticket, "2")));
        s.CompleteInput(c);
        Assert.Equal(SubmitResult.Queued, s.Submit(s.CreateCommand(Prompt(s, 2).Ticket, "2")));
    }

    [Fact] public void SameCommandIsNotReappliedAfterRejectedValue()
    {
        var s = new RuntimeSession(); var p = Prompt(s); s.ObservePrompt(p);
        var c = s.CreateCommand(p.Ticket, "not-a-number");
        Assert.Equal(SubmitResult.Queued, s.Submit(c));
        Assert.Same(c, s.TakeInput()); s.CompleteInput(c); s.ObservePrompt(p);
        Assert.Equal(SubmitResult.Duplicate, s.Submit(c));
        Assert.Equal(SubmitResult.Queued, s.Submit(s.CreateCommand(p.Ticket, "7")));
    }

    [Fact] public void OutOfOrderCommandsAreNotReplayed()
    {
        var s = new RuntimeSession(); var p = Prompt(s); s.ObservePrompt(p);
        var first = s.CreateCommand(p.Ticket, "x"); var second = s.CreateCommand(p.Ticket, "y");
        Assert.Equal(SubmitResult.Queued, s.Submit(second));
        s.TakeInput(); s.CompleteInput(second); s.ObservePrompt(p);
        Assert.Equal(SubmitResult.Duplicate, s.Submit(first));
    }

    [Fact] public async Task RacingSendersReserveExactlyOneInput()
    {
        var s = new RuntimeSession(); var p = Prompt(s); s.ObservePrompt(p);
        var results = await Task.WhenAll(Enumerable.Range(0, 64).Select(i => Task.Run(() =>
            s.Submit(s.CreateCommand(p.Ticket, i.ToString())))));
        Assert.Single(results.Where(x => x == SubmitResult.Queued));
        Assert.NotNull(s.TakeInput());
    }

    [Fact] public void UnrelatedCompletionCannotClearReservation()
    {
        var s = new RuntimeSession(); var p = Prompt(s); s.ObservePrompt(p);
        var c = s.CreateCommand(p.Ticket, "1"); s.Submit(c);
        Assert.Throws<InvalidOperationException>(() => s.CompleteInput(c with { Value = "2" }));
        Assert.Same(c, s.TakeInput());
    }

    [Fact] public void ForeignPromptIsRejected()
    {
        var s = new RuntimeSession();
        Assert.Throws<ArgumentException>(() => s.ObservePrompt(Prompt(new RuntimeSession())));
    }

    [Fact] public void StoppingRejectsInputAndDoesNotConsumeQueuedWork()
    {
        var s = new RuntimeSession(); var p = Prompt(s); s.ObservePrompt(p);
        var c = s.CreateCommand(p.Ticket, "1"); s.Submit(c); s.RequestStop();
        Assert.Null(s.TakeInput()); Assert.Equal(SubmitResult.Stopped, s.Submit(c));
    }

    [Fact] public async Task FullQueueUsesBackpressureRatherThanDropping()
    {
        var s = new RuntimeSession(1); await s.PublishAsync(Rows("first"), null);
        var second = s.PublishAsync(Rows("second"), null).AsTask();
        Assert.False(second.IsCompleted);
        Assert.Equal("first", (await s.Frames.ReadAsync()).Rows[0].Text);
        await second.WaitAsync(TimeSpan.FromSeconds(5));
        Assert.Equal("second", (await s.Frames.ReadAsync()).Rows[0].Text);
    }

    [Fact] public async Task StopWakesProducerBlockedBySlowRenderer()
    {
        var s = new RuntimeSession(1); await s.PublishAsync(Rows(), null);
        var blocked = s.PublishAsync(Rows(), null).AsTask();
        s.RequestStop();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => blocked.WaitAsync(TimeSpan.FromSeconds(5)));
    }

    [Fact] public async Task FaultIsVisibleWithoutQueueCapacity()
    {
        var s = new RuntimeSession(1); await s.PublishAsync(Rows(), null);
        s.Finish("real engine failed");
        Assert.Equal("real engine failed", s.Termination!.Error);
        Assert.True(s.IsStopping);
        s.Finish("overwrite attempt");
        Assert.Equal("real engine failed", s.Termination.Error);
    }

    [Fact] public async Task StopAndFinishAreIdempotent()
    {
        var s = new RuntimeSession();
        s.RequestStop(); s.RequestStop(); s.Finish(); s.Finish();
        Assert.True(s.Termination!.StopRequested);
        Assert.False(await s.Frames.WaitToReadAsync());
    }

    [Fact] public async Task TenThousandFramesKeepOrderingAndUnicode()
    {
        var s = new RuntimeSession(4);
        var producer = Task.Run(async () =>
        {
            for (var i = 0; i < 10000; i++) await s.PublishAsync(Rows($"台词{i}"), null);
            s.Finish();
        });
        var count = 0;
        await foreach (var frame in s.Frames.ReadAllAsync())
        {
            Assert.Equal(++count, frame.Sequence);
            Assert.Equal($"台词{count - 1}", frame.Rows[0].Text);
            Assert.Equal(s.Id, frame.SessionId);
        }
        await producer.WaitAsync(TimeSpan.FromSeconds(10));
        Assert.Equal(10000, count);
    }

    [Fact] public async Task ImmutableFramesDoNotShareMutableEngineCollections()
    {
        var s = new RuntimeSession(); var rows = Rows("before");
        await s.PublishAsync(rows, null); rows = rows.SetItem(0, rows[0] with { Text = "after" });
        Assert.Equal("before", (await s.Frames.ReadAsync()).Rows[0].Text);
    }
}
