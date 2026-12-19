# 07-B06：三份拟冻结契约的评审与可复验交付

关联 [Issue #2](https://github.com/Derstedt/EraTW-Next/issues/2)，不关闭或接管它。
本片交付现有生产者/消费者映射、六份原创待审 JSON、至多五项裁决问题以及验证入口。
**没有冻结公共 v1，没有新增 Schema、安装器、协议服务或演出执行器。**

原任务只要求仓库外只读材料；用户随后明确要求补齐运行前置并实际提交 PR。
本次仅新增 `docs/reports/pro07-b06/`，按 R0 文档/原创样例交付为一个 Draft PR；
公共 API、存档、许可或运行时的 R2 决策仍需另行批准。未改协调人、Issue 状态、
其他开发者分支、运行时、NextWorkbench、作者服务、CI、依赖或根配置。
范围已登记在 [#2 的交付说明](https://github.com/Derstedt/EraTW-Next/issues/2#issuecomment-7672680262)。
这不是新增一个并行实现认领；模型自审不等于独立人类审批。

## 1. 基准、来源与查重

| 用途 | 固定提交 |
| --- | --- |
| 主代码 #137 / PR base `feat/nova-w1-empty-route-panel` | `7d5ed067f6b590c5b9757f23d3bfe88395bb96f6` |
| #137 对应 tree | `9c6ca5a91811881b8592a07f337518c3d3333e48` |
| 计划 #44 | `2fd7c48224f350a7aefc2094c008f9fcacfb73e3` |
| #41 资源实验，独立读取 | `c89356f7c10767bd288f9ec569cfcd4fe265c117` |
| #101 PR head；消费代码在 #137 再读 | `a37dfd6bde4c968e713de23c7951bde0bb896a53` |
| #140 已审的后继差异，不并入主基准 | `652834e4e279735bc558ce3b24f5bd535b47f306` |
| 上轮 main 元数据盘点，不作实现基准 | `f377029cd6e030c7bdc7c7cf8d8dec8b1215a489` |

[SOURCES.tsv](SOURCES.tsv) 保留上一轮 38 个固定 file@commit 坐标、35 条不同路径及阅读范围。
下文 Sxx 引用这些坐标；符号优先于行号。不是完整仓库审计。
本次补读并复用 #137 的 `tests/test_ai_execution.py`、`tests/test_ai_hybrid.py` 原创夹具。

2026-12-13 续作查询时，#137 head 仍为上述 SHA；没有命中 pro07 分支或同片 PR，
#2 正文及两个已有评论仍未宣布公共 Schema 冻结。新增本片登记评论后不修改原讨论。
固定 #137 完整源码没有 `schemas/`，不能据此推论所有未发布分支都不存在。
#140 此时已有更晚候选；本报告的实现结论仍仅绑定表中已审 SHA，不把移动 head 的 CI
或作者陈述当成本轮测试，不倒填为 #137 能力。未检查他人本地未提交工作。

本次从 #137 的 Review source evidence run `49103634414` 取得 artifact `16671603770`：
外层 ZIP SHA256 `2a1ba4866feebfb8b4dd1ee9d14b7adcc94fe0935c7b70eaeaeeb939dd594812`。
该产物标的是 PR merge commit `e6d9b77c7b63f128c004470f24ab853f61a1e4d8`，
不是 head；已核对二者 tree 相同，并按 ZIP 内 Git 文件模式重新建索引，
本地 `git write-tree` 也得到上述 `9c6ca5...`。因此测试源码与固定 #137 同树。
本地仅创建隔离验证副本；没有以 main 重建或整支搬入 #41/#140。
两个用户游戏压缩包未读取，上传 EXE 未运行；本片不含私人语料、素材、字体、存档或端点。

## 2. host-events：字段相似不等于语义相同

| 生产者 → 消费者；文件/符号 | 实际语义 | 草案差异、缺值降级与破坏性影响 |
| --- | --- | --- |
| `NextBridge.Record/Publish` → `NativeEvent` → `PresentationCursor.TryTake`（S14/S17/S21） | SessionId + Sequence 保序；state 的 Lines 故意为空，屏幕变更另发；Cursor 检查连续序号，并分流已知 kojo | 不是 v0 的 protocol/sessionId/seq/type/payload。空 Lines 不是清屏，Revision 不是 Sequence；新增 Kind 与可忽略属性必须分开裁决 |
| `NextBridge.InputCompleted/Publish`、`NativeControl.DispatchAsync` → observe/history/input/choose（S14/S17/S18/S22） | queued=入队，handled=处理器返回，next-wait 可以是中间等待；Receipt.After 是后续 World 捕获 | 缺回执不得自动重试；缺输入权限不默认允许。原生 long RequestId、CLR Guid RequestId 和逻辑 optionId 不能仅改大小写互通 |
| `NativeRegion.Capture` → `RegionAction` → `NextWorkbench.ReviewAvailable`、`capture_execution`（S15/S19/S30/S33） | After 为函数返回瞬间；FollowingTrainWait 为该动作后首次训练等待，并关联 FollowingRequestId | 无后者不宣布最终扣费。无 profile 为 null，配置失败为 unavailable，缺值为 Unknown/null，不补零；重复 native Value 不能折叠成唯一行动 |
| `NativeKojo.Enter/Returned/AfterInstruction/OutputContext/Boundary` → `KojoTrace/KojoSpan` → `capture_execution`（S16/S20/S33） | 观察实际调用、控制目的地、输出来源、返回与结算；不重算条件/RNG | Target 不等于 speaker；UTF-16 span 不等于源码字节偏移；无 revision/执行证据则未知，词法路径不能顶替 |
| `NativeControl.DispatchAsync` → `player_offline_once._read`、`execution._window`（S18/S31/S33） | 私有传输 `eratw-native-local/1-experimental`；日志分页、会话和序号须完整 | 这个 1 不是 public v1；ok=true 不代表业务结算。断页/跨会话不能拼成执行证据；公开外露路径、错误及权限另需裁决 |
| `packages/runtime/Contracts.cs::Frame/Output/Prompt/InputSubmission/InputRules`（S34） | 既有 CLR 草案；Choice.Id 映射 EngineValue；RequestId 为 Guid | 不是新公共协议。SceneOutput 类型存在不证明原生侧车闭环；不能借合成驱动代替原生权威 |
| #140 `NativeKojo.ContentEpoch` → `NextBridge.Publish` → `ObserveBackdrop/BackdropMatchesLatest`（S35–S38） | 同进程 LOAD 可能不换 SessionId；详细 Kojo 关闭时仍维护显示代次；默认零省略 | 后继私有元数据，不是存档分支或输入许可。缺失/零不学习预测，但可按需显示；不得默认补 1 或伪造 Kojo 跟踪 |

#2 点名的公共事件需要逐项映射，不宜将内部帧整体改名：

| #2 事件 | 现有材料 | 仍需批准的公共定义 |
| --- | --- | --- |
| HostEventEnvelope | NativeEvent / CLR Frame | 封装、版本协商、顺序、必需/可忽略事件 |
| WorldStateUpdated | World、Region、Available/Unknown | 投影范围、单位、采样时刻及缺值；不是存档 |
| KojoScopeChanged | enter/control/return/reset/settlement | scope 生存期与组合；执行证据不同于词法线索 |
| DialogueOutput | append、KojoSpans、Voice/Disposition | 菜单/对白边界、UTF-16/字节单位、重绘去重、未知说话者 |
| ChoiceSetPresented | Choices、Candidates、Prompt.Choices | UI ID/原生值/重复项映射；目的地不是输入凭证 |
| InputRequested | SessionId/RequestId/Revision/DecisionId/InputControl | 权限、类型、一次性消费和受约束 rebind；旧输入继续失效 |
| SceneCueTriggered | SceneOutput、#41 资源包、专用背景映射 | 尚未证实三者组成公共、源码锚定的 cue 链 |
| FallbackModeSwitched | RequiresLegacy、unavailable、默认背景 | 当前状态不等于切换事件；范围和输入归属不得由 UI 猜 |

host 正例以原创数字表达 Before.Spirit=20、After.Spirit=20、FollowingTrainWait.Spirit=17。
只能描述绑定区间净变化 -3，不能由返回值 0 判成功，也不能由 UI 再扣一次。
反例保留 handled/next-wait/After，去掉后续训练等待，最终代价应保持未知。
六份摘录本身不喂给完整原生端点；`exercise.py` 另复用既有完整模拟日志，
实际调用 `capture_execution`，证明缺后续训练等待会得到 `unsettled`。

## 3. mod-manifest：实际导出不等于激活

| 生产者 → 消费者；坐标 | 实际语义 | 差异、降级与破坏性影响 |
| --- | --- | --- |
| `authoring.__main__.dispatch(operation="export")` → `Workspace.export`（S25/S26） | 人工/工具共用 CLI 和服务；输入 files/output/author/license/baseline | CLI 请求不是 manifest，output 本地路径不应泄漏到公开清单；ok 只说明命令成功 |
| `Workspace.export` → ZIP `manifest.json`（S25） | `eratw-next-authoring-draft`，author/license/baseline/files；files 是相对路径到原字节 SHA256 的映射 | baseline/license 只要求非空，不解析目标组合或权利；没表达依赖、冲突、能力或存档兼容，不能补成“无依赖/已授权” |
| `Workspace.path/export` → `WorkspaceTests.test_export_*`（S25/S27） | 路径和大小写碰撞检查，按字节流核验摘要，新目标 no-clobber，ZIP 读回 | 摘要不是规范化文字 hash。变成数组或无修订路径表是破坏性变化；测试读回消费者不是玩家安装器 |
| CREATION 的内容组合/激活要求（S11） | 基准与前像先匹配，依赖/冲突/授权分别审查，不覆盖运行中的内容 | 所审链路没有正式 public mod-manifest 激活消费者；未知必须待审，不能在本片造一个安装器填空 |

续作已实际用 `Workspace.export` 导出两份原创清单并读回：`review-only-B` 与
`review-only-A` 均成功。这正好证明 exporter 不会替当前目标做激活判断。
错误 revision 得 `conflict` 且不发布；已有目标得 `exists` 且字节不变。
当前稿只要求错基准“不得激活”，**没有声称现有安装器已拒绝该包**。
真正激活闸门和中断回退属于 K06，不接管 04-K06。

M+ 仅在“虚构目标 review-only-B + 字节清单”维度为正例，允许继续审阅，不授权安装。
两份的 `license=NOASSERTION` 明确保留权利未知；不是许可证批准。
#2 拟给规范的 MIT OR CC0-1.0 不自动覆盖游戏脚本、字体、美术或作品包。

## 4. cinematic-sidecar：资源、字面文字与演出权限分开

| 生产者 → 消费者；坐标 | 实际语义 | 差异、缺值降级与破坏性影响 |
| --- | --- | --- |
| `NativeKojo.AfterInstruction/OutputContext` → `capture_execution`（S20/S33） | 实际分支、源码 revision、定义/语句来源及完整调用/返回/结算窗口 | 不是词法 IF 图；缺历史/来源不能靠重跑条件补齐 |
| `Workspace.index`、`SourceDocument.functions` → 作者导航/既有索引测试（S25/S27） | lexical-only，保留重复函数 occurrence 和字节范围 | 不是 VM 已执行分支；词法 occurrence 也未获准成为公共 occurrenceIndex |
| #41 `sprites.export/compose` → 实验 sprites.json / 导出中的预览（S28/S29） | 全部帧、signed offset、destination_size、origin、时长、依赖与像素摘要 | compose 消费内存映射，不等于公共玩家侧车加载器；不只搬 PNG。保留 redistribution_authorized=false/runtime_validation=not-performed |
| `capture_execution` → `player_offline_once._read` → `read_reviewed_supplement` → `NextWorkbench.ReadOfflineReviewAsync/PumpOfflineReview`（S30–S33） | 确切执行身份、当前 wait、generation 和审核库绑定；只返回字面补充，不替换原文 | 进程 exit 0 可返回 unavailable；UI 还核身份。Python 接收 cues 的结构但不返回执行；不能称已接通 cue |
| #140 `ConfigureBackdrop/ReadBackdropValue/ObserveBackdrop`（S38） | observation/scenes 专用 PNG 映射；当前观察和会话/代次约束 | 不是 #41 完整资源加载器或复合台词锚点；缺图/失配回默认，不猜资源，不改原实现 |

#2 写“四维”，却列出五项：
`functionName + kojoVariant + conditionPathSignature + normalizedTextSha256 + occurrenceIndex`。
需要裁决的不只是数字：function 同名不唯一；variant 不能从 TARGET/显示名猜；
conditionPathSignature 的算法/版本不能以词法条件替代真实执行；
文本规范化、空白/插值/编码规则未冻结；occurrence 的计数域、重绘/重入去重和起点未明确。
原字节 revision、文本 hash、规范化 hash 三者不同；CallId/FragmentId 不是公开稳定 ID。
CREATION 要求来源与原字节版本核验，必须由获批准的上下文承载，不能本片擅自加第六字段。

C+ / C− 都含同文件两处相同的原创“灯还亮着。”；前者假设可信执行/输出源指向一处，
后者只有词法候选，必须保持歧义。正例也只供人工复核，不播放演出。
样例没有定义 normalizedTextSha256 算法；literal_utf8_sha256 只是原文 UTF-8 摘要。
没有运行这些 ERB，未声称它们必然产生示例 PC 值。
续作使用另一份既有完整模拟日志，实际证明同一句失去 KojoSpans 后 coverage 变 unknown；
它不是公共复合锚点或原生执行的验收。

## 5. 六份样例与验证层次

| 样例 | 预期行为 |
| --- | --- |
| [host 正例](samples/host-events.positive.json) | 有后续训练等待证据，可描述该区间净变化 -3 |
| [host 反例](samples/host-events.negative.json) | 有返回但无后续训练等待，不宣布最终扣费，不重发 |
| [mod 正例](samples/mod-manifest.positive.json) | 虚构目标相同、原字节摘要一致；继续审阅，不自动安装 |
| [mod 反例](samples/mod-manifest.negative.json) | 目标仍为 review-only-B，清单为 review-only-A；不授权激活 |
| [sidecar 正例](samples/cinematic-sidecar.positive.json) | 假设有唯一执行/输出来源，供人工确认；仍不播放 |
| [sidecar 反例](samples/cinematic-sidecar.negative.json) | 同文两候选、无执行来源；保留原文与歧义 |

host/sidecar 的 review_only、*_excerpt 是评审容器，不是生产字段或新协议。
mod 沿用真实草稿形状。反例仍是合法 JSON，不能把“可解析”误写成“业务应通过”。
[两个原创字节参考](fixtures/) 不执行；使用 `.erb` 以沿用现有 `-text` 属性，
避免 Windows 自动换行破坏 SHA。没有修改根 `.gitattributes`。

[verify.py](verify.py) 只检查六份 JSON 语法与这些样本的原字节引用，
额外拒绝重复键/NaN；不是 Schema 或业务验证器。
[exercise.py](exercise.py) 只在新临时目录复用真实 Python exporter、catalog、
capture_execution、approval library、HybridRuntime 和补充消费者。
Native Journal 与 GeneratorStub 明确是既有测试替身；不运行 VM、模型或网络。
它实际检查导出、修订拒绝/no-clobber、unsettled、未知来源、
批准后离线字面补充以及 generation 变化时拒绝采用。
不新增另一套业务规则、公共契约或生产消费路径。

## 6. 至多五项维护者裁决

| 优先级/问题 | 建议默认项（非批准） | 旧消费者过渡 | 需要谁确认 |
| --- | --- | --- | --- |
| P0 D1 结算与 LOAD 失效 | queued/handled/return/训练等待/播完分开；SessionId 不承担全部恢复身份；ContentEpoch 限其私有显示范围 | 缺结算/权限为未知/不允许；零代次禁预测但按需可用，不伪造最终状态 | #2、H03/H04/H07、客户端，代次另请 #135/#140 |
| P0 D2 锚点身份与执行证据 | 明确四维/五项；稳定 ID 优先；复合候选核来源版本与真实执行；算法/计数域未批准不自动重绑 | 原文权威，无唯一可信源不挂 cue；不把词法 occurrence 或 FragmentId 偷换成永久 ID | #2、H07/K01、S01、作者代表 |
| P0 D3 草稿到激活的闸门 | 错基准拒绝；未知依赖/权利/兼容保持待审；非空 baseline/license 和 hash 不是授权 | authoring-draft 保持原格式；只读预演不静默升级为已安装可信包 | #2、#1、K06、B02 |
| P1 D4 公共冻结放行条件 | 批准 DTO 映射、方言/版本、缺值、顺序、输入身份、外露边界；真实生产消费联验；规范许可由有权者确认 | 先扩读端再启写端；新增属性与新增 Kind 分开；未知必需项拒绝，旧输入仍无效 | #2、跨端生产/消费负责人、许可确认者 |
| P1 D5 资源/文字/演出权限 | #41 资源、#101 纯文字、专用背景接口保持区别；无锚点/授权/执行器证据不改名 public sidecar | 缺资源回退，未知 cue 不执行；迁移保留帧/原点/offset/目标尺寸/时长 | #2、#41、S01/S02、客户端；分发另请 B02 |

反例分别对应：返回后延后扣费/同会话 LOAD 旧结果；同文多义；
错基准及未知授权；未知必需事件/过期输入；缺图/缺层/过期演出。
本片仅补本表所述证据，不实现或认领这些跨组能力。

## 7. 实跑、复核与边界

精确命令、退出码、环境失败与基线对照见 [VALIDATION.md](VALIDATION.md)。
已运行 Linux Python 全套既有测试、三项既有执行上下文测试、六份样例和真实 Python 服务练习。
没有改旧测试/超时/预期，没有用 PASS 文案遮盖失败。
初始默认解释器有启动钩子异常和一个既有子进程超时；
隔离同版本 Python + 既有锁定 Pillow 后，同一未改基准全套通过，最终树再复验。

设计自审：只读映射不升级成协议；语法与业务层分开；真实服务与模拟输送分开；
错误基准的激活功能缺口必须保留；只使用原创临时数据。
代码自审：临时目录自动清理；预期失败必须真的被观察；不用可被 -O 移除的 assert；
未知失败退出非零；现有导出目标和源码字节不可改变；不外发日志、端点或密钥。

本片没有 Godot/.NET/原生 VM/物理 GPU、Windows 本地、旧端或目标 B 运行证据，
也没有批准后的 public Schema、真实 cue 或安装验收。
本地 Python 服务通过不能替代这些条件；精确远端检查状态另见本 PR，
历史 #137 绿灯不算新提交通过。B06 正式冻结仍未闭合。

## 8. Snow 最短复验与撤出

在本 PR 的独立工作树中，从仓库根使用干净 Python 3.11+：
```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
git rev-parse HEAD
git diff --name-only 7d5ed067f6b590c5b9757f23d3bfe88395bb96f6
python -B docs/reports/pro07-b06/verify.py
python -B docs/reports/pro07-b06/exercise.py
python -B -m unittest discover -s tests -p test_ai_execution.py -v
python -B tools/check_repo.py
python -B -m unittest discover -s tests -v
git diff --check
```
PowerShell 7.4+；旧版需逐条检查 LASTEXITCODE。
diff 只能新增本目录；四个 Python 检查/练习及全套测试成功退出 0。
专项练习末行必须仍标明 native/model are doubles、Schema/VM/cues NOT RUN。
图片回归依赖沿用 `tools/content/requirements-audit.txt`，未新增依赖；
缺 Pillow 时原测试可能明确 skip，不能算作已验图像。大文件和平台 skip 分列。

交接给 Snow 与 #2 协调维护者，批准、Schema 实施和跨端联验由原负责人决定。
本 PR 不含用户材料，不自动合并，不发布正式版本，不关闭 #2。
撤出只需不采用本 PR 或移除本目录的新增文件；没有生产状态/原件要恢复。
不要运行 git reset/clean，也不要把六份样例直接送进原生控制端点。
