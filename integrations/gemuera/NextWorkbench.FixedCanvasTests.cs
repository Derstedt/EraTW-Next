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
            // Original ERB's transient branch ends at an ordinary untimed WAIT.
            // Use it rather than photographing the test launch's action menu.
            frame = await Act(frame, "60", "NEXT_TRANSIENT_DONE");
            await WaitForPresentationAsync(frame);
            AssertNative(frame.InputType == "EnterKey" && !NativeSurfaceActive && _send.Visible,
                "Art-first fixture did not reach an ordinary readable wait.");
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
                var stage = _sceneStage.GetGlobalRect();
                var rail = _readingRail.GetGlobalRect();
                AssertNative(stage.Size.X >= 1900 && stage.Size.Y >= 960 &&
                    rail.Size.Y <= stage.Size.Y * .4f && rail.Position.Y >= stage.Position.Y + stage.Size.Y * .6f &&
                    stage.Grow(1).Encloses(rail), $"Regular reading not artwork-first: art={stage} paper={rail}");
                var passage = _transcript.GetGlobalRect();
                var font = _transcript.GetThemeFontSize("normal_font_size");
                AssertNative(passage.Size.Y >= 160 && _send.GetGlobalRect().Size.Y > 0 &&
                    stage.Grow(1).Encloses(_send.GetGlobalRect()),
                    $"Ordinary wait lost its reading room or continue control: {passage}.");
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
