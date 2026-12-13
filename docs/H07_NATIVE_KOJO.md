# H07/W1-A1：真实口上分派与输出来源

关联 #67；基于已验收的 #62 `9f178e3d93a2b387301c001b7d48ae76a0bb802c`。
产品要求以 [#44](https://github.com/Derstedt/EraTW-Next/pull/44) 为准。
这是历史 A（4.910 / CH2024.01）的首片和原创对照，不是目标 B、全量 H07、
公共 Schema、完整演出侧车格式或 AI 授权系统。原 VM 仍是唯一规则与数值权威。

## 开启与回退

沿用 [H04 的启动参数](H04_NATIVE_REGION.md)，在经过审核的原字节绑定配置内增加
`"Kojo": { "Annotations": [] }`。省略 Kojo 则不启用口上跟踪；无需 API 或云模型。
Files 必须包含实际调用文件的完整 ERB 相对路径与 SHA256，不凭同名函数授权。
原文件改变后停止并重新装载，不热换已载脚本。K01 读源仍会检查实际字节。

注解仅能声明经过人工/作者审核、绑定到精确文件/函数/语句的事实：
`Disposition` 是 unknown / original / intentional-silence / explicit-refusal / supplementable；
`Voice` 是 unknown / narrator / character，最后一种才允许 `CharacterNumber`。
这不是模型自行给输出加许可的入口。无注解时发言者与叙事意图保持 unknown。
非法注解使 Kojo.Status=unavailable，H04 和原游戏仍可运行；原始 Files 失配沿用 H04 回退。
本片不靠全局 TARGET 推定发言者，不按输出字数或是否打印推定“缺稿”。

## 数据所在位置

不增加另一套事件引擎。现有 NativeEvent / PresentationJournal / native_history 保持会话和序号；
原文仍是 append，清屏/清行仍是 clear/remove，原请求和选项仍是 state.State。
新增 kind=kojo 只承载诊断轨迹，现有 PresentationCursor 在检查序号后跳过这个已知类型，
raw history 则保留全部记录。必须同时接入配套游标；旧独立二进制不承诺理解新类型。
其他未知类型、缺失 kojo 元数据和序号断档仍报错。dot 的显示 ApplyEvent、视觉与布局没有改动。

| 字段 | 证据和消费规则 |
| --- | --- |
| NativeFrame.Kojo | 当前可选采集状态和 Epoch；不是完整剧情，不代替历史 |
| NativeEvent.Kojo | enter / return / control / display / wait / settlement / reset 的实际观察 |
| Epoch / RootId / CallId / ParentCallId | 会话内实际调用关联。新局/载入失效，不作跨存档或跨作者记忆身份 |
| CommandRequestId | 对应 H04 的未完成原生行动；自然独立事件可为 null，不借上次已结算命令 |
| Source | 文件、实际函数、声明行、语句行、已绑定原字节 revision；unknown revision 不能精确挂侧车 |
| Author | 实际作者选择函数及其返回、已赋值 RESULTS 后缀和显示名；不是目录猜测、人类实名认证或许可证 |
| Route | 绑定版本下实际命中的 author-specific / author-generic / native-generic；未证实为 unknown |
| Disposition | 仅精确审核注解的意图；无输出不自动成为 intentional-silence 或 supplementable |
| Target | 原 VM 当时交互目标槽位；与 Voice 独立，多角色转调中允许临时改变 |
| Voice | 明确声明的说话者/旁白及证据；CharacterNumber 是角色 NO，不是所有克隆实例的唯一 ID |
| Instruction / Selected | 原解释器已经处理后的控制指令和实际程序计数位置；不重新计算条件，也不伪造未执行分支 |
| KojoSpans | 原生 append 文本的 UTF-16 起点、长度、原片段偏移与上下文；不是源码字节或 Python 字符序号 |
| Line | 原生物理行号、逻辑行/行尾标志；换行排版不是可靠的剧情段落或发言者边界 |

实际作者选择与实际函数入口须一起看：返回某个后缀不等于专属口上一定存在。
动态 TRYCCALL 的实际调用、通用回退和没有明确意图的返回分别保留。嵌套
KOJO_MESSAGE_SEND 清空上层作者/Route，不能把外层作者当成内层未知事件作者。
隐式函数返回使用本函数的声明来源，不错标为下一函数。return 永远不是结算。

## 输出、菜单与段落

来源在原生接受字符串写入缓冲时捕获，而不是刷新整行时猜测。一次 append 可能混合
多个 PRINT、辅助函数、临时目标和说话者；必须按 KojoSpans 分段。中文、emoji、
跨行切片和原生补写前缀保留 FragmentId / OriginOffset；同片段再次出现在重绘行中
不等于又说了一次。按日志顺序先应用 remove/clear，再显示原文，不能只看最终屏幕。

明确 Voice=character 才署名；narrator 不显示为目标角色；unknown 保留原文、不补署名。
系统/菜单输出没有被一律标为对白。用实际 state 的 Choices 和 InputType 确认菜单与等待，
无可靠语义的输出继续 unknown/兼容显示，不按文本关键词猜“拒绝”。
本片不生成虚构段落 ID：物理行、原生 clear/remove、调用边界和真实 wait 是可用依据。

COM300 可先返回，再在 EVENTCOMEND 输出口上并扣费。CommandRequestId 关联 H04.Action；
After 是返回瞬间，FollowingTrainWait / FollowingRequestId 才提供之后真实训练等待的事实。
剧情子选择、WAIT、queued、handled 都不等于完整结算。只有原生输入路径能够提交行动；
样本中的旧 SessionId/RequestId/DecisionId 一律不可重放。

## K01 精确定位

既有内容服务新增只读 `locate_native_source`：
`path, revision, function, definition_line, line`。
返回 Catalog fingerprint / entry id、编码、出现序号、声明范围与语句范围，单位明确为 byte。
使用 Source 对应的值；不要拿 KojoSpans.Start 去编辑 ERB。同名不同作者、重复定义、
声明之外的语句、旧 revision 都不能按相似度就近匹配；失配保留 unknown 并重新索引。

本轮修正原生已支持的 `@FUNCTION, ARG` 声明分隔符。旧 K01 索引应重建，
不能因内容 fingerprint 未变就假定索引器版本相同。写回仍走原作者服务，
保留编码、BOM、换行、原字节范围、备份和审批，没有执行任意 ERB 的新入口。

## 最短复验与生产者样本

沿既有固定 .NET / Godot Mono 工具链：
```text
python tools/compose_gemuera.py .local/gemuera
python tools/compose_gemuera.py .local/gemuera
dotnet build .local/gemuera/gemuera-c#.csproj -c Debug
python tools/ci/native.py .local/gemuera
python tools/ci/region_projection.py .local/gemuera
python tools/ci/kojo_trace.py .local/gemuera
```

最后一条使用仓库原创 KOJO.ERB 和已有 H04 夹具，不是私有游戏脚本：
地图/途中/到达/目标/存读档/原生训练循环 → 七种作者和条件路径 → 真实延后扣费。
它开关采集各运行一次，逐项核对原文、随机流、判定副作用计数、世界观察和最终消耗，
并验证坏注解重启后原游戏仍可玩。成功记录 ERATW_KOJO:PASS 内的
`enabled.sample.records` 和 `enabled.sample.frame` 是完整原创生产者样本，不是手填 DTO。
CI 的 `h07-original-<run>` artifact 保存这份完整报告；本轮下载包也带同一路径样本。
日志含非对白、混合发言、旁白、未知、清行、选择和实际结算；其他六模式保留在 results。
完整调用轨迹可重跑取得，CI 不携带任何私有 A 材料。

## dot 组合与安全边界

#64 `94c449b703c89b3b915522c1bfe12b320c5de017` 已含 #62。
独立副本仅叠加 `#62..H07` 增量；不要再应用 #62，不覆盖 NextWorkbench 的视觉文件。
组合器同时保留 NextOrigin 和 dot 的 NextFragmentGroup。共享游标/模型/组合器须配套。
组合后的旧 W1 工作台流程与上述 H07 开关对照均需实际跑过，不能拿两支单独绿灯代替。

原生详细轨迹属于本机开发/QA 证据，可能含自然执行的后台角色调用，不能整包直接
发送模型、当成玩家可见知识或角色记忆。A01 后续需按可见性、作者、事件和存档分支
选取获准片段。H07 本身不发送网络请求、不授予行动或补写权限、不实现共享费用预算。
详细追踪并非零成本：真实 A 单次 COM300 的诊断 JSON 达数 MB，尚未证明发行性能预算。
回退可去掉 Kojo 配置并重新启动；完整原文与无 API 原生玩法继续保留。
