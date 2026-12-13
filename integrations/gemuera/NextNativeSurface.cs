#nullable enable
using Godot;

/// <summary>One native viewport. The containing workbench controls placement, not VM ownership.</summary>
public partial class NextNativeSurface : SubViewportContainer
{
    internal bool InputSuspended { get; set; } = true;

    public override bool _PropagateInputEvent(InputEvent @event) =>
        !InputSuspended && IsVisibleInTree() &&
        (@event is InputEventMouse or InputEventScreenTouch or InputEventScreenDrag or InputEventGesture ||
            HasFocus());
}
