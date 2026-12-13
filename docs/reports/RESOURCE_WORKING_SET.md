# Q03/S02：冷热背景工作集、只读预测预取与 GPU 路径

关联 #135 / Draft #140、#60、#23，遵循 #44。独立分支 `perf/resource-working-set`。
输入为 dot #132 `5f09665ded91165bcba3580c7fa6827ac4eb3d98`，不是 main。
不替换 SQLite、不引入 TriviumDB、不修改 dot/NOVA 或 Snow 的分支。
本文记录设计、实施与可复验边界；最终精确 CI/产物坐标在 #140 验收评论，不借用旧 head 绿灯。

## 实施计划及落点

现有入口原来只把文件读取放在后台，PNG 解码与每次纹理上传仍在场景线程。
第一片打通背景真实路径，而非增加孤立加载 CLI：

磁盘原件 → 单工作者完整读字节/摘要/PNG 解码 → CPU 暖缓存 → 场景线程按需上传 → GPU 热缓存。

保留 dot 的构图、地图/人物/阅读共用纹理、窄窗、题签、主题、淡入和无图回退。
不重建已有磁盘演出日志/稀疏索引/后台游标，不改原 VM 的规则、计时、随机数或存档。

- `BackdropWorkingSet.cs`：有界两层缓存、单任务需求优先、预取、排空。
- `NextWorkbench.Backdrop.cs`：沿原 profile 接入，仅替换加载与身份接点。
- `NextWorkbench.Lifecycle.cs`：关闭时先停止准入、取消并排空工作者，再完成宿主退出。
- `NextWorkbench.RenderDevice.cs` 与原 `tools/run_player.py`：显式 renderer/device 参数及实际诊断。
- 原 `SelfTestAsync`、原创 ERB 和 CI：增加组合反例与原始测量，不删除旧验收。
- NativeKojo/NativeModels/NextBridge：仅复用原生命周期代次，在私有帧发布可忽略的 ContentEpoch；不是新协议。

## 冷热设计与内存预算

冷层原件保留在磁盘。暖层保留已解码 Image；热层保留已上传 ImageTexture。
两级各默认 64 MiB payload、最多 256 项，按近期使用淘汰；构造参数可由宿主调整，本轮没有新增设置面板。
这是保留的像素数据估算，不是总 RSS / 真实显存硬限制：
编码缓冲、当前一个工作任务、Godot/驱动开销以及当前超预算合法单图另计。
单张合法需求超过保留预算仍可显示，离开后释放；不能靠拒绝正常图片满足缓存指标。

每次实际需求完整重读原件，SHA256 相同才复用解码/纹理。
路径、文件长度和 mtime 不充当版本，因此同名同时间替换、删除或坏头不能沿用旧图。
这一片节省重复解码和上传，并把读取/摘要/解码移出主线程；并未消除全部读盘。
将来只有冻结且有可信代次的资源制品才可另行验证更激进的读盘复用，作者工作区的字节检查不放宽。

原有 12 MiB 文件、4096 边长和 8,400,000 像素准入保持不变。
暖/热缓存所有权串行，任务结果消费后才启动下一项，GPU 对象从不交给后台线程。
生产路径不从 GPU 读回像素来验证摘要；测试才使用 readback 检验原创像素。

## 预测与异步边界

预测器仅记录本会话/本恢复代次里已经观察过的地点转移，最多 128 个来源、每次一个候选。
例如真实观察到 A→B，后来回到 A 时，可在当前需求完成后预取 B。
没有历史证据就不猜；未知 ContentEpoch 的旧生产者只按需加载。
预取只准备 CPU 图片，不上传、不提前显示 B，不调用原函数/条件、不消耗 RNG、不提交输入或模型请求。
因此它不是第二世界状态，也不会利用未发生的剧情制造预测证据。

需求优先，替换需求会取消旧读取/排队预测。PNG 原生解码不能中途打断时，
最多等当前一个受大小限制的任务结束；不能宣称硬实时抢占。
预测不能为容纳猜测而淘汰已经保留的需求图片；误猜只造成有界额外读取/解码。
不使用无限 Task.Run、并行解码风暴或后台重试。

采用前复核 generation、最新实际地点、SessionId 和 ContentEpoch；读档、重开、关闭使旧结果失效。
实际反例发现同进程 LOAD 可以保持 SessionId，故仅会话标识不够。
复用原 NativeKojo 生命周期 epoch，并在未开详细追踪时也维护这个廉价标记。
原 `Kojo=null` 的禁用语义保持；私有帧增加可忽略 `ContentEpoch`，0/缺失表示未知，
不将它冻结为 #2 的公共 Schema，也不把它写入游戏存档。共享文件已在 #135/#2 登记。
安全点复制到同一本日志，渲染线程不读取 VM 可变变量，也不按输入数字猜测 LOAD。

## GPU：已接线与未验收的区别

保留 Godot 既有 GPU 纹理绘制，增加纹理复用以避免重复 CPU→GPU 上传。
后台只读/解码；纹理创建、替换和释放留在场景线程，每次 pump 至多提交一个完成需求。
上传自身仍可能耗时，本轮没有实现分块纹理上传或 GPU PNG 解码；
ERB、SQLite 和磁盘 I/O 不因为选择显卡就自动 GPU 化。

