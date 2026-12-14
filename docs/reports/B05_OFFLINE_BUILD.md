# B05 · Windows 本地源构建与作者联动

用途：为没有可用 NuGet 网络源的开发机提供**独立构建**。不是安装器，不改变 `run_player.py`，不把本机缓存发布出去。候选输入为 #159 `86d56d8fd13c8d4f455440259e31528068b315e1`，不含 #223 或 #227；换树应重新验证。沿用 [基础框架](../FOUNDATION_STATUS.md)、[固定上游](../../tools/candidates.lock.json) 和 [T03 探针](T03_KOJO_PROBE.md)。

## 先准备可信本地输入

在本仓 Git 工作树根使用 Python 3.11+ 和 Git。用已有的本地 NuGet 源或含 `.nupkg` 的完整全局包目录作为输入，不要指向游戏包。需要 `Godot.NET.Sdk`、GodotSharp、GodotSharpEditor、Godot.SourceGenerators 4.7.0，对应 SDK 要求的 .NET 引用包，以及原生工程的 SQLite、SkiaSharp 等传递依赖。只有 Godot 自带的 `GodotSharp/Tools/nupkgs` 不够；可重复传 `--source`。不下载 SDK、不关闭签名检查、不用忽略失败强行放行。

以下 PowerShell 示例由调用者提供环境变量 `B05_FEED`（本地源）、`B05_GEMUERA`（固定上游检出目录）、`B05_DOTNET9`（SDK 9 的 dotnet 可执行文件）。玩家使用 PATH 上的 SDK 10，也可用 `--dotnet` 指定。

```powershell
python tools/offline_build.py --source "$env:B05_FEED"
python tools/offline_build.py --source "$env:B05_FEED" --upstream "$env:B05_GEMUERA" --dotnet "$env:B05_DOTNET9"
```

每条命令打印单独的 `.local/b05-*` 目录、实际 SDK 和项目。成功与失败都保留目录供本地检查，请注意磁盘占用；目录内包含本机路径、包缓存和可能受限的源码，不提交或上传。输出为 `player-source/apps/player/` 或 `host/`，并非给原目录安装依赖。仅用新目录下的 NuGet 配置和独立 `NUGET_PACKAGES`，显式 restore 后 `build --no-restore`。这限定了配置的包源，不是网络封锁、远端漏洞数据审计或位级一致性证明。

- 玩家：复制本树 `apps/player` 与 `packages/runtime` 跟踪路径的**当前工作区字节**，包括未提交修改，不含未跟踪新增文件；使用干净工作树以便复验。默认源不足曾报 NU1100；只传 `--configfile` 还会在项目评估阶段报 MSB4236。项目放到局部配置下后，Godot SDK 解析与还原均可看到本地源。
- 原生：仅接受锁定的 `ff3ce7e090f33c8f935878765e345e9cf1b8904c` HEAD。只读 `git archive` 取该提交，不复制其他工作树的 Next、改动或本地数据。将原仓的对象读取环境仅传给现有 `tools/compose_gemuera.py`，写入新宿主快照。按原生工作流在隔离目录选择 SDK 9.0.100 / latestFeature，不改根 SDK 10 或上游。宿主仍消费本树原有 `integrations/gemuera` 覆盖层，请勿在其中存放私有文件。
- 非目录包源退出 2；缺包、版本不匹配、上游钩子不符或构建失败不转用其他目标。先核实际 SDK 与 `.nupkg` 版本，再检查包源；不同 SDK 即使都构建 net8.0 也可能需要不同的引用包。

## 沿用 #35 的作者适配

保留 ERB 字节为权威，不 Fork IDE，不把常规 `.kojo` 打包当成 2.0 转译。按 T03 准备固定 kojo-editor `c05f563c640c898f8db07a15d36d52934668fddb`、已有依赖、真实 WASM 及单个原创探针副本。在新 PowerShell 会话提供 `B05_KOJO` 和 `B05_NODE22`，从本仓根执行：

```powershell
$env:ERATW_NEXT_ROOT = $PWD.Path
$env:PYTHON_BIN = (Get-Command python).Source
$env:PYTHONUTF8 = '1'
$test = 'packages/erb-syntax-tree/tests/next-authoring.test.ts'
$pin = (Get-Content tools/candidates.lock.json -Raw | ConvertFrom-Json).repositories.kojo.commit
if ((git -C $env:B05_KOJO rev-parse HEAD) -ne $pin) { throw 'kojo HEAD mismatch' }
if ((Get-FileHash (Join-Path $env:B05_KOJO $test) -ErrorAction Stop).Hash -ne (Get-FileHash integrations/kojo/next-authoring.test.ts -ErrorAction Stop).Hash) { throw 'probe mismatch' }
Push-Location $env:B05_KOJO
try {
  & $env:B05_NODE22 node_modules/vitest/vitest.mjs run $test --maxWorkers=1 --no-cache --configLoader runner
  if ($LASTEXITCODE -ne 0) { throw 'kojo probe failed' }
} finally { Pop-Location }
```

## 本次证据与边界

Windows、Python 3.13.7、Godot.NET.Sdk 4.7.0：玩家 SDK 10.0.401 / 引用包 8.0.31 零警告零错误；原生 SDK 9.0.321 / 引用包 8.0.34 零错误，保留 `NextWorkbench.ColdRestoreTests.cs:97` 和 `NextWorkbench.MovementTests.cs:274,377` 三条可空警告。原生 95 项装配散列匹配，同一副本再装配清单 SHA-256 不变：`64c2b7710f88a0750cf8bc593b79fbb25a4fef193d9345d59c620862e3461f09`。这是清单摘要，不是制品摘要。

Node 22.24.0、Vitest 4.1.11 单文件 3/3：真实结构解析、作者 CLI 提议和应用 Unicode 编辑、再解析与逐字节恢复、缺失终结符拒绝。未重跑 #35 的 Node 24 Zone OOM、混合换行反例或上游全套；未验真实 VM、桌面 IPC、完整 W3、发行授权或干净机安装。GPL 上游与私有材料不纳入仓库。供 B06/B07 接收，非 G0 整体放行。
