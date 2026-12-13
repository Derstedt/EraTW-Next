# Q03/S02：冷热背景工作集与只读预取

关联 #135、#60、#23；输入 #132 `5f09665ded91165bcba3580c7fa6827ac4eb3d98`。
分支 `perf/resource-working-set`，Web 后端实施；不修改 dot/NOVA 或 Snow 的分支。
此文为可恢复实施检查点，不是最终验收。#132 的 Native CI 在组合演出步骤失败，原因未核实，不能借用其旧绿灯。

## 短 Plan 与设计审查

沿用实际 NextWorkbench 背景入口，磁盘原件 → 单工作者读/校验/PNG 解码 → CPU 暖缓存 → 主线程纹理上传 → GPU 热缓存。
不新建数据库、通用调度器或第二世界。主线程不等待未完成任务，不从 GPU 回读像素做生产身份校验。

以完整文件 SHA256 复用解码和纹理；实际需求每次重新读取原字节，不把路径、大小或时间戳当版本。
两级缓存各默认 64 MiB、最多 256 项，按解码/纹理 payload 字节估算；不承诺总 RSS 或真实显存上限。
超出缓存预算的合法单张需求仍可显示，但离开后不保留。文件/像素准入沿用原背景限制。

只预测同一 VM 会话里已经观察到的地点转移，每次至多一个低优先级候选。
预测仅预热 CPU 图片，不上传、不切场景、不调用原生函数/条件、不消耗 RNG、不投递输入或模型请求。
新需求优先，取消旧读，非可中断 PNG 解码最多等待当前一个有界任务；不并发制造无限任务。
读档/会话变化重置预测；每次实际采用仍检查 generation、当前会话与实际地点。
预测不为容纳猜测而淘汰需求图片，猜错仅浪费有界读取，不改变玩法。

纹理创建、替换与释放留在场景线程；后台只操作私有 Image。
结束先停止准入、取消并排空后台，再退出；缓存是可回收派生表现，不是存档或费用权威。
保留 dot 的构图、共享纹理、窄窗、主题、淡入与无图回退。

## GPU 范围

保留 Godot 既有纹理绘制，不宣称文件读取、ERB 或预算 SQL 可由 GPU 自动加速。
原 tools/run_player.py 增加可选 rendering-method 与 gpu-index，默认不强制换渲染器。
gpu-index 仅对 Mobile/Forward+；日志 ERATW_RENDER_DEVICE 记录实际 driver/method/adapter/type。
请求参数、dummy/headless 成功都不能证明独显启用或性能提升；无物理 GPU 时保留待验，交 Snow 实窗复验。
不引入 CUDA、机器特定路径或默认付费推理。

依据：Godot 官方 thread_safe_apis（场景树和 GPU 操作边界）及 command_line_tutorial（renderer/device 参数）。
固定 4.7 Mono 的 --help 与实际构建同时核对，不只依赖可能滚动的 stable 文档。
https://docs.godotengine.org/en/stable/tutorials/performance/thread_safe_apis.html
https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html

## 验证计划与当前状态

复用原生验收而非独立演示：原创 PNG 冷/热、同内容跨路径、同名同时间替换、缺图、暖预取、预算淘汰、
零保留预算、取消/关闭、真实 ERB A→B→A→B 等待及 VM 请求/回执不变。
保留旧作者恢复、1,024 条保序输出、原生定时、重启与保存读取。既有迟到 A 不覆盖 B 的反例继续执行。
记录读取/解码/上传次数、实际像素、worker 解码和主线程 pump/upload 原始耗时，不用脆弱毫秒阈值决定正确性。

本地生产代码已经编译（0 errors；现存 nullable 与离线 NuGet 审计警告保留），Python 243 项、238 通过、5 个既有 skip。
早期组件检查通过，但完整本地原生校验因保留工具链缺 res://assets/fonts/MS Gothic.ttf 失败，不能宣称全链通过。
最新原生循环仍在复验；尚无本分支精确远端 CI、物理 GPU、私人历史 A 或全资源性能结论。
字体、工具链和私人材料不随提交交付。实现者复核不冒充独立人工批准，不自动合并。

后续分片：将同一策略按真实热点扩展到人物图集/音频；演出日志近期缓存与来源解析缓存分别测量认领。
不得把首片背景缓存称作全游戏冷热加载完成，也不能为了省 I/O 放宽作者工作区的字节冲突检查。
