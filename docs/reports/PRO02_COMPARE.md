# PRO02 / 02-H06：W1 离线比较器实验交接

结论：随仓 H04 原创快照自对照及关键变异已实际通过；交付仅限离线比较器，**H06 仍为 Partial**。没有运行可信旧端、Skia、目标 B 或 H05 跨端存档。没有执行上传 EXE、修改生产者或使用私人游戏材料。

## 基准、范围与审批

- 代码：#137 `7d5ed067f6b590c5b9757f23d3bfe88395bb96f6`，tree `9c6ca5a91811881b8592a07f337518c3d3333e48`；计划：#44 `2fd7c48224f350a7aefc2094c008f9fcacfb73e3`。
- 源码来自固定 head 的 Review source evidence run `49103634414` / artifact `16671603770`。外层 ZIP SHA256：`2a1ba4866feebfb8b4dd1ee9d14b7adcc94fe0935c7b70eaeaeeb939dd594812`。CI checkout `e6d9b77c7b63f128c004470f24ab853f61a1e4d8` 与 head 同树；完整 292 文件的本地 write-tree 已核对。用 GitHub 原始提交元数据重建并匹配上述 head 对象，祖先历史保持 shallow，不冒充完整 clone。
- 独立分支 `qa/pro02-compare`。只新增 `tools/compat/w1_compare.py`、`tests/test_w1_compare.py`、本文；零新依赖。不改 VM、01 驱动、公共协议、UI、装配器、根配置、CI 或他人分支。
- 已核对 AGENTS、SOP、四项适用 skills、#62/#78 最新评论、H04/H07 指南及真实生产者，搜索同编号、路径和分支未发现重复比较器。共享 DRI 仍有其他工作，未新增认领或改动其他 Issue 状态。
- 短 Plan 已留在 [#62 的实验提案](https://github.com/Derstedt/EraTW-Next/pull/62#issuecomment-7672635189)。当前只做获准的原创隔离实验；R2 正式确认、DRI 配额、下游接收和独立人审**未取得**。Draft 仅保存实验交接，不代表批准、可合并或完整 H06。目标 base 是任务指定的 #137 分支，发布前必须仍为精确基准；漂移则交增量，不向 main 提交整条堆叠链。

## 实际输入与证据缺口

读取现有 `docs/reports/h04-original-samples.json`，原件不变。顶层沿用 `scope`、`base_commit`、`producer`、`examples`；四个命名检查点为 `map`、`journey`、`settled`、`restored`。每个例子可以直接是快照，也可以是现有 `NativeClient.observe()` 的 `{"ok": true, "frame": ...}` 包装；仅在比较进程内解包，没有新增录制格式或 VM 钩子。

**这些不是完整时间线。** 随仓 restored 的 RequestId=24、位置 Area=0；settled 的 RequestId=31、位置 Area=1。map 内还保留上次被打断移动的观察，不能把字典顺序、残留 Movement 或统一加减时间当作一次连续运行。工具按固定检查点次序报告首个差异，不宣称它是完整游戏日志中最早的事件。

现有事实及边界：

| 现有证据 | 本片怎么处理 | 不能由候选自证的缺项 |
| --- | --- | --- |
| Region 的 Current、Movement、Action、People、Candidates、Gates、Presentation、Tiles | 保留有意义的顺序、可见集合、角色槽位和 NO、字段索引/单位/来源、实际门禁结果 | 可信旧端独立取得的同义字段、索引映射、单位和原观察方法 |
| journey.Movement.Progress=in-progress，After=null | 中途不是到达；改成 arrived 定位为明确差异 | 全部子等待、取消/改道及连续输入序列 |
| settled.Action.After.Spirit=78；FollowingTrainWait.Spirit=76；FollowingRequestId=31 | 两个时点分别比较；最终等待不能回填 After | 旧端真正 Train_WaitInput 的采样证明，不是 UI 等待或函数返回 |
| People.Fields 中 BASE 与 CFLAG 的已观察数值 | 缺值、Unknown、单位/来源缺失不能补零；保留持有人索引 | 库存/余额、完整有向关系、日程、存档身份和未显示状态 |
| RegionSource 的相对 File、SHA256、Line、Function | 版本指纹必须兼容；同文件混合指纹拒绝 | 全部游戏/引擎/配置/补丁组合身份及其可信性 |
| 历史 base_commit=`28f6674c299e01d059f7d74142f9dc0dbfa079d8` | 两边须声明相同基线；这只是原报告的生产者祖先标记 | **不是目标 B、游戏包或旧端引擎锁定单**，不能拿相同字符串替代真实组合核验 |

随仓快照没有原提交输入、完整有序日志、FunctionName/InputType 等完整等待字段、H07 作者/发言证据或随机策略。报告总是列明未覆盖范围，`0` 仅为本子集一致。完整 NativeFrame 若提供 `InputType/EngineState/FunctionName/TimeoutMs/Ended/Error`，六项须齐全且两边覆盖一致，等待种类与函数等会参与比较；不会把缺失的一侧补成另一侧。测试里的补充等待字段是**原创合成反例**，不是新取得的 VM/旧端证据。

当前 `tools/ci/region_projection.py` 返回的完整运行报告本身未携带随仓文件的所有顶层标记，直接缺字段输入会返回 2。采集者须以自己独立核验的已有版本元数据完成离线准备，不能机械套用随仓 base_commit。工具不替采集者补这些值，也不要求修改生产者。

## 判定与保护

`0`：声明的 H04 快照子集一致；不是游戏兼容通过。`1`：同范围内观察值有确定差异；不自动归因为引擎缺陷。`2`：缺证据、输入错误、源/配置基准不兼容、路线/命令或起始状态不同。

比较前检查完整键、类型、可见身份、源指纹和最终等待关联。角色用实际 roster 中的 `Id -> (Index, Number)` 映射；同名或相同 NO 不合并。会话和请求只保留相等/关联结构与先后有效性，不比较绝对号；Revision/DecisionId 和候选 Id 不作游戏差异，ChoiceIndex、原 Value、顺序及同值重复项保留。字段集合按变量和索引排序，人物/菜单/输出行/门禁顺序不排序。未知额外 Region 字段拒绝，不静默丢弃新增语义。

基准不同返回 2；两个同样缺字段的输入也返回 2。途中标签错误即便同时没有 After，也能先报告标签差异 1；两份同样声称完成但缺返回观察的记录不能绿。settled 必须同时有 After、FollowingTrainWait 及配对请求。请求同一性只能验证报告内部关联，不能证明采集者没有伪造数据。

随机不变量仅归一化**身份随机**：跨运行 GUID/序号数值不同，但人物槽位+NO、请求关联、阶段、路线、顺序和观察值应保持；不删去任意字符串中的数字或 GUID，不把状态差值当随机噪声。游戏随机没有受信策略证据，本片不提供通用忽略列表；随机台词/分支变化仍保留差异，由采集者先判明是否同条件可比，不能把这种差异直接称兼容缺陷。未知随机机制下的完整 H06 不获通过。

诊断只输出程序定义的阶段/字段路径、数字/布尔/少量固定枚举；其他字符串输出长度与摘要，容器输出类型/长度。不会打印原文、绝对路径、端点、异常原始消息或任意未知字段名；无“显示私有原文”开关。摘要不是匿名化许可，低熵内容可能被猜测，私有报告仍只能本地保管。JSON 重复键、非有限数、坏编码、深度错误、空输入或超过 8 MiB 拒绝；8 MiB 仅是本离线工具的单文件限制，不是游戏运行上限。

## 复验及实际结果

Python 3.11+ 标准库即可，无 Godot/.NET/网络/API key 前置。以下在精确基准加本片的独立工作区运行：

```sh
python tools/compat/w1_compare.py docs/reports/h04-original-samples.json docs/reports/h04-original-samples.json
python -m unittest discover -s tests -p test_w1_compare.py -v
python tools/check_repo.py
python -m unittest discover -s tests -v
```

本地 Linux / Python 3.13.5 实跑：自对照退出 0；专项 6 个分组方法全部通过、退出 0；完整 248 项，246 通过、2 原有跳过、退出 0。原基线完整 242 项同样只有这 2 个跳过：Windows sharing-mode regression，以及需显式 `ERATW_LARGE_EXPORT=1` 的 >4 GiB ZIP64 检查。未增加、扩大或放宽任何旧跳过/断言；未以 Linux 结果冒充 Windows 或原生运行。

| 原创离线检查 | 实际退出码 | 首个分歧/观测 |
| --- | --- | --- |
| 随仓原样自对照 | 0 | declared-snapshot-subset-equal |
| 途中 Progress 改为 arrived | 1 | `$.examples.journey.Region.Movement.Progress`：in-progress → arrived |
| FollowingTrainWait 替换为 After | 1 | `$.examples.settled.Region.Action.FollowingTrainWait.Spirit`：76 → 78 |
| 删除 FollowingTrainWait | 2 | 同阶段缺字段，不补零 |
| 改变 base_commit | 2 | `$.base_commit` 不兼容 |
| 空对象 | 2 | 缺 scope |

测试还复用同一组参数检查角色身份、可见顺序、重复候选、恢复后的未来残留、缺值/坏类型、源失配、GUID/请求偏移、Windows 分隔符及原件字节不变。CLI 在含中文和空格的临时目录实际执行，异常和私有文本诊断未泄漏原串。初次反例发现的配置错误定位、不完整返回误分类和双边缺返回误绿已修复并复跑；一条新测试误把原值 not-evaluated 当变异，核对样本后改为真正不同的 advertised，未改原断言标准。

远端精确 head、tree、最终管理检查计数及 CI 结果在本片 Draft 的交接评论记录；没有结果的检查不得借父提交绿灯。此文不嵌自己的提交 SHA 以免自引用改变提交。

## Snow：旧端采集清单（一页）

1. **同一起点与版本。** 仅在获准的独立副本，记录旧端引擎/运行库、游戏与补丁/配置/作者组合的完整指纹、语言和索引字典；旧端与候选各自真实运行、AI 关闭。首轮从标题新开完成初始化；读档路线另记。不得从候选结果制作“旧端期望”，不得把历史 A 或随仓原创当 B。
2. **同一路线与实际输入。** 记录原菜单提交值、输入类型、同值按钮的实际来源、提交前等待及目标、原生拒绝/途中回应、选择命令和作者。只比较相同路线/动作/角色；看不到的选项记不可见，不注入变量，不重放过期 RequestId，不重算有副作用门禁。
3. **分开采样时点。** 提交前；移动中途的真实等待；返回时 After；首次真实 Train_WaitInput 的 FollowingTrainWait；合法保存前；同端重启/冷启动载入后的同类等待。分别绑定前后关联和等待来源，不用绝对帧号对齐。完整旧端等待历史缺失就保留 blocked，不能由本工具补出。
4. **最小字段及单位。** 地点 Area+Room、Day/Time 及单位；MASTER/目标/可见人物槽位+NO；行为/目的地/原返回值/阶段；Energy、Spirit 的两个结算时点；可见字段的变量、索引、持有人、单位、已知/未知、版本绑定来源；有序菜单、原值、可见性、原输出相对顺序。H06 全范围还须独立补库存持有人/数量、余额、方向性关系、H07 分派及 H05 保存点身份；本片没有实现这些消费者。
5. **时间与随机。** 游戏时间与墙钟分开，不以 sleep、帧数或超时猜结算。记录原生计时输入和随机来源；能合法复现相同 RNG 条件就照同输入复跑，不能则先明确不变量（身份关联、可见集合、顺序约束、允许结果集合/资源约束）并经负责人确认。未知分支不是预期零差；当前比较器不接受任意“忽略字段”来洗绿。
6. **脱敏与交接。** 原件/原始日志/存档/字体/端点/用户名路径仅留获准本地；提交公共 CI 只用原创中性样例或已审查摘要。相对源路径和版本指纹保留，敏感文本/标识一致映射且保留对应关系；不要删掉角色差异或把空值改零。发送本工具摘要、精确命令/退出码、基准和缺项清单；得到的 0 仍只覆盖声明快照，不是 H05/H06 销项。

接收人：Snow 本地兼容验证；01 仅可参考字段/单位与采样缺口，不依赖其交付。维护者先确认实验 Plan、基准接入及人工审查，再决定是否接收；不自动认领后续 H06/H08。

回滚：只撤本片新增的三个文件或 revert 本片独立提交；没有启动钩子、常驻进程、数据迁移、存档写入或包安装。保持既有 #137 和原始样本不动。增量补丁应先 `git apply --check`，只在精确基准的独立分支应用；任何写集冲突停止，不覆盖其他会话成果。
