#nullable enable
using System.Linq;
using System.Text.Json;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private (Button Button, AcceptDialog Dialog, Label Overview, Label Details) _playerInfo, _targetInfo;

    private void BuildInfoPanels(HBoxContainer toolbar)
    {
        _playerInfo = BuildInfoPanel(toolbar, "玩家");
        _targetInfo = BuildInfoPanel(toolbar, "当前角色");
    }

    private (Button, AcceptDialog, Label, Label) BuildInfoPanel(HBoxContainer toolbar, string caption)
    {
        var button = new Button { Text = caption, Visible = false };
        toolbar.AddChild(button);
        var dialog = new AcceptDialog { Title = caption, OkButtonText = "关闭" };
        AddChild(dialog);
        var tabs = new TabContainer { CustomMinimumSize = new Vector2(320, 130) };
        dialog.AddChild(tabs);
        var overview = new Label { Name = "概况", AutowrapMode = TextServer.AutowrapMode.WordSmart };
        var details = new Label { Name = "详情", AutowrapMode = TextServer.AutowrapMode.WordSmart };
        tabs.AddChild(overview);
        tabs.AddChild(details);
        button.Pressed += () => { tabs.CurrentTab = 0; dialog.PopupCentered(); };
        return (button, dialog, overview, details);
    }

    private void RenderInfo(NativeFrame? frame)
    {
        bool active = !_legacy && frame is { Ended: false, Error: null, World.CharacterCount: > 0 };
        _playerInfo.Button.Visible = active;
        _targetInfo.Button.Visible = active;
        if (_legacy || frame is not { Ended: false, Error: null, World.CharacterCount: int count } || count <= 0)
        {
            _playerInfo.Dialog.Hide();
            _targetInfo.Dialog.Hide();
            return;
        }

        long? master = NativeStatus.ReadNumber(frame, "master"), target = NativeStatus.ReadNumber(frame, "target");
        bool hasTarget = target is >= 0 && target < count && target != master;
        string? playerName = ReadCharacterText(frame, "masterName");
        string? targetName = hasTarget ? ReadCharacterText(frame, "targetName") : null;
        _playerInfo.Overview.Text = playerName ?? "玩家姓名未观测";
        string status = NativeStatus.Describe(frame);
        if (status.Length > 0) _playerInfo.Overview.Text += "\n" + status;
        _playerInfo.Details.Text = $"称呼：{ReadCharacterText(frame, "masterCallName") ?? "未观测"}\n原生角色索引：{master?.ToString() ?? "未观测"}";
        _targetInfo.Overview.Text = hasTarget ? targetName ?? "目标姓名未观测" : "当前未观测到独立于玩家的目标";
        _targetInfo.Details.Text = hasTarget
            ? $"称呼：{ReadCharacterText(frame, "targetCallName") ?? "未观测"}\n原生角色索引：{target}"
            : "等待原生 VM 给出当前目标。";
        if (_scroll is null || frame.Region is not { Status: "observed" } region) return;
        if (region.Current is { Name: { } place, Area: long area, Room: long room })
            _playerInfo.Details.Text += $"\n{place} · 区域 {area} / 据点 {room}";
        if (region.People.FirstOrDefault(p => p.Index == target && p.IsTarget) is { } actor && hasTarget)
        {
            if (targetName is null && !string.IsNullOrWhiteSpace(actor.Name)) _targetInfo.Overview.Text = actor.Name;
            if (ProjectObservedRelationships(actor) is { } rel)
                _targetInfo.Overview.Text += $"\n好感：{rel.Affection?.ToString() ?? "—"}　信任：{rel.Trust?.ToString() ?? "—"}";
        }
    }

    private static string? ReadCharacterText(NativeFrame frame, string key)
    {
        object? value = frame.World?.Values.FirstOrDefault(item => item.Available && item.Key == key)?.Value;
        string? name = value switch
        {
            string text => text,
            JsonElement { ValueKind: JsonValueKind.String } element => element.GetString(),
            _ => null
        };
        return string.IsNullOrWhiteSpace(name) ? null : name;
    }
}
