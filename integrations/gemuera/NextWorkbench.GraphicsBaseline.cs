#nullable enable
using System;
using System.Text.Json;
using System.Threading.Tasks;
using Godot;

public partial class NextWorkbench
{
    // An opt-in identification line, not a profiler or a GPU pass/fail.
    // No texture readback, driver-version probe, or per-frame instrumentation.
    private async Task PrintGraphicsBaselineAsync()
    {
        string display = DisplayServer.GetName();
        if (string.Equals(display, "headless", StringComparison.OrdinalIgnoreCase))
        {
            GD.Print("ERATW_W1_GPU_BASELINE_UNAVAILABLE: headless");
            return;
        }

        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
        if (!IsInsideTree() || _closing) return;

        static string? Available(string value) => string.IsNullOrWhiteSpace(value) ? null : value;
        var window = GetWindow().Size;
        var viewport = GetViewportRect().Size;
        GD.Print("ERATW_W1_GPU_BASELINE: " + JsonSerializer.Serialize(new
        {
            kind = "runtime-identity",
            processId = OS.GetProcessId(),
            godot = Engine.GetVersionInfo()["string"].AsString(),
            display,
            method = Available(RenderingServer.GetCurrentRenderingMethod()),
            driver = Available(RenderingServer.GetCurrentRenderingDriverName()),
            adapter = Available(RenderingServer.GetVideoAdapterName()),
            vendor = Available(RenderingServer.GetVideoAdapterVendor()),
            apiVersion = Available(RenderingServer.GetVideoAdapterApiVersion()),
            root = new { width = window.X, height = window.Y },
            viewport = new { width = viewport.X, height = viewport.Y },
            vsync = DisplayServer.WindowGetVsyncMode().ToString(),
            maxFps = Engine.MaxFps
        }));
    }
}
