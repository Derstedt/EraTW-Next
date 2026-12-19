#nullable enable
using System.Globalization;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private Button _routesButton = null!;
    private AcceptDialog _routesDialog = null!;
    private VBoxContainer _routeList = null!;
    private NativeFrame? _renderedRouteFrame;
    private bool _renderedRouteAuthority;

    private void BuildRoutePanel(HBoxContainer toolbar)
    {
        _routesButton = new Button { Text = "地图出口", Visible = false, Disabled = true };
        toolbar.AddChild(_routesButton);
        _routesDialog = new AcceptDialog { Title = "当前地图出口", OkButtonText = "关闭" };
        AddChild(_routesDialog);
        var scroll = new ScrollContainer { CustomMinimumSize = new Vector2(320, 180) };
        _routesDialog.AddChild(scroll);
        _routeList = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        scroll.AddChild(_routeList);
        _routesButton.Pressed += () => _routesDialog.PopupCentered();
    }

    private void RenderRoutePanel()
    {
        _routesButton.Visible = !_legacy && _localRoutes is not null;
        bool active = _routesButton.Visible && _playerCanSubmit && !_transitioning && !_closing &&
            _presentationFailure is null && _shown is { } current && _submittedRevision != current.Revision;
        if (ReferenceEquals(_renderedRouteFrame, _shown) && _renderedRouteAuthority == active) return;
        _renderedRouteFrame = _shown;
        _renderedRouteAuthority = active;
        foreach (Node node in _routeList.GetChildren()) { _routeList.RemoveChild(node); node.QueueFree(); }
        var frame = _shown;
        var exits = frame is null || _localRoutes is null ? [] : _localRoutes.Exits(frame);
        _routesButton.Disabled = exits.Length == 0;
        foreach (var exit in exits)
        {
            var button = new Button {
                Text = string.Create(CultureInfo.InvariantCulture,
                    $"{exit.Choice.Label} → {exit.Route.ToArea}/{exit.Route.ToRoom}"),
                Disabled = !active
            };
            button.Pressed += () =>
            {
                // Use the same identity and input path as the native choice list.
                // A retargeted/stale dialog cannot submit on a later wait.
                if (frame is not null && Submit(frame, exit.Choice.Value)) _routesDialog.Hide();
            };
            _routeList.AddChild(button);
        }
    }
}
