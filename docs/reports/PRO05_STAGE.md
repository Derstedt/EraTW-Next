# PRO05 / 05-D01：原创样例的本地试装前置

状态：实验性本地试装；不是发行包，不关闭整体 D01。精确头提交、Windows 原生验收与最新 CI 结果以 [PR #151 交接](https://github.com/Derstedt/EraTW-Next/pull/151) 为准，不以历史失败或中途复制标记代替最终结果。独立复核仍是未完成门槛。
任务记录：[#145](https://github.com/Derstedt/EraTW-Next/issues/145)。只做本片，不接管 B02、Q01 或 #97。

## 基准与范围

- 计划 #44：`2fd7c48224f350a7aefc2094c008f9fcacfb73e3`。
- 代码 #137：`7d5ed067f6b590c5b9757f23d3bfe88395bb96f6`，tree `9c6ca5a91811881b8592a07f337518c3d3333e48`。
- 原生 gEmuera：`ff3ce7e090f33c8f935878765e345e9cf1b8904c`，使用现有 `tools/compose_gemuera.py`。
- 分支 `build/pro05-offline-stage`；PR base 为仍指向固定代码 SHA 的 `feat/nova-w1-empty-route-panel`，不是 main。
- 写集仅 `tools/release/pro05/`、`tests/test_pro05_stage.py`、本报告。共享 CI、装配器、Godot 项目、依赖、原生 UI、公共协议和其他人的分支不改。

源码来自 #137 的 `review-source-49103634414`，artifact `16671603770`，ZIP SHA256
`2a1ba4866feebfb8b4dd1ee9d14b7adcc94fe0935c7b70eaeaeeb939dd594812`。
归档的 CI checkout 是合并提交 `e6d9b77c7b63f128c004470f24ab853f61a1e4d8`，但其 tree 与上述固定代码完全一致。
基准身份以远端提交和 tree 为准，不用本地恢复检查点的 SHA 代替。后续恢复使用 PR #151 的 `review-source-49116769483`（artifact `16677760242`）；外层 ZIP SHA256 `aca1dc1caba35546b1fbdeaac25d903b1fdc674eaae22a148a808fbe9b7b8378`，其 tree `b67a61a693f8a1fe6902bdd7491c49813bd0f2e8` 与头 `2bf98344c0a004d88d77157261b41e3a7eb69c73` 一致。每次提交前剔除本片五个新增文件后重新计算 tree，仍为基准 `9c6ca5a91811881b8592a07f337518c3d3333e48`：原有 292 文件不变。

维护者在收到上一轮隔离补丁、未完成项及 R2 边界后，明确要求补充运行前置并实际提交 PR；#145 保存了有限实验 Plan。
这不是第三方再分发授权、独立人类审查或正式放行。共用账号不产生额外责任人配额。

## 运行项、构建项、权利项

| 类别 | 内容与处置 |
| --- | --- |
| 运行必须 | 固定 Godot 4.7 Mono Windows x64 的引擎和控制台入口、GodotSharp API/加载器/配置、.NET 8 hostfxr/运行库、已构建程序集及其声明的托管/原生依赖、导入资源、完整原创 Next overlay 与夹具。缺件拒绝。 |
| 仅构建 | Git、Python 3.11+、SDK 9 与 .NET 8 引用包、NuGet、Godot 导入、项目文件和构建缓存。试装启动器不运行构建、导入或 Python；暂存排除 SDK/packs/obj。 |
| 未获分发批准 | gEmuera 派生文件、插件、字体、传递依赖和实际制品的完整权利链。主线 THIRD_PARTY_NOTICES 与 #82 是来源记录，不是整包许可。 |
| 本地用途审阅 | 三个输入组件逐个绑定内容摘要和非空证据，默认 unknown。调用者的 approved-local-use 只表示本次本地试验审阅；`--distribution` 始终拒绝。 |

官方 Godot 安装沿用 `tools/ci/godot.py` 的 4.7 Windows SHA256
`73087f2ef4940be2c0bff358280053912182aca82b85891d6e42d9ebc5c26880`，不另造下载器。
实际运行器与字体不入仓、不作为 CI artifact、不随交接包。
未知用户 EXE、上传游戏/沙盒、私人存档与模型服务完全不使用。

## 实现

`stage.py` 默认预检，不创建目标。报告缺件、目标、逐卷新增空间估计与退出码；Windows 从实际卷读取分配单元，余量默认 64 MiB。
现有源文件不计新增占用；只生成一个新副本，没有下载、解压、备份或可预支删除的旧版。未知缺件的大小不宣称已估齐；游戏后续存档/缓存增长另验。

显式 `--apply` 仅创建此前不存在的新目录，空目录也拒绝复用。先写 incomplete 标记，复制并验证哈希、再次核对源清单，最后写 ready 再移除 incomplete。
中断留下本次新目录，不自动清除未知文件、不切换旧安装。拒绝遍历、符号链接/junction、Windows 非法名/大小写冲突、私人材料和非原创 ERB。
固定源文件逐字节核验；仅允许 Godot 为已知原创脚本/图像生成的 UID/import 边车，不能借此引入新脚本。

`Start-Original.ps1 -CheckOnly` 在 PowerShell 内核对全部已复制文件，不执行引擎、不给原生 PASS。
不传此参数才启动实际 `res://Next/NextWorkbench.tscn` 与 `--game-root=.../Next/fixture`。
.NET 与 APPDATA/LOCALAPPDATA 指向新试装目录，退出后恢复父进程环境。不设置模型端点、Key 或控制端口。
这是可写开发试装目录；只读安装路径、正式更新/卸载不是此片已验能力。

## 验证与证据等级

上一轮四文件本地原型：管理检查 296 文件；272 项 unittest 中 267 通过、5 跳过；30 项专项通过。
这是历史文件操作证据，不是 Windows/Godot 实机结果。本轮恢复后先原样重跑 30 项，退出 0。

实际 Draft PR：[#151](https://github.com/Derstedt/EraTW-Next/pull/151)。首提交 `ef8c4e87f67668706d003f951ae8281f1131d9b5` 的 Bootstrap run `49113987349`：Ubuntu job `151079970589` 通过；Windows job `151079970895` 失败（277 项：270 通过、1 failure、1 error、5 skip）。实际完成固定公开源码构建与官方 Godot 摘要校验，但导入在 240 秒超时，未进入真实试装。另在 PowerShell 5.1 复现 `Get-FileHash` 不可用；PowerShell 7 的同路径检查通过，不能据日志末尾无条件标记宣称两个 shell 都过。首轮错误和后续修正分开保留。

后续修正：用两端内置 .NET SHA256 消除继承 PSModulePath 的模块依赖；子进程退出码不受调用者 PS7 非零退出偏好影响；完整性测试任何断言失败都不再打印成功标记。另以系统 `whoami.exe`（只读控制探针，不是游戏）验证两端实际非零退出与环境恢复，不运行结构替身。验证器使用文件日志而非可能被子进程继承的管道，仍要求原进程在 240 秒内退出；保留成功/失败 stderr，不把超时改成通过，也不宣称解决 #97。Godot 安装不再将临时路径写进后续共享 job 环境；原生外观模式纠正为既有入口的 `write`，不更改原生断言。

`2bf98344` 的 Bootstrap run `49116769529` / Windows job `151088714276`：279 项增加前的 278 项中 272 passed、1 error、5 skip；PowerShell 5.1/7 完整性和退出码/环境恢复均通过。固定原生构建及导入退出 0，但导入 stderr 的 `EditorSettings not instantiated` 仍保留，不声称 #97 已修。原生暂存卡在 `Microsoft.Data.Sqlite.dll`：中间命名空间被 `.sqlite` 私人数据规则误判。

针对该真实失败，`b207513aceaf33344d91720ed58bcdde118fdd53` 先增加回归并记录失败，再仅允许固定 Debug 路径的该程序集；不允许任意 `.sqlite.dll`。同一测试同时验证复制字节、删除声明依赖后仍拒绝；数据库本体/备份/同名其它路径/存档复合后缀继续拒绝。该提交本地管理 297 文件、全量 279 项（271 passed / 8 skip）、专项 37 项（34 passed / 3 Windows-only skip）均退出 0。八项跳过是原有五项加三个 Windows 专项，不是假装本机运行 Windows。

该提交的 Windows run `49120002346` / job `151098902531` 随后实际越过库存，但在资源预检失败（279 项：273 passed / 1 error / 5 skip）：两个 keep-import 的未生成转换路径、缺失的编辑器 MCP 插件，以及原创目录导入附属清单。没有通过这些错误伪造原生结果。

`a57477834219e1087f79a3310a72d9c9d6d30dcc` 在本片区分运行必需与构建期备注，不编辑共享 Godot 配置或引用。依据 [Godot Keep File 说明](https://docs.godotengine.org/en/stable/tutorials/assets_pipeline/import_process.html) 和固定上游 `config.toml.import`：keep 仍必须有原文件；其未生成 remap 与 `project.godot` 的 `editor_plugins` 缺件列为 `build_notes`。同一缺失地址在场景或 autoload 中仍阻断；未修改的缺字体反例仍通过。已知原创 `NEXT_DUPLICATES.csv.import` 只接受预期 importer/source_file，不接受新脚本/内容。overlay 不匹配输出缺少、额外、改写的具体文件名。两组正反反例先在旧预检失败、修后通过；本地全量 281 项为 273 passed / 8 skip，专项 39 项为 36 passed / 3 Windows-only skip，管理 297 文件、diff 检查均通过。原生实测结论另以此代码的 Windows 作业及 PR 回填为准。

随后 Windows run `49121055492` / job `151102220090` 保留了真实下一反例：281 项为 275 passed / 1 error / 5 skip。旧预检已不再误报 keep/editor 引用，但固定 Godot 实际生成的原有 SVG、PNG 边车和 `GAMEBASE.986430.translation` 尚未列入库存。本片继续修正导入清单：仅为固定原文件接受匹配 importer/source_file 的 `.import`，仅接受固定 `GAMEBASE.CSV` 导入记录明确声明的 `GAMEBASE.986430.translation`，不按扩展名批量放行。该命名来自固定原创 CSV 的第二列表头和 [Godot 4.7 CSV 导入器](https://github.com/godotengine/godot/blob/4.7-stable/editor/import/resource_importer_csv_translation.cpp) 的派生规则，不改原创 CSV。新增反例在旧版失败，修后正例、错绑、未知导入器、额外文件和缺失声明输出均通过。本地最新全量 282 项为 274 passed / 8 skip，专项 40 项为 37 passed / 3 Windows-only skip；实际原生结果仍须读取精确新头的 CI，不把这些文件操作结果混作原生 PASS。

本轮发现并修复两个真实预检遗漏：移除 `GodotPlugins.dll`、只留 `_console.exe` 而无主引擎，旧版均错误放行；新增反例先失败、修复后通过。
加载器依据为固定 Godot 源码 `modules/mono/mono_gd/gd_mono.cpp` 的 `initialize_hostfxr_and_godot_plugins`。

专项测试分层，不混称：

1. `StageTests` 的 PE/程序集内容是原创、不可执行结构替身，仅证明预检/复制/拒绝行为。
2. Windows PowerShell 5.1/7 实际解释执行 `-CheckOnly`：中文空格路径成功，篡改、缺件、incomplete、空清单均拒绝，文件字节不变；从不运行替身 EXE。
3. `NativeTrialTests` 在现有 Windows GitHub Actions 测试作业执行真实验证；本地显式入口如下。只在新临时目录取固定公开源码，调用现有装配和 Godot 安装器，使用 SDK 9 构建、240 秒原导入上限。之后复制独立运行库，暂存到普通和中文空格路径，清除运行 PATH 中的 SDK、核实 staged dotnet 的 SDK 列表为空；复用 `tools.ci.native.execute` 的原生 ERB、资源、状态变化与完整关闭判据，150 秒原运行上限不放宽。没有游戏/模型私有输入，不上传构建产物。

Linux 不能运行新增的三项 Windows 验证，明确 skip；现有跳过项和断言不修改。Windows CI 成绩必须以本 PR 精确提交的日志为准，失败保留真实原因，不用结构替身顶替。

```powershell
python tools/check_repo.py
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p test_pro05_stage.py -v
# 显式同意准备公开固定工具链；需 Git、SDK 9、.NET 8、Windows PowerShell 5.1。
python -m tools.release.pro05.verify_native --prepare
```

原生验证使用 headless 实际引擎而不是物理显示器；即便通过，也不证明干净机、GPU/字体观感、无网络抓包、完整游戏兼容或正式发行。
B02/Q01、独立人审与 Snow 的普通权限/无 SDK 设备验收仍是整体 D01 未完成条件。仅检查新目录未带 SDK、限制 PATH 并成功运行，不等于物理干净机未装运行库；本片也不是恶意共享目录的安全沙箱。Godot 导入 stderr 的已知诊断单列，不能据一次退出 0 关闭 #97。

## Snow 的独立试装

以下从固定基准加本片的独立工作副本运行，使用已经准备且经本地用途审核的 Windows 构建输出。
原件只读；目标父目录预先存在；不要选择旧安装、原游戏或作者目录。

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false # 下列预检有预期非零；每步检查 LASTEXITCODE
$Project = 'D:\Local Build\gemuera'
$Godot = 'D:\Trusted Tools\Godot_v4.7-stable_mono_win64'
$Dotnet = 'D:\Trusted Tools\runtime-only'
$Target = 'D:\Local Trials\中文 空格试装'
$Exe = 'Godot_v4.7-stable_mono_win64_console.exe'
$Review = 'D:\Local Trials\review-local.json'
$args = @('--project', $Project, '--godot', $Godot, '--dotnet', $Dotnet,
          '--godot-exe', $Exe, '--target', $Target)
python -m tools.release.pro05.stage @args
# 初次默认退出 2：核对为 review-required / unapproved-component，保留其他真实错误。
# 从报告的 review_template 制作私有审阅文件。
# 实际逐项核对摘要/来源/本地用途后填写 decision 和 evidence，不能把 unknown 批量改绿。
python -m tools.release.pro05.stage @args --review $Review
# 预检应为 0，目标仍不存在；缺件先补齐受信输入，再重新审阅摘要。
python -m tools.release.pro05.stage @args --review $Review --apply
& (Join-Path $Target 'Start-Original.ps1') -CheckOnly
& (Join-Path $Target 'Start-Original.ps1')
```

启动端不要求 Python、Git 或开发 SDK；应看到原创 `NEXT_READY`，一次 Walk 后 `NEXT_STATE:10:`，再由 Finish 正常退出。
正式手工验收另记窗口、字体/资源、键鼠、退出码，以及断网条件；完整性标记不代替这些。
默认启动不需要 API Key。不要从本次生成目录选取第三方素材用于公开截图或打包。

退出后只删除自己明确新建的 `$Target`；程序不提供递归卸载命令，不自动删除原件或既有目录。
保留失败时 incomplete 目录至人工确认，不直接重跑覆盖。源码回滚撤销本片独立提交或反向应用本片补丁；不 reset/clean 他人工作。

退出码：0=对应操作成功（预检/复制不等于原生运行）；2=输入、许可审阅、依赖、卷探针等不满足；3=目标已存在；4=空间不足；5=复制/创建 I/O 失败。
启动脚本完整性失败为 2；实际引擎退出码原样传回。入口错误、未测平台和最终 CI 结果均在 #145/PR 更新，不宣称已合并或发布。
