using System.Collections.Immutable;
using System.Globalization;

using EraTW.Next.Runtime;

namespace EraTW.Next.Demo;

/// <summary>Original neutral scenario. NOT an ERB interpreter or compatibility backend.</summary>
public sealed class SyntheticRuntime : IRuntimeDriver
{
    public async Task RunAsync(RuntimePort port, CancellationToken token)
    {
        await port.SceneAsync("courtyard-morning", "引路人", "neutral", token);
        await port.WriteTextAsync("这里是原创合成场景，用于联调界面与会话，不代表 EraTW 已兼容。",
            "引路人", token);
        long elapsed = 0;
        while (true)
        {
            var options = ImmutableArray.Create(
                new Choice("walk", "散步（消耗 10 分钟）", "10"),
                new Choice("rest", "休息（消耗 5 分钟）", "5"),
                new Choice("name", "输入称呼", "name"),
                new Choice("wait", "观察定时等待", "wait"),
                new Choice("quit", "结束场景", "quit"));
            var answer = await port.RequestAsync(
                new Prompt(InputKind.Choice, "请选择行动", options), token);
            if (answer.Value == "quit") return;
            if (answer.Value == "name")
            {
                var name = await port.RequestAsync(Prompt.Text("请输入称呼（可为空）"), token);
                await port.WriteTextAsync($"记录称呼：{name.Value}", "引路人", token);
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
