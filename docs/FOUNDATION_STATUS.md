# 基础框架：实际运行与验收状态

关联：[#10](https://github.com/Derstedt/EraTW-Next/issues/10)、[Draft PR #11](https://github.com/Derstedt/EraTW-Next/pull/11)。

本报告的代码验证基准：`4c8fa25ff659d500cd22b16b11b9bc85b0a5d406`，主线基准 `cbc77099260ea2ab1378420f7c94b659f1d8c26e`。其后的报告提交不改运行时实现。PR 测试使用 GitHub 生成的合并引用，实际 head 与 runner 均在日志中。

## 1. 当前有两个不同入口

| 入口 | 做什么 | 不能据此声称什么 |
|---|---|---|
| `apps/player` | 独立 C# 会话库与真正 Godot 场景树的合成联调：输入、分页、停止、重启 | 不是 ERB 解释器，也不是已经移植的 EraTW |
| `integrations/gemuera` 经 compose 后的 `NextWorkbench` | 使用真实固定 gEmuera 解释器、原生线程／定时器／存档，外加现代投影与原生视图切换 | 原创测试场景通过不等于完整游戏、全部图形和特殊输入均兼容 |

两个入口没有同时执行同一局游戏，也没有复制一套世界变量。当前它们仍是不同宿主实现，统一生产宿主 API 尚未完成，不能把这项架构欠账藏在接口后面。

作者服务在 `tools/authoring`。它已通过公开 JSON 命令完成“读 → 提案 → 写入 → 真实 VM 再运行 → 恢复”的自动化闭环；kojo 的真实结构解析器也消费了同一份源码。尚无完成的 kojo 图形插件或正式可视化编辑器成品。

## 2. 工具链与固定轮子

| 组件 | 固定版本／提交 | 本轮用途 |
|---|---|---|
| Godot Mono | `4.7-stable` / `Godot.NET.Sdk 4.7.0` | 真实 Godot 构建与 headless 场景树测试 |
| 自有 C# 工程 | SDK 10，由根 `global.json` 选择；库 net8，测试 net10 | 会话测试与基准 |
| gEmuera | `ff3ce7e090f33c8f935878765e345e9cf1b8904c`；SDK 9，另需 .NET 8 runtime | 实际完整宿主与 ERB 内核接入 |
| kojo-editor | `c05f563c640c898f8db07a15d36d52934668fddb`；Node 22 / pnpm 11.22.0 | 实际源码、WASM 解析器与作者服务互操作 |
| EraCore | `38a0ec9cebc083e26be1c36b8226675bd73bad4a` | 替代候选构建调查；本轮未通过，不是生产依赖 |

SDK 的补丁版本通过 `latestFeature` 解析，runner 镜像也会更新；这是限定主版本和上游源码的可重跑实验，不宣称完全位级可重复。每次对比性能必须保存环境和实际版本。

## 3. 自有框架运行

检出 `feat/foundation-integration`；已有工作区先检查本地修改，不做强制重置。

```sh
python tools/check_repo.py
python -m unittest discover -s tests -v
dotnet run --project tests/runtime/EraTW.Next.Runtime.Checks.csproj -c Release
dotnet run --project tests/runtime/EraTW.Next.Runtime.Checks.csproj -c Release --no-build -- --benchmark
dotnet build apps/player/EraTW.Next.Player.csproj -c Debug
```

安装 Godot 4.7 Mono 后，将 `GODOT_BIN` 设置为其可执行文件的完整路径，再执行：

```sh
python tools/ci/godot.py smoke --project apps/player
```

在普通终端使用 Godot 编辑器打开 `apps/player/project.godot` 可运行合成界面。`python tools/ci/godot.py install` 从官方 release 下载并校验 digest；在 GitHub Actions 中会写 `GITHUB_ENV`，普通终端需要自己将打印的路径设为 `GODOT_BIN`，脚本不会神奇地修改父 shell。

## 4. 真正运行固定 gEmuera

目前实际内核联调在 **Windows** 验证。安装 .NET 8、9、10 和 Godot 4.7 Mono；不要把 Linux 上独立 Godot 界面通过理解为原生适配也已跨平台通过。

在本仓库根目录执行，`.local/gemuera` 必须是新的独立工作目录：

```sh
git clone https://github.com/wwwXiaoHan17/gEmuera.git .local/gemuera
git -C .local/gemuera checkout --detach ff3ce7e090f33c8f935878765e345e9cf1b8904c
python tools/compose_gemuera.py .local/gemuera
```

进入上游工作目录固定其 SDK，再构建：

```sh
cd .local/gemuera
dotnet new globaljson --sdk-version 9.0.100 --roll-forward latestFeature
dotnet build "gemuera-c#.csproj" -c Debug
cd ../..
python tools/ci/native.py .local/gemuera
```

最后一条实际运行两次完整原创 ERB 测试：原始脚本一次，经作者 JSON 接口修改后一次，然后验证恢复的原文件字节。测试使用独立临时游戏目录，避免污染玩家存档。命令要求 `GODOT_BIN` 已设置。

交互体验入口是组合项目的 `res://Next/NextWorkbench.tscn`；用 Godot 打开 `.local/gemuera/project.godot`，选择该场景运行，默认使用原创 fixture。也支持 `--game-root=<完整目录>`，但真实游戏属于待验收路径，必须先复制到隔离工作区，不能直接拿唯一的玩家存档试验。UI 有“切换现代 / 原生视图”；现代部分没有擅自翻译原图形操作。

compose 只修改一次确认过的线程文件并添加原创 `Next` 目录。重复组合会明确报错；应新建干净的临时 checkout，不提供无条件清理他人工作区的命令。

## 5. 作者服务使用

默认只读；仅对独立作者工作区加 `--allow-write`。请求是 stdin 一份 UTF-8 JSON，响应是 stdout 一份 JSON，错误用非零退出码。跨平台推荐由编辑器／Agent 的 subprocess UTF-8 管道调用，不依赖旧 PowerShell 管道的默认编码。

```sh
python -m tools.authoring --workspace <独立作者目录>
```

示例请求：`{"operation":"read","path":"ERB/MAIN.ERB"}`。

`read` 返回 revision、encoding、原文和函数词法索引；`propose` / `apply` 使用 `expected_revision` 与 `edits`，每项包含 `start`、`end`、`expected`、`replacement`。**偏移是原文件字节位置，不是 JavaScript UTF-16 下标，也不能减去 BOM 后擅自重算。** `restore` 接受当前 revision 与备份 revision；`export` 要求显式文件哈希、作者、许可和基线。

允许任意多行 ERB 源码修改，不强迫复杂逻辑转换成简化 DSL。保留未知语法与未改字节。词法索引不是语法／语义验证；kojo CST 与实际 VM 执行是另外两个验证层。导出包 `eratw-next-authoring-draft` 是实验格式，不替代 #2 的公共 Schema。

## 6. 实际验证证据

| 检查 | 实际结果与证据 | 范围 |
|---|---|---|
| Python / 管理工具 | Windows、Ubuntu [通过](https://github.com/Derstedt/EraTW-Next/actions/runs/48809317567)；61 项 | 36 项作者／语料，25 项原管理工具 |
| C# 会话与基准 | 两平台各 21 项及基准 [通过](https://github.com/Derstedt/EraTW-Next/actions/runs/48809317378) | 合成驱动的并发、取消、身份和吞吐 |
| Godot 场景树 | 同一运行中 Windows、Ubuntu [通过](https://github.com/Derstedt/EraTW-Next/actions/runs/48809317378) | 编译、真实场景输入、分页、停止与重启 |
| gEmuera + 作者预览 | Windows [通过](https://github.com/Derstedt/EraTW-Next/actions/runs/48809317541) | 真实动态调用、INPUT/INPUTS/TINPUT/TWAIT、原生 SAVEDATA/LOADDATA、视图切换、编辑再执行和恢复 |
| kojo 实际解析器互操作 | Windows [通过](https://github.com/Derstedt/EraTW-Next/actions/runs/48809317433) | 3 项：真实 fixture、Unicode 编辑往返、坏结构拒绝 |
| 私有上传语料保真 | 本地 2,777 文件 / 5,554 次无改写往返 [通过](reports/foundation-authoring-corpus.json) | 只读字节与词法；不是游戏执行兼容 |

候选原仓测试另行运行，没有被我们的测试替代或隐藏：[上游探针](https://github.com/Derstedt/EraTW-Next/actions/runs/48801696154)。gEmuera 完整构建成功，但原 CoreContractSmoke 的 `v24 leaked PRINTN` 失败；kojo 原单元测试和类型／解耦检查成功，原性能检查失败；EraCore 构建未通过，测试未完成。本项目没有宣称这三个仓库“全部测试通过”。

## 7. 性能读数与限制

C# 桥接在该次 Ubuntu hosted runner、4 逻辑处理器、.NET 10.0.16 上，预热后 100,000 条短文本事件五次约 **56.3–59.3 ms**，分配约 **16.8 MB / 次**。只测有界通道，不含脚本、Godot 渲染或磁盘，不能换算成游戏帧率。

作者工具本地五轮中位数：20 处修改加完整差异预览，128 KiB 约 **30.8 ms**，1 MiB 约 **278.3 ms**，4 MiB 约 **1,444.4 ms**；4 MiB 的独立内存采样峰值约 **138.4 MB**。这不是“性能全面达标”：大文件完整 diff 不宜逐键触发，仍需测量驱动的改进。原始数据见 [作者基准](reports/foundation-authoring-benchmark.json)，可运行 `python -m tools.authoring.benchmark` 重现。

ZIP 导出已经改为按块读取、压缩、哈希，不再全包载入内存；回归用例禁止导出走 `Path.read_bytes`。未给它编造全包提速倍数。

## 8. 不能因为原型通过而取消的验收

以下仍是完整目标的阻塞项，不是被评审删除的功能：

1. 用户实际基线游戏的全流程运行、与原版的确定性对拍、真实存档跨实现往返、热修验证。
2. HTML／图片／动态立绘／音频／原始鼠标键盘输入的完整矩阵；原生视图保留不等于所有项已测。
3. 原生会话在同进程中停止后重新加载、失败恢复、长期资源生命周期，以及统一生产宿主 API。
4. 无损演出事件、稳定口上锚点、完整 AVG 时间轴和持久回看。当前“最新显示快照”会合并中间状态，不能拿它直接冒充演出事件流。
5. kojo 可用 GUI 扩展与预览入口、用户工作区到真实游戏事件的上下文定位；当前命令行闭环不是完成的创作工作台。
6. 真实游戏规模的延迟／分配／帧时间基准，以及上游授权链、公共 Schema 和发布验收。

当前交付应保持 Draft；已有证据足以继续协作开发，但不足以发布“完整兼容版”或合并后自动发包。没有独立人类技术批准，不绕过分支保护。
