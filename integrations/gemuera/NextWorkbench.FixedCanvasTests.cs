#nullable enable
using System;
using System.Threading.Tasks;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private async Task TestFixedCanvasAsync()
    {
        try
        {
            var frame = await WaitFor(f => f.RequestId >= 0);
            await WaitForPresentationAsync(frame);
            SetSurfaceMode(SurfaceMode.Reading);
            AssertNative(!NativeSurfaceActive, "Fixed canvas fixture needs a regular native wait.");
            var window = GetWindow();
            Vector2I canvas = new(1920, 1080);
            Rect2 stablePassage = default;
            int stableFont = 0;
            foreach (var size in new Vector2I[] { canvas, new(1280, 720), new(1280, 800) })
            {
                window.Size = size;
                for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(window.Size == size && GetViewportRect().Size == (Vector2)canvas,
                    $"Fixed canvas lost: actual={window.Size} logical={GetViewportRect().Size}");
                var passage = _transcript.GetGlobalRect();
                var font = _transcript.GetThemeFontSize("normal_font_size");
                if (stableFont == 0) { stablePassage = passage; stableFont = font; }
                AssertNative(stablePassage == passage && font == stableFont,
                    "Resize changed the logical type or passage measure.");
                var scale = Mathf.Min(size.X / 1920f, size.Y / 1080f);
                var transform = window.GetStretchTransform();
                AssertNative(transform.Scale.IsEqualApprox(new Vector2(scale, scale)),
                    $"Non-uniform canvas transform: {transform}");
                AssertNative(NextBridge.Latest?.RequestId == frame.RequestId,
                    "Changing the window consumed the native wait.");
                GD.Print($"ERATW_FIXED_CANVAS:PASS physical={size} logical={canvas} scale={scale} type={font} passage={passage}");
            }
            SetSurfaceMode(SurfaceMode.FullNative);
            AssertNative(_native.Visible && !_native.InputSuspended &&
                window.ContentScaleSize == _legacyScaleSize && window.ContentScaleAspect == _legacyScaleAspect &&
                window.ContentScaleMode == _legacyScaleMode, "Native fallback did not restore its own sizing and input.");
            SetSurfaceMode(SurfaceMode.Reading);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(!_native.Visible && window.GetVisibleRect().Size == (Vector2)canvas &&
                NextBridge.Latest?.RequestId == frame.RequestId, "Canvas did not return to the same wait from full native.");
            GD.Print("ERATW_FIXED_CANVAS_NATIVE:PASS fullNativeSizing=true sameWait=true");
            GetTree().Quit(0);
        }
        catch (Exception failure)
        {
            GD.PushError("ERATW_FIXED_CANVAS:FAIL " + failure);
            GetTree().Quit(1);
        }
    }
}