默认渲染器不变。原启动器可明确选择：
```text
python tools/run_player.py --upstream .local/gemuera --rendering-method mobile --gpu-index 0
python tools/run_player.py --upstream .local/gemuera --rendering-method forward_plus --gpu-index 0
```
索引须以本机实际设备列表为准；这些命令默认运行原创夹具，不是私人游戏的验证。
实际游戏沿原 --game/--watch/--background-map/--region 参数，不自动启用 AI。
Compatibility 仍保留；不强制 Vulkan、不引入 CUDA、不写机器特定显卡名。
`--gpu-index` 只在 Mobile/Forward+ 被接受，参数在 Godot 的 `--` 之前。

启动 `ERATW_RENDER_DEVICE` 输出实际 display、method、driver、adapter、vendor、deviceType、
headless、reportedHardware；请求独显不是已使用独显的证明。
dummy/headless 下 physicalPerformanceVerified 永远为 false。
本机没有可用物理 GPU；正式 GPU 帧时间、显存和驱动验收尚未完成。

依据（官方；同时核对固定 4.7 Mono 的 --help 和编译 API）：
- https://docs.godotengine.org/en/stable/tutorials/performance/thread_safe_apis.html
- https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html

## 验证与测量方法

复用实际宿主 self-test，而非另起假渲染器：
1. 原创 1024×512 RGBA（解码 2 MiB、可高度压缩；不是高熵真实大图）；
   冷请求后跨两路径交替八次，只一次 decode/upload，逐像素一致。
2. 同名同 mtime 更换像素、删除、非法 PNG 头；必须新图或默认回退。
3. CPU 预取零上传，真实需求重读后命中；误猜不淘汰需求；一图预算实际淘汰；
   零保留预算仍能显示，取消、需求优先与结束排空。
4. 真实 ERB 88 路径 A→B→A→B→恢复，回到 B 共享原纹理，预取不改变原等待/回执。
   再通过原 Save→Walk→Load 验证恢复代次递增与预测清空，不注入 VM 状态。
5. 保留旧迟到 A 不覆盖 B、无映射/缺图、作者恢复、1,024 条保序输出、原计时、
   H04/W1 组合演出、H07 开关对照及 A01 真重启/LOAD 迟到拒绝。

旧主线程片段测八次 PNG decode + texture create；新路径记录实际 pump 每次耗时、
worker decode、main upload 及读取/命中/上传次数。读盘此前已经异步，故不计入旧主线程片段。
这不是完整请求延迟、不是 FPS，也不是物理 GPU 上传时延；pump 空轮询与完成轮次不同，
不能拿两组分位数直接计算端到端倍率。原始数组随 `resource-working-set-<run>` 产物公开。

本地生产构建 0 errors，保留旧 nullable 和离线 NuGet 审计警告。
本地全套 Python 243 项：238 通过、5 项既有明确跳过，仅增加一个渲染选项分组。
本地真实宿主完成新组件、A→B→A→B 与 Save/Load 反例及旧 SMOKE/退出，
但**整体校验仍失败**：保留 source-kit 缺上游 `res://assets/fonts/MS Gothic.ttf`。
没有删掉 ERROR 检查、上传字体或拿局部 PASS 冒充整轮通过。
另一次错误尝试把未启用的 Kojo 当作非空，红例直接失败；已改用独立可选显示字段，
没有修改 H07 禁用约定来迎合测试。

首检查点 35b15b5 的五工作流通过，包括 Windows 原生所有旧步骤及资源报告。
输入 #132 的旧 Native run49100798797 曾在组合演出步骤失败；日志未能获取，
其根因仍未知，本次通过不证明那个间歇问题已修复。#97 也没有销项。
含 ContentEpoch 的最终候选须重新核对精确 CI，结果与产物在 #140 回填。

## Snow / dot 接收与回退

只在含 #132 的独立工作树叠本增量，不重复 H04/H07/A01 或覆盖后来视觉提交。
未取得对方独立接收确认。现有 profile 和渲染布局不变，CPU/GPU 缓存按内容复用。
先复跑 `python tools/ci/native.py .local/gemuera` 与既有 `world_movement.py` 默认/全旗标组合。
原生 CI 开启 `ERATW_RESOURCE_REPORT` 输出两类 JSONL；手工复验用全新输出文件，不混合旧运行。

实窗在同一候选、同一输入下分别试兼容/所选硬件渲染器，保存实际 adapter 日志；
冷/热各至少三轮，记录 frame CPU/GPU P50/P95/P99/max、VRAM/RSS、IO、首次纹理上传，
含 20 次往返、快速切场景、预测误猜、读档和缺图。无设备或无帧样本就标未验，不能改成 PASS。
取消预测不能改变原输入时限；缓存读回与 GPU 读回不得放到生产帧回调。

回退仅撤此 PR 的代码增量，不回滚原生存档或预算账本，不删除原资源。
本片没有重写解释器、改数值、引入付费请求或公开任何私人素材/字体/密钥。
后续人物图集、音频、演出近期缓存、来源解析缓存各按真实热点独立认领；
背景首片不代表全游戏冷热加载或 Q03/发行性能完成。自审不冒充独立人类批准。
