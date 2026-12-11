// Startup cancellation belongs to the host; parser/game semantics are unchanged.
public partial class EmueraMain
{
    private bool nextStartupCancelled;
    internal bool NextStartupFinished { get; private set; }
    internal void CancelNextStartup() => nextStartupCancelled = true;
}
