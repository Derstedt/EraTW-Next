#nullable enable
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private bool CanSelectTarget(NativeFrame? frame) =>
        frame is not null && ReferenceEquals(_shown, frame) && _playerCanSubmit &&
        !_transitioning && !_closing && _presentationFailure is null && _submittedRevision != frame.Revision;

    private bool SelectTarget(NativeFrame? frame, long character) =>
        CanSelectTarget(frame) && NativeDecision.TargetChoice(frame, character) is { } choice &&
        Submit(frame!, choice.Value);

    private static RegionPerson? TargetForChoice(NativeFrame frame, NativeChoice choice)
    {
        if (frame.Region is not { Status: "observed" } region) return null;
        foreach (var person in region.People)
            if (NativeDecision.TargetChoice(frame, person.Index) == choice) return person;
        return null;
    }
}
