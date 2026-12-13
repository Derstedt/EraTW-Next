# 原生可玩内容切片：施工后复核

关联 [#23](https://github.com/Derstedt/EraTW-Next/issues/23) / [Draft #24](https://github.com/Derstedt/EraTW-Next/pull/24)。
日期：2026-12-12（UTC+10）。
[运行指南](../NATIVE_PLAYABLE.md) · [施工前 Plan](../NATIVE_PLAYABLE_PLAN.md) · [本地原始测量及汇总](native-playable-local-evidence.json)

## 版本、职责和证据范围

基准为实际远端 #22 `7c3562ba2ab5698bfda34fe32453ad9b9206ea99`，不是较旧交接 ZIP。
准备提交 `a26b892`；主实现 `1c58aa4073ccbbef6f9dd182a4f0dcac10de247c`；
ZIP 原始名称修复 `41ed576c7d1719a6b512c46019b9e3e28ab42f3c`。
后者源码树 `f53c599ccabf5bf3ceff13ae578e0092f05cb712`，API 上传树与本地逐字节构造的 Git 树一致。

保持 #20 的 SQLite 内容工具实现，不以旧 Round5 的另一套实现覆盖它。
新代码未修改 main、#22、#1/#2/T05 或他人分支；公开 Schema 仍由 #2 协调。
本轮是实施者反例复核和自动化验证，不是第二名工程师或另一模型的独立技术批准。
PR 保持 Draft，不用绿灯自行合并。

完整私有游戏在本地隔离副本运行；公共 CI 只执行原创中性场景。
未知沙盒 EXE 本轮未执行；本轮没有新增沙盒在场景中的绑定或验证，不能沿用上轮静态资产读取来宣称完成。

## 发现与根因修复

| 发现 | 修正 | 证据/边界 |
|---|---|---|
| 完整游戏懒加载资源时 NullReferenceException；同名静态图被后续动画组当作有 Frames 的对象 | 首个定义仍为权威，重复动画组独立解析但不修改已注册对象 | 真实整包从崩溃进入标题；原创静态/动画冲突和重复动画总时长断言 |
| 新游戏重复初始化类表，固定 gEmuera 的 LOCAL 被每调用清空 | Next 宿主使用旧版按函数保留的 LOCAL/LOCALS/LOCALF；递归共享；ARG 和 DIM DYNAMIC 不改 | 正常建立 160 角色；原创持久 LOCAL/LOCALS、递归、DYNAMIC 与同进程重启断言；不外推所有新版 Skia |
| Linux 文件明明存在，CSV/配置仍被当缺失；根目录解析丢末尾分隔符 | 唯一不区分大小写解析，精确匹配优先，保留根路径分隔符；直接流读取同样走解析 | GameBase 从错误默认值恢复为真实 7153；大小写/歧义/缺失/根拼接回归 |
| Windows 两个内容测试失败 | 大小写歧义用 ZIP 直接构造，避免 NTFS 合并夹具；保留原拒绝规则 | 原失败记录保留；不是 skip 或放宽路径 |
| 只修写 ZIP 夹具仍有 Windows 失败：读取端也会正规化成员名 | 以 `ZipInfo.orig_filename` 校验原始归档路径 | 真实 Windows/Ubuntu CI，NUL/反斜杠原名及跨平台规范化视图反例；普通 Unicode 文件可读 |
| 动画地图 80ms 换请求，AI 延迟选择几乎必过期 | 严格 raw input 不改，新增一次绑定当前请求的 guarded choice | 原创 450ms 和真实地图约 600ms 延迟选择；旧 raw 和重复意图拒绝；不暂停计时、不循环重试 |
| 旧输入回执和邮箱释放次序存在晚到重复窗口 | 发布新状态/回执后才释放原单邮箱 | 重复、旧 revision、旧会话测试，原 GUI 消费也使意图失效 |
| 端点文件在创建后尚未写完，被独立客户端读到半截 JSON | 同目录 0600 临时文件写完刷盘后 no-clobber 原子发布 | 独立 MCP 启动回归，不用重试 JSON 解析掩盖竞态 |
| 本地验证包缺少上游 UI 样式/图标而增加加载错误 | 源码验证包包含上游跟踪的 tres/svg/png，仍排除字体和真实游戏 | 来源和许可边界保留；不将缺资源当游戏内容损坏 |

LOCAL 旧语义依据：[Emuera 变量文档](https://evilmask.gitlab.io/emuera.em.doc/Emuera/variables.html)
及[递归示例](https://evilmask.gitlab.io/emuera.em.doc/manual/eratohowiki-ERBmanual.html)。
文档用于解释旧语义，具体兼容结论以固定内核/实际样本为限。
重复资源的首定义规则还需与目标原版 Skia 做完整对拍；本轮证明首对象不再崩溃/被污染，不证明全量资源优先级完全一致。

## 模块化与功能完整性复核

`NativeObservation` 只读普通变量，`NativeDecision` 只负责菜单上下文指纹，
`NativeControl` 只负责可选本机传输，`NativePaths` 只负责旧路径解析；
`NextBridge` 继续使用原邮箱、原世界状态、原计时器、原存档。
Python 在现有 ContentTools/MCP 上增加可选 native 工具，而不是再建一套 AI 框架。

不新增第三方运行依赖、消息总线、第二个世界模型、自动重试/回滚、表达式执行或万能插件系统。
1 MiB 限制仅约束本机控制请求的传输分配，不截断口上、菜单或日志；历史仍可完整分页。
未配置字段明确不可用；静态搜索不假称当前合法出口；queued/handled/剧情结果三者区分。

同一菜单的文字/选项/来源、观察字段和消费回执均进入 DecisionId，纯 request/revision 刷新不进入。
该指纹不含全部世界变量、所有图像像素或所有隐含可用性条件，不叫完整状态 CAS。
每次 choose 重新绑定当前请求一次，消费时依旧检查原生 request，临界定时竞争仍可能拒绝。
不能通过“允许旧 raw 请求”“关闭动画/计时”“只给 AI 读不让操作”来绕过这个问题。

## 实际蛇版流程（本地私有材料）

原 ZIP：123,472,854 bytes；
SHA256 `3eb50a6b5c16596f42bcdaa0ec2070032c339338c2d169e83a6b6226df7e8a4f`。
版本自述 4.910 / CH2024.01，不是已经确认的最新蛇版。此次没有改原包。

正常标题新游戏、保留原有作者选项、保留原动画地图，完成 160 角色初始化。
通过游戏既有菜单选择住处和开始日程；启动时选择跳过其 UPDATE 选项，UPDATE 分支未验收。
通过游戏的补丁设置启用原有即时存档，而非注入变量或直接调用内部存档函数。

1. 起点 location=53、day=1、time=420。
2. 原生命令 400、真实出口 22；正常处理途中相遇事件，进入 location=22、time=432、target=68。
3. 原生命令 300：由正常分派执行 `M_KOJO_MESSAGE_COM_K68_300_1`；
   time 432→442，SELECTCOM=300。没有直接 CALL 口上来冒充真实互动。
4. 原生存档菜单保存 slot 0，331,682 bytes，
   SHA256 `bfd8cd8397335da37dfd3b2187199ac2c2c70e7f389fa67fc66244ef8c1949aa`。
5. 同进程停止/重启，正常标题读档；会话代次不同，8 个观察字段及角色数完全相同。

重载字段：master=0、target=68、day=1、time=442、selectedCommand=300、
masterLocation=22、targetLocation=22、mainMap=0、CharacterCount=160。
这不是全存档字段对拍、原版 Skia 交叉读档，也不证明随机事件在另一运行必然选择相同角色。

测试后对副本 ERB/CSV/resources/lang 的 **4,335 个文件逐字节核对，全数未改变**。
配置和本次产生的存档另列，不纳入“完全只读运行”的错误说法。
原始口上、图片、完整路径/屏幕日志、存档和操作凭据未上传公共仓库或 CI。

## 实际窗口与独立 AI 工具链

在 Xvfb + Mesa llvmpipe 的 OpenGL compatibility 窗口正常读档，实际检查地图画面，
再通过现有画像显示按钮看到幽香立绘。不是读取图片尺寸就算显示成功。
当前原生画面仍有裁切/布局问题，字体使用本机替代，不能宣称多分辨率或原字体视觉还原通过。
系统没有音频设备，首次图形运行记录了 ALSA 错误并回退 dummy；未称音频验收通过。

独立 MCP 进程连接同一实际游戏：地图 request 656→661，约 600ms 后 DecisionId 不变；
旧 raw input 拒绝，旧 guard 的当前有效菜单选择排队并实际返回正常菜单，重复选择拒绝。
实际窗口最终正常停止/关闭，进程返回 0，完整退出记录三项 true。
无外部 GPT/Gemini 调用，也未把私有口上发送给模型。测试是协议/游戏链路验证，不是模型决策质量评价。

## 可重复自动化与性能

本地最终 Python：184 方法，182 通过、2 明确跳过（Windows 专项句柄和 CI 独立 >4 GiB 用例）。
本轮新增 15 项 Python 方法。日志/游标/选择上下文/路径 C# 共 17 项，本地通过，其中 6 项为新增。
实际 gEmuera + Godot 构建 0 warning / 0 error。
通用 runtime 的额外本地复跑因仅安装 SDK 9 而目标为 net10.0，被 NETSDK1045 阻塞；没有改目标框架或记为本地通过。该层由远端 Foundation 的实际运行验证。
原创原生脚本还执行 LOCAL、资源冲突、动态分派、中文/错误输入、定时等待、存读档，
1,024 条突发输出、历史回看、同进程重启以及作者修改/恢复闭环。

新增 `tools/ci/native_control.py` 真正启动独立 MCP、TCP 控制和原生 ERB；
验证 80ms 定时重绘、450ms 延迟、重复/旧输入拒绝、重启状态复原、原生线程/帧处理/游标释放。
正常退出码和唯一完整 SHUTDOWN 必须同时存在；测试失败时的强制清理不计通过。

30 次本地 MCP observe 往返中位 **16.670163 ms**，不含模型推理、远程网络和整部游戏渲染。
三次本地原创原生运行主线程处理峰值 **38.7276 / 19.0739 / 32.539 ms**，
P95 **30.2357 / 14.4726 / 19.6327 ms**。这是当前受限测试环境的真实读数，
不能拿较早运行的较小数字替代，也不能称每帧满足 2ms 预算。
2ms 是协作式循环预算，不能中断一次渲染；性能问题保留，不通过删除显示功能解决。
原始样本、环境和范围在相邻 JSON；未宣称新的速度倍率。

## 后续不可删除的验收

本轮提供了真实游戏链路和可复验原型，不是全面移植完工。
仍需：原生状态驱动的现代地图/角色/互动界面、口上与演出稳定锚点，
蛇版/沙盒逐槽位美术绑定、完整背景/表情/服装/音频/动画、编辑器 GUI 与实际模型接入。
双来源取舍仍按角色/场景成套一致性和授权决定，不把沙盒或蛇版整体置顶。

必须继续对完整目标版本、更多区域/角色/作者变体、不可走出口/不可用命令，
特殊鼠标输入、缺增强资源、不同分辨率、硬件 GPU、原版存档互操作做真实验收。
本轮只验证部分真实观察字段，不能销掉全量差分义务；不改变 CM03—CM10 的原定目标。

进入主线前还需要整理 #20/#22/#24 依赖、独立审查、最终目标树重跑。
回滚只撤回本分支或其提交，不影响原分支和用户原包。恢复继续使用原作者服务，不另造写回逻辑。

## 精确代码提交的远端组合检查

`41ed576c7d1719a6b512c46019b9e3e28ab42f3c` 的七组检查均实际 completed/success：

| 工作流 | 运行 | 覆盖 |
|---|---|---|
| Bootstrap | [48915146669](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146669) | Windows/Ubuntu 原作者及内容检查、实际 >4 GiB ZIP64、差异基准 |
| Foundation | [48915146677](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146677) | 两平台通用运行时与 Godot 合成场景树 |
| Native/presentation | [48915146744](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146744) | 两平台日志/游标/guard/路径；Windows 真实原生及新增独立 MCP 步骤 |
| Content images | [48915146681](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146681) | 两平台真正安装 Pillow 并执行图片/动画帧审计，不靠缺依赖跳过 |
| kojo | [48915146717](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146717) | 固定真实解析器互操作，不是编辑器 GUI |
| Source evidence | [48915146601](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146601) | 精确跟踪源码归档，不含私有资源 |
| Local native kit | [48915146683](https://github.com/Derstedt/EraTW-Next/actions/runs/48915146683) | 固定上游和实际编译工具链，排除字体/游戏 |

前一实现提交的 Windows 路径失败保留，本次修复后重新运行，不用旧绿灯代替。
下载最后一项的 native-local-source 产物，比较七个上游补丁文件和全部 Next 跟踪 overlay：
**28** 个文件逐字节相同，0 个不一致；未把本地手改的临时副本冒充可复现 overlay。
本报告和 JSON 的后续文档提交若触发新 CI，以该精确提交的 Checks 为准。
本地测量仍归属本报告明确记录的源码，不把远端成功状态冒充同一组性能数值。
