# 真实蛇版与 AI 本机控制：运行和复验

关联 [#23](https://github.com/Derstedt/EraTW-Next/issues/23) / [Draft #24](https://github.com/Derstedt/EraTW-Next/pull/24)。
[实施 Plan](NATIVE_PLAYABLE_PLAN.md) · [复核及证据](reports/NATIVE_PLAYABLE_REVIEW.md)

本轮接通真实 gEmuera 的观察和输入，不是另一个解释器。静态目录仍用于定位源码和资源；
运行时状态、命令执行、时间推进和存档仍只有原 VM 一个权威。
现代 AVG 布局、双来源美术绑定和全量蛇版兼容仍须继续完成，不能以原生窗口代替。

## 1. 准备和启动

检出 #24 的 `feat/native-playable-bridge`。使用专用 gEmuera 工作副本，固定提交
`ff3ce7e090f33c8f935878765e345e9cf1b8904c`；不要在含个人修改的上游工作区运行 overlay。
工具链为 Godot 4.7 Mono、.NET 8/9、Python 3.11+。真实游戏用单独可写副本，原包保持只读。

```sh
git clone https://github.com/wwwXiaoHan17/gEmuera .local/gemuera
git -C .local/gemuera checkout ff3ce7e090f33c8f935878765e345e9cf1b8904c
```

在 `.local/gemuera/global.json` 写入下面内容，避免继承父目录不同的 SDK 选择：

```json
{"sdk":{"version":"9.0.100","rollForward":"latestFeature"}}
```

创建仅自己可访问的本地目录保存连接文件和观察配置。`--control` 指向一个尚不存在的文件；
不要把它放到同步、公共共享或仓库目录，内容包含本机操作凭据。启动示例中的路径需换成本机实际路径：

```sh
python tools/run_player.py --upstream .local/gemuera --game "/private/game-copy" --godot "/tools/godot-mono" --control "/private/session.json" --watch "/private/snake-watch.json"
```

省略 `--game` 使用原创集成场景；省略 `--control` 不开启网络控制。
使用正常菜单选择新游戏、角色/口上配置和地图，不直接调用函数绕过初始化。
只执行可信 ERB；本通道不是执行不可信脚本的安全沙盒。未知沙盒 EXE 不运行。

Linux 本次验证环境需要可写 `XDG_RUNTIME_DIR`；仅在诊断到运行环境预加载分配器导致崩溃时，
在子进程中移除相应 `LD_PRELOAD`，不要求玩家全局修改环境。
无音频设备的测试机可用 Godot Dummy 音频驱动；这不构成实际音频验收。

## 2. 明确而只读的状态观察

配置只允许普通全局/角色数据 token 及整数下标，不允许表达式、计算变量、局部变量求值或变量写入。
它在解释器安全点读取，网络/UI 线程只使用不可变快照。
下面是实测 4.910/CH2024.01 样本的观察配置，不是所有蛇版的通用字段保证：

```json
[
  {"Key":"master","Variable":"MASTER","Indices":[0]},
  {"Key":"target","Variable":"TARGET","Indices":[0]},
  {"Key":"day","Variable":"DAY","Indices":[0]},
  {"Key":"time","Variable":"TIME","Indices":[0]},
  {"Key":"selectedCommand","Variable":"SELECTCOM","Indices":[0]},
  {"Key":"masterLocation","Variable":"CFLAG","Indices":[300],"Character":"master"},
  {"Key":"targetLocation","Variable":"CFLAG","Indices":[300],"Character":"target"},
  {"Key":"mainMap","Variable":"MAIN_MAP","Indices":[0]}
]
```

未载入或无效角色下标返回 `Available=false` 和原因，不用 0 冒充合法值。
这八项和角色数的重载一致性已实测，但不是全部 VM 内存或全部存档字段对拍。

## 3. 人工和 AI 的共同入口

原 GUI、现代按钮和以下接口使用同一个原生输入邮箱。先独立构建本地内容索引，再启动 MCP：

```sh
python -m tools.content build --source "/private/game-copy" --database "/private/content.sqlite"
python -m tools.content mcp --database "/private/content.sqlite" --native-endpoint "/private/session.json"
```

默认仅增加 `native_observe`、`native_history`；允许实际操作时显式增加 `--allow-native-input`。
沿用现有 MCP `2025-06-18` 握手，不声称同时实现其它协议版本，也没有调用云模型。
连接外部模型前仍需由使用者决定哪些私人文本允许外发。

| 工具 | 含义 |
|---|---|
| `native_observe` | 当前 VM 安全点：会话、请求、revision、屏幕、当前按钮、源位置、观察字段、处理回执 |
| `native_history` | 读取保序输出/源位置/状态记录；通过 first/limit 分页，不丢弃中间文本 |
| `native_input` | 严格匹配 session/request/revision 的一次输入；适用于文字、确认等 |
| `native_choose` | 在观察到的菜单意图未变时选择一个当前展示按钮，允许纯定时重绘刷新 |

`queued=true` 只表示入原邮箱，不表示行动成功。继续观察 `Receipt` 和游戏结果；
`Outcome=handled` 只表示原 handler 返回，非法输入也可能由 handler 正常拒绝。
断线不自动重试，因为丢失响应不证明未入队。返回 `queued=false` 后重新观察，不能盲重发旧操作。

## 4. 动画菜单不能靠关闭计时器适配 AI

真实地图每约 80ms 重绘一次输入请求。严格旧请求继续拒绝。
`native_choose` 使用 `frame.DecisionId`，验证会话、输入源/类型、菜单文字和选项、
显式观察字段、最近消费回执等未变后，绑定到当前 request/revision，随后原线程仍再次验证。

```json
{"name":"native_choose","arguments":{"context":"COPY_CURRENT_DecisionId","value":"COPY_ADVERTISED_CHOICE_VALUE"}}
```

这不是完整世界状态 CAS：未配置的变量、图像像素与所有隐含门禁并不在指纹内。
它也不证明展示按钮一定可执行，真正门禁仍由原 VM 判断。
新会话、改变的选择上下文、已经消费的意图均不能复用；纯计时刷新可以复用。
只绑定一次，不循环抢时间窗，不暂停原生计时器，不另建动作队列。

本机诊断还可通过 `python -m tools.native_client --endpoint ...` 从 stdin 接收一次 JSON 请求，
支持 observe/history/input/choose/stop/restart/close。stop/restart 完成值与 close 的 scheduled 明确区分。
close 正常退出后连接文件删除，不能将 `close` 没收到响应当作需要再次提交的理由。

## 5. 实际内容复验

在可信游戏副本按正常界面完成初始化，记录口上作者配置；本次保留动画地图、默认作者选项。
从角色所在地图选择原生移动命令、一个真实出口，处理中途事件，再选择当前实际角色的会话命令。
应检查原 VM 的源位置/保序记录与状态推进，而不是只检查静态文件名命中。

通过游戏自带补丁设置开启其原有即时存档功能，再使用其存档菜单保存。
记录观察字段，停止并同进程重启，从正常标题菜单读档，核对字段与会话代次。
中途随机相遇可能不同，不把特定随机角色写成通用必然结果。

实测路线、文件完整性和未覆盖项见复核报告。截图、口上正文、完整日志、存档只留本地。
演出资源应按角色/表情/服装/地点分别择优，不全局偏好任一来源；本轮尚未把该选择器接进现代界面。

## 6. 原创自动回归

```sh
python -m unittest discover -s tests -v
python tools/check_repo.py
python tools/compose_gemuera.py .local/gemuera
python tools/compose_gemuera.py .local/gemuera
```

在上游目录完成实际 `dotnet build gemuera-c#.csproj -c Debug`，并设置 `GODOT_BIN` 后：

```sh
python tools/ci/native.py .local/gemuera
python tools/ci/native_control.py .local/gemuera
```

第二条启动独立 MCP 进程和真实原生宿主，验证 80ms 重绘、450ms 延迟选择、重复/过期拒绝、
状态恢复和正常关闭。通过后必须有唯一完整退出记录及进程 0 退出；失败清理不计通过。
公共 CI 只使用原创场景；真实游戏未上传 CI，两个证据范围不得互相替代。

## 私有地图与演出配置

- `--route-map 路径` 需要 `--watch` 提供原生观测键 `area`、`room`。映射是 JSON 数组，每项含 `Area`、`Room`、`SourceFile`、`SourceLine`、`Function`、`Value`、`Label`、`ToArea`、`ToRoom`。按实际 `observe` 返回的源文件拼写、原生等待位置和选项值填写。它只标注本来就有的唯一按钮；费用、拒绝、相遇和到达由原 VM 决定。
- `--stage-score 路径` 读取本地 JSON：`Lines` 逐项提供 `Source`（`File`、`Line`、`Function`）及 `Text`；`Wait` 同样填写实际输入等待的位置（`File`、`Line`、`Function`）；`Cues` 的 `Line` 是上述行的 1 起始序号，另需 `Track`、`StartMs`、`DurationMs`。字幕用 `Subtitle`；`Music`、`Ambience`、`Effect`、`Voice` 可引用同目录的本地 `.ogg`。源行与文字不匹配、等待已推进或没有音频设备，不应阻塞原生输入；回看只显示字幕，不重放游戏或默认播放声音。
- 原生成功加载后，观测帧的 `LoadEpoch` 变化并报告 `LastLoadedSlot`；旧意图不得恢复。它不证明 W2 真实分支对照通过，也不声称传统存档能够直接恢复到任意等待点。

W2 本机离线核对：将存档时、同分支推进后、实际读档后的三个原生 `observe` JSON 留在私人目录。运行 `python -m tools.compat.w2_restore saved.json later.json restored.json --slot 2 --field day --field time`；字段按本地观察配置选择。这只核对已声明字段、实际读档代次和等待位置，不验证未观察状态或兼容性；命令本身不会启动游戏。

演出谱的 `Pose` 可使用同目录 PNG 作为临时姿态层。等待推进或动作素材缺失时隐藏；它不会替换工作台的常驻角色资产，也不会从该图片推断剧情或镜头规则。
