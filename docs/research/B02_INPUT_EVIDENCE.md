# B02 · 候选与试装输入的权利证据清单

[工作卡](../product/WORK.md) · [#228](https://github.com/EraTw-Next/EraTW-Next/issues/228 "本次只补证据与隔离清单。") · 2026-12-15。续接 [T04 第三方来源记录](../../THIRD_PARTY_NOTICES.md)和[上游核对要求](../UPSTREAM_AND_LICENSING.md)，不是许可文本、分发政策或签名。**D01 不能据此转交试装包，S06 不能据此给素材标 `cleared`。**

优先核两项：上游项目含两份字体及导入映射，不能只查阅读面板是否调用系统字体；试装脚本会为本地验证写入 `approved-local-use`，不是三份来自权利人的许可。本文清点 6 类、30 个核对项（按用途/证据分组，不是 30 个文件），本次新增放行 0。仅查公开源码、元数据和已公开测试记录，未读取私人内容、构建目录或最终制品，未做全量传递依赖审计。

## 固定输入与证据强度

- **候选**：[C 锁](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/tools/candidates.lock.json "#159 的三项固定探针，并非分发授权。") 与 #161、T04 引用的 #11 `70ab8a8` 同一 Git blob `f3f885cee169bcb4bbf984657e2a3fa3c1104fd4`。#159 源树 `311dcb82019641abe413fc8c4048524a0dbc305f`，#161 源树 `183f446e64f45bd01cc27cc2eb09b027d715be6f`，两者 `integrations/gemuera/` 相差 9 个 C# 文件。不能相互借用制品审阅。
- **上游**：[U 固定树](https://github.com/wwwXiaoHan17/gEmuera/tree/ff3ce7e090f33c8f935878765e345e9cf1b8904c "固定 gEmuera 仓库树。") 的[递归目录](https://api.github.com/repos/wwwXiaoHan17/gEmuera/git/trees/ff3ce7e090f33c8f935878765e345e9cf1b8904c?recursive=1 "本次目录响应未截断，含 1269 个 blob。")与[项目引用](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/gemuera-c%23.csproj#L39-L49 "三项直接包引用；Android 下载另有条件。")仅证明源码侧输入。下表路径中 `U` 指此树，`C` 指 #159，`T` 指 #161，非同一目录。
- **试装**：[T 制备](https://github.com/EraTw-Next/EraTW-Next/blob/34d88a5d5ac8cbd7d205c5bd826108d1144bce5c/tools/release/pro05/verify_native.py#L192-L258 "固定上游、装配与导入，选取三根并生成本地审阅。") 取装配后的上游作 `project`、引擎目录作 `godot`、另收运行库作 `dotnet`。[T 收集](https://github.com/EraTw-Next/EraTW-Next/blob/34d88a5d5ac8cbd7d205c5bd826108d1144bce5c/tools/release/pro05/stage.py#L87-L148 "按目录递归收集，逐项排除或拒绝，不是仅复制运行所需文件。")不是版权白名单；表中“核包”指可能进入试装，**不是已在成品出现**。其他处置为“隔离”（不带入）、“本机”（只核既有本地用途）、“禁发”（无独立依据不向外部发送）。未知或换版均回到隔离。

## 核对项

### 组件（11）

| 编号 | 用途及可定位证据 | 处置与缺口 |
| --- | --- | --- |
| 组01 | U gEmuera / GEmuera.Core：运行与规则。T04 记录上游移植自 Emuera；[Core 项目](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/src/Core/GEmuera.Core.csproj "Core 有独立目标框架。") | 核包：逐文件对齐原作与派生来源、适用原文和修改标识；不能借插件或 EraCore 许可证。 |
| 组02 | U `addons/gdUnit4/` 测试插件，目录含 502 个 blob；[许可](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/addons/gdUnit4/LICENSE "Mike Schulze 的插件 MIT 声明。") | 核包：编辑用途不等于未复制。核对插件声明及随附图标，未审不带出。 |
| 组03 | U [项目设置](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/project.godot "编辑插件配置同时列出 gdUnit4 和 godot_mcp。")引用 `addons/godot_mcp/plugin.cfg`，U 目录未见该插件 | 隔离：不能凭配置补装或推断已分发。若实际有文件，另取来源版本和许可。 |
| 组04 | [Godot 4.7 Mono Windows x64](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/tools/ci/godot.py#L19-L26 "版本与 win64 下载摘要 73087f2e… 。")：引擎、控制台、GodotSharp API、GodotPlugins | 核包：比对[引擎原文](https://github.com/godotengine/godot/blob/4.7-stable/LICENSE.txt "引擎版权与许可条款。")、[第三方目录](https://github.com/godotengine/godot/blob/4.7-stable/COPYRIGHT.txt "源码树分项声明。")与实际 Mono 构建；下载摘要不代替随附声明。 |
| 组05 | T 制备 199–238：本机选取 .NET 8.0.x、`dotnet.exe`、`host/fxr` 与 `shared/Microsoft.NETCore.App` | 核包：记录实际补丁号、平台、来源和字节；脚本仅在存在时复制 `LICENSE.txt`、`ThirdPartyNotices.txt`，缺件不能视为无义务。 |
| 组06 | U 直接引用 [Microsoft.Data.Sqlite 8.0.0](https://api.nuget.org/v3-flatcontainer/microsoft.data.sqlite/8.0.0/microsoft.data.sqlite.nuspec "Microsoft 的固定版包元数据标 MIT。")：数据库访问 | 核包：按解析结果查实际 Core 程序集和声明。T 收集对指定 DLL 的例外不适用于数据库或备份。 |
| 组07 | U 直接引用 [SkiaSharp 2.88.8](https://api.nuget.org/v3-flatcontainer/skiasharp/2.88.8/skiasharp.nuspec "元数据定位源提交 7af1d08。")：图像处理 | 核包：比对[该提交原文](https://github.com/mono/SkiaSharp/blob/7af1d0840a381c0ce7ef2877454a88dbb2949686/LICENSE.md "列 Xamarin 与 Microsoft 版权和保留声明条件。")；原生 Skia 及编解码器单独查，不套用托管层条款。 |
| 组08 | U 直接引用 [SQLitePCLRaw.bundle_e_sqlite3 2.1.12](https://api.nuget.org/v3-flatcontainer/sqlitepclraw.bundle_e_sqlite3/2.1.12/sqlitepclraw.bundle_e_sqlite3.nuspec "Eric Sink 的 bundle 元数据标 Apache-2.0。") | 核包：核实际 provider、原生库及各自许可和 NOTICE；bundle 表达式不覆盖传递项。 |
| 组09 | C 锁 EraCore `38a0ec9`：备选引擎；T04 另列 Emuera、LibWebP | 隔离：不是 T 制备指定上游；选用时重核派生代码、第三方库及字04。 |
| 组10 | C 锁 kojo-editor `c05f563`：作者工具，[T03](../reports/T03_KOJO_PROBE.md) 为技术探针 | 隔离：T04 记录 GPL-3.0-or-later；若携带，核连接方式、修改标识、对应源码、许可全文和字体，不能仅凭分进程豁免。 |
| 组11 | T 制备使用 SDK 9；U `Godot.NET.Sdk/4.7.0`；[Pillow 12.3.0](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/tools/content/requirements-audit.txt "可选图片审计依赖。")供离线准备 | 隔离：不将开发工具、缓存或 U 的 Android 条件下载当作 Windows 必带内容；若随工具另发，重新列依赖。 |

### 修改与派生（5）

| 编号 | 用途及可定位证据 | 处置与缺口 |
| --- | --- | --- |
| 衍01 | [C 装配器](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/tools/compose_gemuera.py#L263-L321 "从固定上游取 15 个脚本路径，叠加 Next 与生成图。")：15 个修补目标及 `.next-overlay.json` | 核包：按原始/修改后摘要逐项目对应组01与贡献者；补丁、修改后源码及程序集分别核，不能仅标本仓 MIT。 |
| 衍02 | `project/.godot/mono/temp/bin/Debug/` 的 `gemuera-c#.dll`、`GEmuera.Core.dll`、`GodotSharp.dll` 及[依赖检查](https://github.com/EraTw-Next/EraTW-Next/blob/34d88a5d5ac8cbd7d205c5bd826108d1144bce5c/tools/release/pro05/stage.py#L385-L410 "检查 deps.json 中的运行、原生及 Windows 项。") | 核包：展开实际 `.deps.json` 和还原锁，逐一匹配版本、RID、路径、摘要与声明；检查调试符号及额外文件，不凭存在性放行。 |
| 衍03 | U `assets/icons/` 13 个 SVG、`main.jpg`、`assets/lang/` 四个文本及 `assets/text/` 三份配置文本/字节 | 核包：分别追溯作图、译文和配置来源；导入纹理、翻译副本及截图另核。未见逐件许可不能借引擎名义。 |
| 衍04 | [#32 背景](https://github.com/EraTw-Next/EraTW-Next/blob/58a43acc14830e78aa5c39a0717e2c7a8d6b81d7/docs/LOCAL_BACKDROPS.md "映射文件、来源记录和 PNG 的交付边界。")：原图、remap/CTEX、裁切缩放、PNG 和映射 | 隔离：按场景追 `provenance.json` 的来源版本、依赖和变换；缺改编/再分发依据则不带图、映射或含私有路径的记录。 |
| 衍05 | [#41 图集](https://github.com/EraTw-Next/EraTW-Next/blob/c89356f7c10767bd288f9ec569cfcd4fe265c117/docs/LOCAL_SPRITES.md "描述表、图层、帧及派生预览分别有来源。")：切片、动画、补边与预览 | 隔离：原图和描述表、每层每帧、组合及派生用途分别核；选择或补边不能补授权，失败留在分母。 |

### 字体（4）

| 编号 | 用途及可定位证据 | 处置与缺口 |
| --- | --- | --- |
| 字01 | U [MS Gothic.ttf.import](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/assets/fonts/MS%20Gothic.ttf.import "原字体与导入目标的对应关系。")，原 TTF Git blob `52aaa44bca14705765e97b79b48433f538c55a31` | 核包：同时查 `assets/fonts/MS Gothic.ttf` 与 `.godot/imported/MS Gothic.ttf-fe31b0559366ecce2136a33451d351df.fontdata`；缺嵌入、转换和再分发证明则两者均隔离。 |
| 字02 | U [Microsoft YaHei.ttf.import](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/assets/fonts/Microsoft%20YaHei.ttf.import "原字体与导入目标的对应关系。")，原 TTF Git blob `71de130ac39f3593d0eea40d6877b95952941463` | 核包：同时查 `assets/fonts/Microsoft YaHei.ttf` 与 `.godot/imported/Microsoft YaHei.ttf-f2e9161c618d6afd8ea5253ee7bd0f7e.fontdata`，要求同字01。映射存在不证明成品已含。 |
| 字03 | C [阅读字体查找](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/integrations/gemuera/NextWorkbench.Typography.cs#L10-L51 "按系统字族选择与回退。") | 本机：只查字族不证明复制权，也不证明字01/02已排除。若嵌入、做子集或导出字形，按实物另审。 |
| 字04 | T04 所列 EraGridMono、Nordwand Mono Air、OpenMono；[材料审计](SOURCE_AUDIT.md)涉及的私人来源字体另计 | 隔离：备选字体逐款核 IPA/OFL 原文、改名和随附要求；私人字体未经证实不提取入包，不用相似字名推断版本。 |

### 声音（3）

| 编号 | 用途及可定位证据 | 处置与缺口 |
| --- | --- | --- |
| 声01 | 音乐与环境循环：[客户端分轨要求](../product/CLIENT.md)。U 与 C 跟踪路径按 `.wav/.ogg/.mp3/.flac/.mid/.m4a` 筛查未见命中 | 隔离：不等于容器、运行生成或实际试装无音频；缺曲作者、录音、循环剪辑与分发许可，留空。 |
| 声02 | 音效与提示音：[W1 静音](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/W1_WORKBENCH.md#L155-L158 "仅预览会话混音，不提供音源。") | 隔离：逐音效查采样库、制作者和成品用途；静音不能消除复制，缺件保留文字提示。 |
| 声03 | 录制/合成人声及历史重放：[客户端声音边界](../product/CLIENT.md) | 隔离：未见录音者、音色、合成服务及重用授权；无依据不用音轨，云端处理另核外03。 |

### 样本（4）

| 编号 | 用途及可定位证据 | 处置与缺口 |
| --- | --- | --- |
| 样01 | [C 夹具](https://github.com/EraTw-Next/EraTW-Next/tree/86d56d8fd13c8d4f455440259e31528068b315e1/integrations/gemuera/fixture "仓库原创测试目录。")：`GAMEBASE.CSV`、`MAIN.ERB`、`NEXT_DUPLICATES.csv` 加装配生成 `probe.png` | 本机：核转换后 `Next/fixture` 与独立测试数据根，保留生成来源；不夹带存档、日志、凭据或其他游戏。不把 `tests/fixtures/` 全部视作试装输入。 |
| 样02 | C 的 `reading-scene.svg`、`reading-scene-strip.svg` 与 [W1 立绘](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/W1_WORKBENCH.md#L30-L37 "贡献者原创中性立绘说明，非私人游戏素材。")：coat/head/scarf 三层四帧、三张 PNG | 核包：两份 SVG 另核贡献与授权；[立绘清单](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/integrations/gemuera/w1-original-portrait/sprites.json#L361 "导出时再分发标志为 false。")不授权其他包；不能仅据 `source: era` 断言私人来源。 |
| 样03 | [ERA 历史样本](SOURCE_AUDIT.md)：4.910 / CH2024.01，供兼容性研究 | 隔离：脚本、口上、补丁、角色、美术和程序分查来源、作者与允许用途；不以收到样本代替分发、改编或外发同意。 |
| 样04 | [#7 后续](https://github.com/EraTw-Next/EraTW-Next/issues/7#issuecomment-7651850543 "完整副本能读取；合作、源码和再分发仍未确认。")：沙盒副本 `c44696da…`，已报告 8621 成员、226 背景导入项 | 隔离：仅引用既有公开统计，旧截断记录另保留。不带 EXE、PCK、素材和提取衍生物；接口合作与资源授权分别等权利人回复。 |

### AI 外发（3）

| 编号 | 用途及可定位证据 | 处置与缺口 |
| --- | --- | --- |
| 外01 | [C 创作上下文](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/AI_HYBRID.md#L169-L177 "创作引用是显式选择的字节范围。")：作者备注、脚本与口上片段 | 禁发：核原作者对选段、目的、接收服务及留存的允许范围；选中、可读或可本地修改都不是外发授权。 |
| 外02 | [C 运行模式](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/AI_HYBRID.md#L32-L45 "经典与离线模式不请求模型。")：实际输出、必要状态、个人记忆 | 禁发：另核玩家知情、角色可见范围、端点、费用和撤权；不发整档、聊天日志、密钥。无证回原作；无 Key 不证明零联网。 |
| 外03 | [AI 权限](../product/AI.md)与[端点限制](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/AI_HYBRID.md#L220-L226 "网络开关和传输限制不是许可。")：云语音、图像、供应商缓存与生成物分享 | 禁发：文本同意不涵盖音色或图像；逐服务查输入使用、保留/删除、训练、输出再利用及撤权。分享另审；未调用模型、未核实际服务条款。 |

## 交接检查

1. **D01**：以[实际构建收据](https://github.com/EraTw-Next/EraTW-Next/blob/34d88a5d5ac8cbd7d205c5bd826108d1144bce5c/tools/release/pro05/stage.py#L156-L177 "开发基准不能替代实际构建的提交和树。")绑定源提交、树、上游和构建后摘要。逐项核 `project/godot/dotnet` 三根、单独加入的 `Start-Original.ps1`、夹具与实际文件，反向列出遗漏、多出和未归属项。对每个实物保留相对路径、SHA256、原始来源/版本、变换、权利人、适用用途、许可/声明及所需源码位置和人工复核记录。缺必需项则阻塞交付，不直接删引用；替换后重建并复核。仅有源码树时，实际文件总数与批准比例均为未知。
2. **不能拿本地验证替代批准**：[T 审阅](https://github.com/EraTw-Next/EraTW-Next/blob/34d88a5d5ac8cbd7d205c5bd826108d1144bce5c/tools/release/pro05/stage.py#L552-L576 "三项匹配摘要和本地用途后构造复制清单。")只核本地范围，`--distribution` 仍拒绝。[D02 空间预检](https://github.com/EraTw-Next/EraTW-Next/blob/736bbb7bca7a040a7af1a7330eaa4bff990ee8a2/docs/reports/D02_RELEASE_PREFLIGHT_PLAN.md "身份和空间预检不是签名或发行放行。")不补权利证明。[#213](https://github.com/EraTw-Next/EraTW-Next/pull/213 "未来原创部分非商用范围提议。")尚未合入，不据此改变[当前许可](../../LICENSE)。
3. **S06**：按[消费器](https://github.com/EraTw-Next/EraTW-Next/blob/b2438ce2dc58c0ad7eec8e109e38c621607742f2/tools/content/slot_matrix.py#L119-L141 "许可按包、来源、已审核条目指纹查询。")逐层对照 `(pack, source, pin)`。缺记录保持 `unknown`，仅有本机用途证据才可考虑 `local-only`；发行候选的 `cleared` 需要独立依据，本表不产生该值。缺任一层则整套降级，换图、换作者、换描述表或映射后重审。[原创联验](https://github.com/EraTw-Next/EraTW-Next/issues/217#issuecomment-7708818510 "只验证消费链，许可为模拟输入。")的 `local-only` 不得导入真实台账。
