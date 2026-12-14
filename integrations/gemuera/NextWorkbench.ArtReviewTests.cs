#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestArtReviewAsync(NativeFrame first)
    {
        _native.GrabFocus();
        PushEnter();
        var frame = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.RequestId != first.RequestId && f.FunctionName == "COM300" && f.InputType == "EnterKey");
        await WaitForPresentationAsync(frame);
        AssertNative(!MustKeepNativeVisible() && CanStageOriginalSpeaker(frame),
            "Review must use a source-bound speaker and a non-mandatory native wait.");
        _fixedCanvasPreview = true;
        SetReadingType(NormalType);
        SetSurfaceMode(SurfaceMode.Reading);
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var portrait = FindChild("ArtFirstSpeaker", true, false) as Control;
        AssertNative(portrait is not null && portrait.IsVisibleInTree() && portrait.Size.Y >= 650 &&
            portrait.MouseFilter == MouseFilterEnum.Ignore && !_native.Visible,
            "W1_ART_REVIEW: the proven speaker needs the full noninteractive primary scene.");
        const string capture = "--next-art-review-dir=";
        var directory = OS.GetCmdlineUserArgs().FirstOrDefault(arg => arg.StartsWith(capture, StringComparison.Ordinal))
            ?[capture.Length..];
        var logical = (Vector2)new Vector2I(1920, 1080);
        string story = _transcript.Text;
        Color? firstPaper = null;
        foreach (var (palette, title) in new[] { (WarmPaper, "warm"), (BlueHour, "night") })
        {
            _appliedPalette = palette;
            _appliedReducedMotion = true;
            ApplyPalette();
            AssertNative(_artFirstName.IsVisibleInTree() && _artFirstNameText.Text == "Gardener" &&
                !_artFirstMotifInk.GetShaderParameter("moving").AsBool(), "Speaker identity or motion setting was not respected.");
            var paper = ((StyleBoxFlat)_dialoguePaper.GetThemeStylebox("panel")).BgColor;
            AssertNative(WorkbenchSurface.Contrast(paper, palette.Text) >= 4.5 &&
                (firstPaper is null || WorkbenchSurface.Contrast(paper, firstPaper.Value) > 5),
                "Warm and night paper must differ clearly and keep readable text.");
            firstPaper = paper;
            foreach (var physical in new Vector2I[] { new(1920,1080), new(1280,720) })
            {
                GetWindow().Size = physical;
                for (int i = 0; i < 5; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(GetViewportRect().Size == logical && GetWindow().Size == physical &&
                    _transcript.Text == story && NextBridge.Latest?.RequestId == frame.RequestId,
                    "Art review changed the logical canvas, story, or active wait.");
                if (directory is null) continue;
                await ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
                using var image = GetViewport().GetTexture()?.GetImage();
                AssertNative(image is not null && !image.IsEmpty() && image.GetSize() == physical,
                    "Art review did not return exact physical window pixels.");
                var png = image!.SavePngToBuffer();
                string name = $"EraTW-AVG-{title}-{physical.X}x{physical.Y}.png";
                using var output = new FileStream(Path.Combine(directory, name), FileMode.CreateNew,
                    System.IO.FileAccess.Write);
                output.Write(png);
                GD.Print($"ERATW_W1_ART_CAPTURE:PASS {name}");
            }
        }
        _appliedReducedMotion = false;
        ApplyPalette();
        AssertNative(_artFirstMotifInk.GetShaderParameter("moving").AsBool() && NextBridge.Latest?.RequestId == frame.RequestId,
            "Re-enabling moving trim changed the native wait.");
        GD.Print("ERATW_W1_ART_REVIEW:PASS sameWait=true portrait=true themeContrast=true staticOption=true");
    }
}
