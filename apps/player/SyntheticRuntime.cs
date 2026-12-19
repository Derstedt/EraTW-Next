using System.Collections.Immutable;
using System.Globalization;

using EraTW.Next.Runtime;
using EraTW.Next.GEmuera;
using System.Text.Json;

namespace EraTW.Next.Demo;

/// <summary>Original neutral scenario. NOT an ERB interpreter or compatibility backend.</summary>
public sealed class SyntheticRuntime : IRuntimeDriver
{
    internal bool RiversideLantern { get; init; }
    internal const string CheckpointRevision = "original-courtyard-v1";
    internal WaitCheckpointStore? Checkpoints { get; init; }
    internal WaitCheckpoint? Resume { get; init; }
    private WaitCheckpoint? _atWait;
    internal WaitCheckpoint? AtWait => Volatile.Read(ref _atWait);
    internal const string LanternScene = "t05-riverside-lantern";

    // tests/fixtures/synthetic/t05-riverside-lantern.md (#12). One request, no return loop.
    private static async Task RunLanternAsync(RuntimePort port, CancellationToken token)
    {
        const string speaker = "值亭人";
        await port.SceneAsync(LanternScene, speaker, token: token);
        await port.WriteTextAsync("已执行 0 次｜经过 0 分钟", token: token);
        await port.WriteTextAsync("灯亭还没关。你可以从河边绕一小圈，也可以在檐下坐一会儿。两条路都回这里。", speaker, token);
        await port.WriteTextAsync(
            "刚下过一场阵雨，灯亭外的石阶还亮着，踩过去的时候能听见鞋底把一小洼水慢慢推开。河对面的车排成一线，驶上桥才散，尾灯的红影在水上留了一会儿，又被船过去时的波纹揉碎。" +
            "我每天傍晚都来把灯擦一遍。前些天有个送信的人问我，为什么不把它再抬高些，好让船也看见。我说这盏灯不是给船看的，是给走到最后一级石阶、突然想不起还要去哪儿的人看的。" +
            "顺着栏杆走，第二根柱子上系着一截白绳；你绕过去，再回头找灯，就知道自己走了多远。要是不想走，檐下那条长椅是干的，背靠墙的地方还能听见雨水往瓦沟里滴。" +
            "等你回来，别急着回答我这一路想明白了什么。你只要说一句「灯还亮着」，我就知道你已经回到了亭子。", speaker, token);

        var choices = ImmutableArray.Create(
            new Choice("t05.walk", "沿栏杆走一圈", "rail"),
            new Choice("t05.listen", "坐在檐下听水", "eaves"));
        var answer = await port.RequestAsync(new(InputKind.Choice, "请选择去处", choices), token);
        var (line, minutes) = answer.Value switch
        {
            "rail" => ("你看见白绳了。再往前就是桥，回头就还能看见灯。", 10),
            "eaves" => ("这滴落得慢一点。上一滴已经顺着瓦沟进河了。", 5),
            _ => throw new InvalidOperationException("未知灯亭分支。")
        };
        await port.WriteTextAsync(line, speaker, token);
        await port.WriteTextAsync($"已执行 1 次｜经过 {minutes} 分钟", token: token);
        await port.WriteTextAsync("场景结束", token: token);
    }

    public async Task RunAsync(RuntimePort port, CancellationToken token)
    {
        if (RiversideLantern)
        {
            await RunLanternAsync(port, token);
            return;
        }
        await port.SceneAsync("courtyard-morning", "引路人", "neutral", token);
        await port.WriteTextAsync("这里是原创合成场景，用于联调界面与会话，不代表 EraTW 已兼容。",
            "引路人", token);
        var resumed = Resume;
        long elapsed = resumed is null ? 0 : JsonSerializer.Deserialize<long>(resumed.Payload);
        bool pendingName = resumed?.Node.Continuation == "name";
        bool restoring = resumed is not null;
        Guid branch = Guid.NewGuid();
        long ordinal = 0;
        if (restoring)
            await port.WriteTextAsync($"\u5df2\u6062\u590d\uff1a\u7d2f\u8ba1 {elapsed} \u5206\u949f\uff0c\u672a\u6267\u884c\u65b0\u884c\u52a8\u3002", token: token);

        async Task<InputAnswer> AtNode(Prompt prompt, string continuation)
        {
            if (Checkpoints is { } store)
            {
                var checkpoint = new WaitCheckpoint(1,
                    new(branch, ++ordinal, CheckpointRevision, continuation), JsonSerializer.SerializeToUtf8Bytes(elapsed));
                if (!restoring)
                {
                    try { store.SaveAutomatic(checkpoint.Node, () => checkpoint.Payload); }
                    catch (Exception error) when (error is IOException or UnauthorizedAccessException)
                    {
                        await port.WriteTextAsync("\u81ea\u52a8\u5b58\u6863\u672a\u66f4\u65b0\uff1b\u4fdd\u7559\u4e0a\u4e00\u4efd\u3002", token: token);
                    }
                }
                restoring = false;
                Volatile.Write(ref _atWait, checkpoint);
            }
            try { return await port.RequestAsync(prompt, token); }
            finally { Volatile.Write(ref _atWait, null); }
        }

        while (true)
        {
            if (pendingName)
            {
                var name = await AtNode(Prompt.Text("\u8bf7\u8f93\u5165\u79f0\u547c\uff08\u53ef\u4e3a\u7a7a\uff09"), "name");
                await port.WriteTextAsync($"\u8bb0\u5f55\u79f0\u547c\uff1a{name.Value}", "\u5f15\u8def\u4eba", token);
                pendingName = false;
                continue;
            }
            var options = ImmutableArray.Create(
                new Choice("walk", "散步（消耗 10 分钟）", "10"),
                new Choice("rest", "休息（消耗 5 分钟）", "5"),
                new Choice("name", "输入称呼", "name"),
                new Choice("wait", "观察定时等待", "wait"),
                new Choice("quit", "结束场景", "quit"));
            var answer = await AtNode(
                new Prompt(InputKind.Choice, "\u8bf7\u9009\u62e9\u884c\u52a8", options), "menu");
            if (answer.Value == "quit") return;
            if (answer.Value == "name")
            {
                pendingName = true;
            }
            else if (answer.Value == "wait")
            {
                await port.WaitAsync(TimeSpan.FromMilliseconds(600), token);
                await port.WriteTextAsync("等待由运行时完成；界面没有发出伪造的继续指令。", token: token);
            }
            else
            {
                elapsed += long.Parse(answer.Value!, CultureInfo.InvariantCulture);
                await port.WriteTextAsync($"累计经过 {elapsed} 分钟。该行动只应用一次。", token: token);
            }
        }
    }
}
