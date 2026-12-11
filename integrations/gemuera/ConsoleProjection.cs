using System;
using System.Collections.Immutable;
using System.Globalization;
using System.Threading;
using EraTW.Next.Runtime;

namespace MinorShift.Emuera.GameView;

internal sealed partial class EmueraConsole
{
    private long _nextDisplayRevision;
    private long _nextCapturedRevision = -1;
    private long _nextCapturedRequest = long.MinValue;
    private int _nextCapturedGeneration = -1;
    private bool _nextCapturedWait;
    private ImmutableArray<DisplayRow> _nextRows = ImmutableArray<DisplayRow>.Empty;
    private long _nextRowsRevision = -1;
    private int _nextRowsGeneration = -1;

    // A dirty counter is safe inside nested legacy display locks. It never blocks on the UI.
    internal void NextDisplayChanged() => Interlocked.Increment(ref _nextDisplayRevision);
    internal bool NextCanCapture => !Monitor.IsEntered(displayLineLock);
    internal long NextRequestId => inputReq?.ID ?? -1;

    internal bool NextSnapshotChanged()
    {
        long revision = Interlocked.Read(ref _nextDisplayRevision);
        bool waiting = IsWaitingInput;
        bool changed = revision != _nextCapturedRevision || waiting != _nextCapturedWait
            || NextRequestId != _nextCapturedRequest || LastButtonGeneration != _nextCapturedGeneration;
        _nextCapturedRevision = revision;
        _nextCapturedWait = waiting;
        _nextCapturedRequest = NextRequestId;
        _nextCapturedGeneration = LastButtonGeneration;
        return changed;
    }

    internal ImmutableArray<DisplayRow> NextRows()
    {
        long revision = Interlocked.Read(ref _nextDisplayRevision);
        int generation = LastButtonGeneration;
        if (revision == _nextRowsRevision && generation == _nextRowsGeneration) return _nextRows;
        lock (displayLineLock)
        {
            var rows = ImmutableArray.CreateBuilder<DisplayRow>(displayLineList.Count);
            foreach (var line in displayLineList)
            {
                var choices = ImmutableArray.CreateBuilder<Choice>();
                foreach (var button in line.Buttons)
                {
                    if (button.IsButton && button.Generation == generation && button.ErrPos is null)
                        choices.Add(new Choice(button.ToString(), button.IsInteger
                            ? button.Input.ToString(CultureInfo.InvariantCulture) : button.Inputs,
                            button.IsInteger, button.Generation));
                }
                rows.Add(new DisplayRow(line.LineNo, line.ToString(), choices.ToImmutable()));
            }
            _nextRows = rows.ToImmutable();
            _nextRowsRevision = revision;
            _nextRowsGeneration = generation;
        }
        return _nextRows;
    }

    internal InputPrompt NextPrompt(Guid sessionId) => !IsWaitingInput || inputReq is null ? null :
        new InputPrompt(new InputTicket(sessionId, inputReq.ID), inputReq.InputType.ToString(),
            inputReq.NeedValue, inputReq.OneInput, inputReq.Timelimit, LastButtonGeneration);

    internal SourceAnchor NextSource()
    {
        var line = GlobalStatic.Process?.getCurrentLine;
        return line?.Position is null ? null :
            new SourceAnchor(line.Position.Filename, line.Position.LineNo, line.ParentLabelLine?.LabelName ?? "");
    }
}
