# T13 原生宿主：运行与交接

这是 Draft #14 的实际原生集成入口，依赖 Draft #11。开发状态与限制以 [二次审查报告](reports/T13_REVIEW.md) 为准。`apps/player` 是合成诊断工程，不是本页的实际游戏入口。

## 准备

需要 Git、Python 3.11+、Godot 4.7 **Mono/.NET 版**，以及原生上游所需的 .NET SDK 9 和 .NET 8 运行环境。纯日志测试使用 .NET 8；通用运行时 CI 另使用仓库锁定工具链，不要为了运行本页覆盖主仓库的 global.json。

在独立工作目录取得本项目分支和固定上游：

```sh
git clone https://github.com/Derstedt/EraTW-Next.git
cd EraTW-Next
git switch feat/T13-native-presentation
git clone https://github.com/wwwXiaoHan17/gEmuera.git .local/gemuera
git -C .local/gemuera checkout ff3ce7e090f33c8f935878765e345e9cf1b8904c
```

上游目录应是专用构建副本，不要指向正在修改的上游工作树。overlay 组装脚本会修改三个受审查的上游文件并复制 Next 目录；它不会自动覆盖已经手工修改的托管文件。

初次需要明确 SDK 时，仅在上游副本中创建其 global.json：

```sh
cd .local/gemuera
dotnet new globaljson --sdk-version 9.0.100 --roll-forward latestFeature
cd ../..
```

已存在该文件时先检查其内容，不加 `--force` 覆盖。重复启动无需再次创建。Godot 与 SDK 版本必须匹配；报错不要通过关闭编译检查掩盖。

## 运行原创集成场景

```sh
python tools/run_player.py --upstream .local/gemuera --godot "/path/to/Godot_Mono_executable"
```

Windows 将 `--godot` 改为实际 Godot Mono console EXE 路径；Python 命令不可用时使用 `py -3`。也可设置 `GODOT_BIN` 后省略 `--godot`。

命令组装 overlay、编译实际 gEmuera 工程、执行资源导入，然后启动 `NextWorkbench`。默认运行仓库自己的中性集成 ERB，并非画蛇又添足本体。按钮包含移动、命名、保存/加载、计时输入、临时文本和突发输出；窗口上方可停止、重新开始、切换原生视图与打开历史。

## 使用已有游戏副本

```sh
python tools/run_player.py --upstream .local/gemuera --godot "/path/to/Godot_Mono_executable" --game "/path/to/trusted-game-copy"
```

先复制游戏及测试存档，勿直接拿唯一存档做兼容实验。原生规则仍可能写存档/配置，路径检查不构成执行不可信脚本的安全沙盒。当前方言配置是 snake；其他方言不在这条入口的验收声明内。

运行成功不等于完整游戏兼容。遇到异常应保存目标版本、引擎 SHA、复现输入、源位置和状态变化，不把整个私人游戏包、字体、美术或日志上传公开 Issue。素材及源码再分发授权仍需单独确认。

## 本机历史

演出日志位于 Godot `user://next/history`，界面历史页显示具体文件路径。它是本机明文 `.etnlog`，可能包含玩家名字和文本，不会由本工具自动上传。清屏/重启不删除历史；完整历史按会话和页码读取。

旧文件在退出后可手工备份或删除；不要在运行中删除当前会话日志。当前没有自动清理策略；磁盘空间必须留意。正常关闭会刷新并关闭日志，但不承诺断电持久性，也不能用它替代原引擎存档。

## 重跑验证

```sh
python tools/check_repo.py
python -m unittest discover -s tests -v
dotnet run --project tests/runtime/EraTW.Next.Runtime.Checks.csproj -c Release
dotnet run --project tests/presentation/EraTW.Next.Presentation.Checks.csproj -c Release -- --benchmark
```

原生与作者修改/预览/恢复联调在构建完成且已设置 `GODOT_BIN` 后执行：

```sh
python tools/ci/native.py .local/gemuera
```

该入口只针对原创集成 fixture，不应改成公开上传完整游戏来取悦 CI。它实际启动 Godot/原生解释器两次，覆盖修改前后预览与字节恢复，不是只做静态语法验证。

## 协作者边界

T05 由 buyixian 在 #12 负责；本轮没有修改 `tests/fixtures/synthetic/`，也没有拿自己的集成 fixture 冒充对 T05 的验收。后续消费 T05 应另开接入变更。公共 Schema 在 #2 协调，内部 NativeEvent/NativeFrame 不应被第三方直接当作稳定公开 API。

本轮文件责任分层：Journal 只负责本机顺序记录，Cursor 负责非阻塞分页，NextBridge/EmueraConsole.Next 负责原生边界，Workbench 负责 Godot UI，EmueraMain.Next 复用上游生命周期。不要在 UI 中直接改角色变量或重新实现原生计时器。
