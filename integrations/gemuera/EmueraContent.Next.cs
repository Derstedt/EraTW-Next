#nullable enable
using EraTW.Next.GEmuera;

public partial class EmueraContent
{
    // The actual native button callback passes the displayed generation. A stale
    // button is not converted to an empty input that advances another WAIT.
    private bool NextTrySubmitButton(string value, long generation, bool skip, int mouseButton)
    {
        if (!NextBridge.Enabled) return false;
        if (ReferenceEquals(instance, this))
            EmueraThread.instance.TrySubmitNextButton(value, generation, skip, mouseButton);
        return true;
    }

    internal void TestNextNativeButton(string value, long generation) => OnButtonPressed(value, generation);
}
