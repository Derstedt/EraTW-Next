#nullable enable
using System.Collections.Generic;
using EraTW.Next.GEmuera;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class ProcessState
{
    // Used only by the VM worker. Reuse the actual call stack; no shadow stack.
    internal IReadOnlyList<CalledFunction> NextRegionCalls => functionList;
}
internal sealed partial class CalledFunction
{
    internal NativeRegion.Call? NextRegionCall;
    internal NativeKojo.Call? NextKojoCall;
}
