#nullable enable
using System.Text.Json;
using Godot;

public partial class NextWorkbench
{
    private static void ReportRenderingDevice()
    {
        // Report what the engine actually opened, including software/dummy devices and fallback.
        // A request for a high-performance adapter is not proof that one was selected.
        var type = RenderingServer.GetVideoAdapterType();
        string display = DisplayServer.GetName();
        // Compatibility can report Other for a hardware OpenGL adapter.
        // Unknown/virtual classification is not evidence that acceleration is disabled.
        bool? hardware = display == "headless" ? false : type switch
        {
            RenderingDevice.DeviceType.DiscreteGpu or RenderingDevice.DeviceType.IntegratedGpu => true,
            RenderingDevice.DeviceType.Cpu => false,
            _ => null
        };
        GD.Print("ERATW_RENDER_DEVICE " + JsonSerializer.Serialize(new {
            display, method = RenderingServer.GetCurrentRenderingMethod(),
            driver = RenderingServer.GetCurrentRenderingDriverName(),
            adapter = RenderingServer.GetVideoAdapterName(),
            vendor = RenderingServer.GetVideoAdapterVendor(), deviceType = type.ToString(),
            headless = display == "headless",
            reportedHardware = hardware,
            physicalPerformanceVerified = false
        }));
    }
}
