# PRO01_W2 — 原创跨日与昨日冷恢复分叉

**结论：本分片 Linux 原创原生验收通过，交付待审查；不等于目标 B、H08/Q02 整卡、Skia 差分或现代 UI 验收。**

负责人范围：Web Pro / 01-W2；不是原 Web、dot/NOVA 或 Snow，不接其他编号。
用户在七文件隔离补丁交接后明确授权补齐运行前置、完成并提交 PR；限定续接 Plan 与更新记录在 [#144](https://github.com/Derstedt/EraTW-Next/issues/144)。不以会话代号新增负责人配额，不替他人改状态；未取得独立人类审查，不合并、不发布。

## 基准与实际修改

- 规划：#44 `2fd7c48224f350a7aefc2094c008f9fcacfb73e3`。
- 代码：#137 `7d5ed067f6b590c5b9757f23d3bfe88395bb96f6`，tree `9c6ca5a91811881b8592a07f337518c3d3333e48`。
- 独立分支 `qa/pro01-w2-day`，PR base `feat/nova-w1-empty-route-panel`，不是 main。后继 UI 与 #135 资源线不接入。
- 仅新增 `tools/ci/w2_day.py`、`tests/fixtures/w2_day/{MAIN.ERB,Train.csv,Chara2.csv,test_driver.py,README.md}` 和本报告，共七文件；基准其余 292 文件不改。

复用 NativeClient、NativeWatch、H04 Region 与原有 W1。所有数值变化、日程判断、赠礼与跨日由原创 ERB 执行；Python 只提交实际显示的输入、读取现有字段和断言。无新依赖、公共协议、解释器、存档写入实现、共享钩子或云请求。不使用上传的私包，不执行上传 EXE。

首轮真实运行发现 TRAIN 的 USERCOM 不具备 `__CAN_SAVE__`，直接 SAVEGAME 被原 VM 拒绝。现经原 `BEGIN SHOP` 进入 EVENTSHOP，再由 SAVEGAME 显示真实槽菜单，随后 BEGIN TRAIN。标题 LOADGAME 原样保留；没有改引擎门禁或改用 SAVEDATA/LOADDATA 捷径。

驱动严格区别 COM 返回快照与真正 FollowingTrainWait；失败帧先留证。旧购买身份、冷重启前身份均拒绝，资源和等待不前进。每个原生进程必须退出 0，nativeStopped / processingStopped / readerReleased 全真；强制终止、原生错误、部分成功标记不能通过。W1 前后原命令不改，并额外要求日志无原生 ERROR。

## 本轮运行前置与来源

运行环境：Linux x86_64，系统 Python 3.13.5；Godot `4.7.stable.mono.official.5b4e0cb0f`；SDK `9.0.321`，.NET 8 运行时齐备（含 8.0.34）。原生工程仍目标 net8.0，未改仓库 global.json。

终端外网 DNS 不通，但本轮 GitHub 写入及 artifact 下载动作可用；上轮“只有读取动作”的结论已撤回。复用既有 Local native validation kit [run 48915146683](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146683)，不修改 CI：

| 制品 | artifact ID | ZIP SHA256 |
| --- | --- | --- |
| source | 16675616922 | `09823ba42fa175036f67d9cbe033d9a5e88049fb2afcedeae0c15e2e95947d95` |
| Godot | 16675866191 | `fd6638826bd17e85b8ef1461bd2e557f672a9dead26044ded952d9be12575ef1` |
| runtime | 16675871161 | `ba5655ec1ad1cf2a3feb0b1c1fba61eb132729292c9bb9ffd69fb06e8128c7c8` |

SDK/NuGet 六片按既有 manifest 校验、顺序重组；内层 7204 文件校验，Godot 74 文件、runtime 1689 文件校验。旧编译产物不作为本次执行代码。

source-kit 固定 gEmuera `ff3ce7e090f33c8f935878765e345e9cf1b8904c`，带旧 overlay `d354eb76c905a988121b4c939eead24f0b173c87`，不是完整 Git 检出。仅在新建独立目录恢复七个旧装配前像，与固定上游 blob 核对；从 GitHub 固定元数据重建并校验真实 commit 和十个 tree 对象的 Git SHA，补齐现有装配器所需原始 blob。这是**内容寻址验证的稀疏对象恢复，不是完整 clone / 全历史**；省略的资源没有伪造。其余源码来源仍由 source artifact 校验承担。

随后使用**未修改的**本树 compose 连续执行两次，再实际 dotnet build：退出 0，0 errors，5 warnings（两条离线 NU1900、三条既有 nullable）。SDK 裁剪包无 globaljson 模板，本地独立上游写等价 SDK9 选择文件，不改产品树。最初缺 `/run/oai` 导致 .NET 命名互斥量失败，补本地运行目录后解决。

首次 W1 自身返回 0，但缺字体出现 ERROR，未计干净通过。仅在独立运行目录将已有系统 Noto Sans CJK Regular 映射到两个预期字体路径，未修改 C#、校验器或上传字体，不冒称原字体或视觉等价。Godot editor import 返回 0，仍有已知 `export/android/shutdown_adb_on_exit` 退出诊断及缺 UID 的文本路径回退警告，独立列出；最终游戏运行的 ERROR 为 0。

## 实际功能验收

命令 `python tools/ci/w2_day.py <本次独立上游>` 退出 **0**，完整顺序为 W1 → W2 原生进程 1 → 完全退出 → W2 原生进程 2 → W1。报告 `actualVm=true`、`status=passed`，28 个原生观测时点、29 次输入请求（含两次旧身份拒绝），两个进程均非强制退出且关停三项全真。七份临时游戏源哈希不变，昨日原生槽在分支 A、加载和分支 B 后哈希不变。

| 原生时点 | 日 / 分钟 | 余额 / 面包 / 摊位库存 | 精神 | 信任（Gardener, Courier） | 结算依据 |
| --- | --- | --- | --- | --- | --- |
| 正常新开 | 1 / 420 | 10 / 0 / 3 | 80 | 7, 5 | 三人物初始化，目标 0 |
| 选目标 1、谈话返回 | 1 / 430 | 10 / 0 / 3 | 79 | 7, 5 | EVENTCOMEND WAIT，待扣 2；FollowingTrainWait=null |
| 谈话最终等待 | 1 / 430 | 10 / 0 / 3 | 77 | 7, 5 | FollowingRequestId 等于当前请求；After.Spirit 仍 79 |
| 购买返回 | 1 / 435 | 3 / 1 / 2 | 77 | 7, 5 | 真实扣款一次；日程尚未结算 |
| 购买最终等待 | 1 / 435 | 3 / 1 / 2 | 77 | 8, 5 | 日程标志 1，边界奖励一次 |
| 再买余额不足、返回 | 1 / 435 | 3 / 1 / 2 | 77 | 8, 5 | ReturnValue=0；18 个必比值不变 |
| 原生槽 1 保存昨日 | 1 / 435 | 3 / 1 / 2 | 77 | 8, 5 | 原菜单实际槽位输入；收礼者 0 |
| A：赠目标 1、睡眠后 | 2 / 420 | 3 / 0 / 2 | 80 | 11, 5 | 最终训练等待，收礼者 1 |
| 完全退出、原菜单冷载入 | 1 / 435 | 3 / 1 / 2 | 77 | 8, 5 | 全部昨日值恢复，新身份，Action/Movement 清空 |
| B：改选目标 2、赠礼睡眠 | 2 / 420 | 3 / 0 / 2 | 80 | 8, 8 | 收礼者 2，不继承 A 的未来 |

原生等待、候选、World/Region、回执和实际原创文本保留于驱动 stdout 的 `observations[].frame`，不要求消费者接受新线协议。保存文件字节与本机 endpoint 不交付；完整原创执行记录随交付证据包提供，其 SHA 在交付清单记录。重新运行会产生不同身份和保存时间，不跨运行比较这些哈希。

实际执行的管理检查为 299 files；`python -m unittest discover -s tests -v` 为 242 项、237 通过和五项既有 skip（Windows sharing-mode、三项 Pillow、显式 opt-in 大文件）；本片单独七项离线检查通过。离线 DTO 用例不算 native 证据。新增同组反例要求 W1 即使 exit 0 + PASS，带 ERROR 也必须失败。

## 失败记录与未闭合条件

首两个原生尝试在非法训练保存处失败，保留第二次原始错误帧后修复自己的夹具。第三次在未改动的 W1 前置返回非零，W2 未执行；当时仅保存退出码与输出长度，缺完整原错误，不能断言根因或声称修复旧 W1。随后相同 W1 与修正后 W2 的完整运行通过；没有延长旧时限、自动重试未知送达或删除断言。本片现在保留 W1 全部验收标记与错误数，不能把历史失败抹掉。

独立人审、Windows 真窗口/物理输入/GPU、全游戏/真实作者/天气、目标 B/Skia、H06/H07 全前置未完成。原生 CI 的既有 path filter 不含本片七文件，**不得将 Bootstrap/Foundation/Review source 成功当成 W2 在远端跑过**；触发到的精确 SHA CI 结果在 PR 评论回填，不借父提交绿灯，不擅改共享 CI。

## 给 02、Snow 和 dot 的接收映射

| 必比对象 | 现有原生来源 | 单位 / 比较要求 |
| --- | --- | --- |
| 日、时、地点 | World.Values DAY[0]/TIME[0]/MAIN_MAP[0]/CFLAG[0,300]；Region.Current | 本原创日序、午夜后分钟；两来源一致，area=0/room=53 |
| 人物与目标 | MASTER[0]/TARGET[0]、World.CharacterCount | 玩家 0、Gardener 1、Courier 2；固定三人，索引不混同原 CSV 编号 |
| 钱、物品、摊位库存 | MONEY[0]/ITEM[0]/FLAG[83] | 本原创整数、件；FLAG[83] 非通用 ITEMSTOCK 协议 |
| 体力/精神 | BASE[0,0]/BASE[0,1]、Action.After/FollowingTrainWait | 返回精神 79 与最终 77 必须分开 |
| 两人关系 | CFLAG[1,2]/[1,4]/[2,2]/[2,4] | 各自好感/信任；不是仅比当前目标 |
| 持续标志 | FLAG[80]/[81]/[82] | 待扣精神、日程日、收礼人；不可将 unknown 补零 |
| 结算与恢复 | RequestId/DecisionId、实际候选来源、FollowingRequestId、清空后的 Action/Movement | queued 不算行动成功，旧身份拒绝，昨日全部值恢复 |

本情境无随机调用，规则字段无随机豁免。允许不同的只有 GUID、PID、墙钟、原生帧序号及保存头时间；这些只用于单次关联。真正目标 B 的随机策略由受信旧端另定，不由本片外推。没有开启 H07 完整作者诊断，不把 FunctionName 当作者/分支覆盖。

给 dot：人物选择返回后才显示目标；SHOW_SHOP 确认前只显示已观察价格/库存；EVENTCOMEND WAIT 可标阶段变化但不能标最终结算；同请求 FollowingTrainWait 才显示最终扣费/奖励；拒绝不播成交；新原生观察后才显示次日；冷载入清理未来演出/摘要与旧输入。这里只交时点清单，不改 UI，也未取得下游独立接收签认。

## Snow 复验与撤出

在本分支独立工作区，核对七文件 diff 与 #137 固定基准。按仓库现有指南检出 gEmuera 固定 SHA，连续 compose 两次，按既有 SDK9 步骤 build。设置 GODOT_BIN 为核验后的官方 4.7 Mono，完成原工程 editor import；字体只在有权的本地环境解决，不纳入补丁。

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
python tools/check_repo.py
python -m unittest discover -s tests -v
python -m unittest discover -s tests/fixtures/w2_day -p test_driver.py -v
python tools/ci/w2_day.py .local/pro01-gemuera > .local/pro01-w2-result.txt
```

最后一条内含前后原 W1，不省略。非零不得验收；0 时还需核对末行 ERATW_W2:PASS、actualVm=true、两个 verifiedClosed、28 时点和上述分叉。不要向驱动传游戏原件目录。缺件返回 2、不输出 PASS。

撤出仅撤这七个新增文件或对应本片提交；不撤 #137 的基础堆叠。运行目录自动清理；异常遗留只清理确认属于自己的 pro01-w2-* 临时目录，不删未知 endpoint。保持 Draft，不关闭 H08/Q02 或替 H06/H07 签认。
