# N01-A：原生口上执行后端（R2）

[维护者裁决与范围](https://github.com/EraTw-Next/EraTW-Next/issues/216#issuecomment-7730929733)。宿主候选 `86d56d8`，前端 `fd7ead8`。本裁决只替代原 N01 计划中后端待定的部分。保持默认旧路、单一宿主，不回生 ERB，不另起执行状态机，不修改公共契约或上游源库。

## 装配与职责

- B：用 `tools/n01/` 的 `Session.build` 对单一来源模式（UTF-8 `.story` 或 ERB）整批绑定。未闭合的源、依赖或未支持的能力整批拒绝，报告来源及位置。只导出有类型的 IR，不转发源码、命令行或可执行表达式文本。保留清单身份、位置、作用域、顺序及调用目标。命令 `python -m tools.n01.pack ROOT OUTPUT [--drafts]`，写入前校验完毕，不能把旧输出当本次成功。
- A：仅在 `tools/compose_gemuera.py` 和 `integrations/gemuera/N01*.cs` 增加固定宿主的原生加载及指令装配。经验证的 IR 在装载时映射到宿主标签、指令和操作数，复用原生调用栈、跳转、等待、变量和返回。不可把整行源码、表达式或生成的 ERB 交回词法解析。原宿主负责存读和结算。功能范围以当前 IR v9 为准，列清每类是否已接入，不支持的拒绝；部分指令成功不算全覆盖。
- C：`tools/run_player.py`、`tools/n01/launch.py`、必要的隔离启动/验收工具和原创夹具。显式 `--n01-pack` 在开局前选定整包，不在会话内切换。只用可信本地游戏根和已编译包；宿主必须验证实际消费的包与本次选择一致，拒绝伪造、旧版、未知操作、冲突或损坏。使用原生存档格式，以游戏组合和内容身份分区，版本不符拒载，不覆盖旧档。不得同时加载同一内容的 ERB 与 IR。没有选择包时保持默认入口。不得靠固定测试脚本代替实际启动路径。

## 内部交接（不是公共格式）

UTF-8 JSON，单文件对象，`format: "n01-native-1"`、`compiler`、`ir`（精确版本取自 `tools/n01/compiler.py` 的 `COMPILER` 和 `IR_VERSION`，装载器必须匹配）、`sources`（相对路径、摘要、编码）、`shared`（有来源的共享变量声明）、`units`（顺序数组）。每个 unit 含来源序号 `source`、原始标签 `name`、`header`、`params`、`private`、`method`、返回类型 `returns`、局部容量 `localSize`/`localsSize`、`ops`、同体附加坐标 `origins` 与空占位坐标 `placeholders`。位置是 `[line,start,stop]`；操作含 `kind,value,at,exact_target`。复合值按前端类名 `type` 和同名字段递归编码，元组为数组，整数不经浮点，文本保留原样。启动器把整包字节 SHA-256 与会话组合绑定。宿主不信任包自报的能力或状态；不跨会话复用有状态对象。

交接细则：在绑定前拒绝混合源；`sources` 项用 `path,digest,encoding`。`source` 和调用 `target` 是各自数组零基序号，unit 的 `name` 取 `source_name`，`Call`/`Method` 保留原字段并加 `target` 指明唯一绑定单元，不猜大小写。除 Span 外先编码具名结构，只有普通元组转数组。C 通过子进程专属环境 `ERATW_N01_PACK`（绝对路径）、`ERATW_N01_SHA256`（小写十六进制）传给 A，二者缺一或不匹配拒绝启动。C 负责游戏与存档根隔离；A 负责宿主实际消费与校验。

## 实施顺序（维护者补充：基础流程同样禁用 ERB）

1. B 单向导入，不破坏原件；`python -m tools.n01.pack ROOT OUTPUT --drafts` 与 ERB 输入的同构原创场景必须产生相同操作。执行包需要唯一 `SYSTEM_TITLE`，不包含可执行源脚本。仅为真实宿主的槽位读写补齐 `存档 0, "note"` / `读档 0` 对应 SAVEDATA / LOADDATA，操作 `save` 值 `[slot,note]`、`load` 值为整数槽，限制静态安全范围 0–9，不引入路径。执行包版本见上方内部交接。`StyleRead` 在运行时取值，`plain-format` 保留纯文本缓冲，`PaddedLiteral` 由宿主计算对齐与宽度；混合形参支持首个字符串参数及其后的静态私有整数槽。旧包需从保留的输入重新编译。
2. A 编译宿主覆盖层，装载前接管原有脚本加载，原生模式禁止 ERB/ERH 预读、懒载、重载、热换及回退，宿主基础流程也由包提供。不可执行未验证操作。C 将启动根与源分离，只带必要的非脚本数据，存档绑定组合，拒绝直接导入异版档案。
3. C 用真实宿主无源目录，从 `SYSTEM_TITLE` 开始跑原创双端样本，验证原生存档读回、输入和状态。A/B 按失败层修复。D 核最终差异与失败路径；只有验收后才进入批量转译。

## 本地使用

`tools.n01.batch` 和 `tools.n01.pack` 默认不猜旧方言。显式传 `--native-rules` 才采用原生适配：合法省略角色下标时读取实时 `TARGET`，随机数使用正上界的原生抽取。唯一且签名匹配的方法才能绑定。动态尝试调用只在当前包内查找；缺名可顺行或转入配对的捕获分支，歧义和未完成的候选不等于缺名。适配结果不能作为旧方言等价证明。

共享整数和字符串由宿主注册，多个过程读写同一份状态。需要保存共享变量时使用二进制存档。条件表达式只求值选中分支，文本插值赋值和字符串表达式赋值分开处理。

在仓库根运行。每次写入新输出文件，原件保留。两条打包命令任选其一，不能在同一源目录混用两种稿件。`.story` 是可编辑输入；JSON 是编译结果，不提供还原 ERB 的接口，也不是加密格式。编译器版本变更须重新打包，旧档留在原分区。

```powershell
python -B -m tools.n01.pack tests/fixtures/n01_runtime/story garden.json --drafts
python -B -m tools.n01.pack tests/fixtures/n01_runtime/erb garden-import.json
```

`--game` 指向独立的非脚本数据根，只含 `CSV/`，其中须有 `GAMEBASE.CSV`，编译时依赖的表也须逐字节匹配。`--upstream` 使用固定 gEmuera `ff3ce7e` 的专用检出。提供 Godot 4.7 Mono 路径和 .NET 构建环境。启动器在独立临时根放置空 ERB 目录满足宿主的目录检查，不复制脚本。新包模式不会转入旧解释路径。

```powershell
python -B tools/run_player.py --n01-pack garden.json --game $DataRoot --upstream $Upstream --godot $Godot
python -B -X utf8 -m tools.ci.n01_runtime --upstream $Upstream --godot $Godot
```

后一个命令仅使用原创样例。验证首次输入、等待、调用、状态、保存后跨进程读档、错档与错摘要拒绝，并独立运行一次旧路对照。单文件可回编不等于完整游戏可装载。

## 验收与退出

用最小原创对照验证两种源经同一宿主得到预期文本、分支、调用、状态、等待输入及返回；保存、重启读档后下一步一致，错组合拒绝、无重复副作用；一次错误包及旧路对照。检查所需构建和受影响测试，D 只读复核真实增量及证据。宿主未跑通、关键能力未接或错档可用时不得宣称后端落地，不进入真实材料批量迁移。不得执行私包或重读私人配置。失败停用新入口，不重放已消费的行动。通过后再归档、按共因处理转译阻塞并整批回跑。精确提交适用 CI 全绿前不提或更新 PR。
