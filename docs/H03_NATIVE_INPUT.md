# H03/W1 原生输入归属与一次性处理回执

任务 #48；继承 #44@2fd7c482 的产品计划，基于 #45@ed4f106。这里是现有本机控制/NativeFrame 的实验性扩展，不替代 #2 的公共 Schema，不包含 dot 的新布局。游戏条件、时钟、随机与数值仍由原 VM 执行。

## 接入顺序

不开 API、不启动 AI sidecar、不传 NPC 配置时，人工仍使用原有输入路径。`tools/run_player.py` 保留原参数；只有可信集成需要声明 NPC 等待点时才增加 `--npc-points <本地 JSON>`。它要求普通 ERB 相对路径、精确函数、该文件 SHA256 和已配置的角色观察键，例如原创集成夹具中的：

```json
[{"File":"ERB/MAIN.ERB","Function":"AI_NPC_DECISION","Revision":"<实际文件的64位SHA256>","ActorKey":"npc"}]
```

这是宿主维护者的声明，不是模型提供的角色标签，也不是已实现蛇版所有 NPC 自主行为。来源不匹配/同名歧义会拒绝启用；运行时角色必须来自原生观察。未绑定的正常等待仍属于玩家。

可信本机控制器使用已有 `NativeClient.request`，先 `observe` 取得 `frame`：

```python
frame = client.observe()["frame"]
reply = client.request("grant_agent", context=frame["DecisionId"], role="npc")
# role="player" 只能用于明确选择的玩家托管；NPC 权限不能代答玩家。
if not reply["granted"]:
    raise RuntimeError("当前原生决策没有授权")
permit = reply["permit"]
# 然后调用原有 AI JSONL decide；服务从 observe 取得这份许可。
# 取消/关闭 AI 时，控制器撤销未消费的许可：
client.request("revoke_agent", session=frame["SessionId"], permit=permit["Id"])
```

AI JSONL 服务不能调用 grant/revoke；它只在本地策略和原生许可同时允许时调用模型，再以 `agent_choose(context,value,permit)` 投递一次。无许可在请求模型之前返回 `control_not_authorized`；模型回包期间撤权返回 `stale`；入队后撤权由原 VM 消费点拒绝。原本机端点凭据是可信控制器权限，不是对持有该凭据的恶意进程提供隔离沙盒。

`InputActor` 给出 Kind/Key/Identity/Error；`InputControl` 给出 Owner/Epoch/Permit/Pending。界面可以据此禁用不属于当前操作者的游戏按钮，但主题/历史等本地查看不应被禁用。没有新增视觉控件；dot 可以调用该接口而无需改变其视觉设计。

## 不把运输状态说成游戏结果

同一原生单槽邮箱处理原生 UI、现代 UI、人工本机控制和 Agent；没有第二队列、重试器或计时器。入队保留原 SessionId/RequestId/Revision。真实原生按钮还核对其显示时 generation；旧按钮不再被转成空输入去推进下一次 WAIT。当前有效按钮推进 WAIT 的原能力保留。

`queued` 仅表示进入邮箱。许可在 owner thread 开始消费时标为 Started；撤销只能阻止尚未开始的操作，不能回滚已开始的原游戏代码，也不能使断线重发变安全。Agent 的 IntentId 等于许可 Id，因此丢回包后可以只读核对收据，不重发行动。普通输入继续携带独立 IntentId。

`Receipt` 保留原字段，附加 DecisionId、IntentId、Origin、Value、SubmittedAt、Before、After 和 FollowingRequestId。After 是同一处理返回之后首次原生观察，不是独立规则计算。Progress 的含义：

|值|含义|
|---|---|
|unconfirmed|尚无后续权威观察|
|same-wait|处理器返回，但原等待仍未推进，例如无效数字输入|
|next-wait|进入下一等待点，可能仍在途中事件或子选择|
|rejected-or-failed|消费前被拒绝或处理失败|
|not-waiting|后续观察没有可提交输入的等待|

**handled/next-wait 不等于移动到达、交互成功或剧情整体结算。** H04/H07 必须结合实际游戏阶段、原生世界变化和真实分派补齐此语义；不能凭这个回执给地图组件显示“已到达”。

## 复验与协作

沿用现有入口，不另建测试框架：`python -m unittest discover -s tests -v`、`dotnet run --project tests/presentation/EraTW.Next.Presentation.Checks.csproj -c Release`，以及固定上游组合后的 `tools/ci/native.py`、`tools/ci/native_control.py`、`tools/ci/hybrid_ai.py`。构建与参数按既有 native-integration 工作流。详见 [本轮复核](reports/H03_NATIVE_INPUT_REVIEW.md)。

共享变更：NativeModels/NextBridge/EmueraThread.Next/EmueraConsole.Next/NativeControl，固定上游 EmueraContent 的小 hook，compose 与 run_player。NextWorkbench 仅改已有测试文件，不改布局、字体或主题。组合 dot 分支需人工解决共享测试/fixture/组合器差异并重新实跑，文件不冲突也不能代替组合验收。

回退撤回本分支；旧版 AI 与新版原生端必须配套，不能通过恢复无许可 choose 来兼容。已有 NPC 许可在切换经典模式时由可信控制器明确撤销；只切 Python mode 不会替控制器撤权。H03 全输入矩阵、目标 B、物理鼠标/IME、角色原生自主调度、完整行动结算和公开 Schema 仍保留，不以这一切片销项。
