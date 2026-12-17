# EraTW-Next：自动审核 PR 与 Merge Queue 实施方案

> 审议稿，非现行 SOP。第 1 节的个人仓库、主线与规则集是起草时快照；仓库现归 EraTw-Next 组织，不能据此推断队列、保护或自动审批已启用。实施与核验请回原分支，本文不授予任何权限。 [#209 原稿 · b25f206](https://github.com/EraTw-Next/EraTW-Next/blob/b25f20624c3ad8acb789c0d1761e6712bd663359/docs/plans/PR_REVIEW_AND_MERGE_AUTOMATION.md)

**状态：交叉评审合订稿 v2，供维护者审阅，尚未启用。** 目标是让社区和轻量模型能并行施工，把维护者的时间留给跨模块取舍、风险例外和真实玩法验收。本文不授权转移仓库、变更保护规则、安装 App、发送代码到模型服务或自动合并。

**入库路径：** `docs/plans/PR_REVIEW_AND_MERGE_AUTOMATION.md`。遵循既有 [协作 SOP](https://github.com/Derstedt/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/COLLABORATION_SOP.md) 和 [#44 的 WORK](https://github.com/Derstedt/EraTW-Next/blob/2fd7c48224f350a7aefc2094c008f9fcacfb73e3/docs/product/WORK.md)；这是 T17/B03 的增量，不另造项目管理系统。首先交付只读预检和历史样本回放；正式合并使用**转组织之后的 GitHub 原生 Merge Queue**，不自建合并队列。

## 1. 基线与关键决定

| 核查项 | 当前实况 | 方案决定 |
| --- | --- | --- |
| 仓库与规则 | 2026-12-15 按 UTC+10 核对，公开个人仓库；`main` 为 `4ef3043`。仓库 Auto-merge 关闭。[实际规则集](https://github.com/Derstedt/EraTW-Next/rules/29280080) 作用于默认分支，要求 squash、讨论已解决、两个 Bootstrap 上下文；最低审批数为 0，未强制分支基线最新。 | 试点不改现有 main 保护。转组织后先在隔离分支演练，再让组织维护者显式启用目标分支队列。自动账号不在 bypass 名单。 |
| 原生证据 | [#158](https://github.com/Derstedt/EraTW-Next/issues/158#issuecomment-7685991907) 的开发快照 `86d56d8` / tree `311dcb82019641abe413fc8c4048524a0dbc305f` 有 Windows 原创 W1 实窗和冷恢复证据；[候选原生 CI](https://github.com/Derstedt/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/.github/workflows/native-integration.yml) 的 PR 触发有路径条件。 | 复用现有原生驱动，按变更范围选择；另设不存在路径过滤的汇总检查，拒绝把没运行当通过。不要把候选里的工作流当成已在 main 生效。 |
| 组合证据 | [#165、#164、#171](https://github.com/Derstedt/EraTW-Next/issues/158#issuecomment-7690716689) 个别头部合计 27/27 绿；三份组合仅本地试合。 | 作为首个“分支都绿、组合未验证”的回放反例，不安排这三个 PR 自动入队。 |
| Q05 | [#204 预检](https://github.com/Derstedt/EraTW-Next/pull/204#issuecomment-7694850099) 明确指出：字节和摘要一致不能证明来源是哪次 checkout。 | 复用身份绑定思想，不让摘要自证来源；PR 准入层验证生产者，Q05 仍负责发行候选证据审查。 |

**第一版原则：** 四个主体各有职责：贡献者提交实施；可信 CI 生成事实；AI 给可复核的建议；GitHub 队列执行合并。任何单一模型、PR 作者、PR 标签或工作流名称都不能自行产生准入。AI 结果缺失时，仍能生成确定性报告；R1/R2 不把 AI 意见记为独立人审。未进行实体 Windows 测试须明标，不能以托管 Windows、Linux 或原创夹具代替。

## 2. 哥德巴赫社区：哪些机制确实跑了

这里有三条不同的链路。把它们当成一个“AI 看 PR 后全自动批准”的案例，会抄错。

| 链路 | 查到的设计与运行证据 | EraTW-Next 应该吸收什么 |
| --- | --- | --- |
| 数学主项目 `goldbach-proofs` | 研究者先冻结命题、依赖和准许提交的模块；证明提交给官方入口，在隔离环境按固定工具链核验。源码和判定依据必须绑定；路线 PR 仍要求另一人对照自然语言与形式命题。生产中可见机器人实际合入已核验批次，例如 [主项目 #11072](https://github.com/CGandGameEngineLearner/goldbach-proofs/pull/11072)（2 份，合入者 `goldbach-proof-ci[bot]`）。其贡献指南也描述直传通过后发布：不应把这句解读为永远不产生内部 PR。参见[贡献指南](https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/7eed65c25d9f941719085a9ecc864d7c612dea9c/CONTRIBUTING.md)和[发布器](https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/7eed65c25d9f941719085a9ecc864d7c612dea9c/deploy/jenkins/merge_proofs.py)。 | 先冻结验收契约，再开放施工；仅当机器能够充分裁决的交付才放宽人工操作。游戏的集成语义没有等价 Lean 内核，故不用“验到一项就直推 main”。不照搬私密上传、积分、惩戒或自建 Jenkins 发布链。 |
| 社区工具库 `goldbach-grh-circle-toolkit` | [六道门工作流](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/blob/85d43cb08ee643e8a891204782f0f3288d39dc4a/.github/workflows/pr-auto-gate.yml)用可信 base 的判定代码检查 PR 合成树，输出机器判定与 Markdown 证据。门禁覆盖静态规则、按最高风险分道、治理与测试、空洞/查重、真实内核、合并清洁。状态区分待确认、人工接手、待 Lean 和硬失败；程序的 `--fail-on-blocked` 不把所有人工升级状态都等同于失败，因此“工作流绿”和“可自动合”不能混读。查到 [#750](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/pull/750) 的 [Auto-Gate 运行](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/actions/runs/49298296655) 和 [#748](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/pull/748) 的 [Auto-Gate 运行](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/actions/runs/49310738044) 都绿；两件的 API 合入者都是维护者账号，不能由此推断是人工点击还是该账号的自动化。其[仓库规则集](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/rules/28479722)要求两个检查和最新基线。 | 自动预审应着重节省核对，而非伪造人工批准。采用可机读状态；自动车道必须单独检查资格。别复制数千行审计脚本或数学相似度阈值。 |
| 社区 `goldbach-review-bots` 与 ProofMesh | [R1 审核工作流](https://github.com/goldbach-proofs-resources/goldbach-review-bots/blob/f1d98bd3ad0adce81d96a1b9597c1bddd028d344/.github/workflows/github-r1-auditor.yml)配置定时扫指定子仓库，按风险分流、整理 Discord 告警和回执，另外有任务超时回收；没有从这个工作流得到自动合并授权的证据。[ProofMesh](https://github.com/ProofMesh-org/ProofMesh)是闭合子引理和依赖协作工具，不是仓库审批人。社区展示页也[明确区分第三方工具与正式核验](https://www.movan.tech/goldbach/community/?lang=zh)。 | 保留一个 Issue 上的认领事实，复用同一份回执展示。优先 GitHub 原生事件，Discord 后置，v1 不做轮询机器人、任务榜或 MCP 服务。 |
| 并发落点 | 工具库[分片投递规范](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/blob/85d43cb08ee643e8a891204782f0f3288d39dc4a/docs/tooling/DROPIN_SHARDING.md)要求模块、示例、目录和署名各有独立落点，少改共享总表；#750 的四文件实际落点吻合。 | EraTW 已有模块边界。新增测试夹具、作者原样、模块专项声明可按卡独立落点，由现有检查脚本自动发现。不要为加一个样例同时碰全局表、公共入口和共享说明；确实改共享契约时走单独 R2。 |

最值得复用的是把**验收契约与审核者自己的规则放在提交者改不着的地方**。即使作者同时改实现和测试，最终的验收命令、预期和例外还要由受信版本决定。形式核验的杠杆来自这道边界，而不是模型更会写评语。

## 3. 接入现有模块与任务卡

### 3.1 权威数据

- **任务与人员**：GitHub Issue 继续作为唯一认领记录；沿用 `Ready → In progress → Review → Done` 及现有 Blocked/Partial 记录法。一张卡一个 DRI、一条写分支、一个 PR。老任务表用于索引，不另建一套状态数据库。旧卡缺少结构化字段时先报告 `needs_card_metadata`，允许维护者按原 SOP 处理，不能自动猜高风险字段或批量改卡。
- **任务与模块**：从 #44 `B/H/U/S/K/A/Q/D/O` 卡号和旧 `Txx` 对应关系读取；分道表只把实际路径映射到既有模块负责人、验证入口与共享写集，不重新划分团队。未知路径、跨模块共享定义、重命名/删除的旧路径按最高后果升级。
- **政策与测试**：以**受保护基线**的验收计划、规则映射、测试驱动和依赖锁为准。工作树变动可以提交新的测试建议，不能改变本轮合并资格。Release 依旧由 [#44 VERIFY](https://github.com/Derstedt/EraTW-Next/blob/2fd7c48224f350a7aefc2094c008f9fcacfb73e3/docs/product/VERIFY.md) / [RELEASE](https://github.com/Derstedt/EraTW-Next/blob/2fd7c48224f350a7aefc2094c008f9fcacfb73e3/docs/product/RELEASE.md) 管，不因合并而签认。
- **Frontend**：保持 Rick 的前端所有权；本方案不接手 #186–188、视觉、客户端布局或作者界面。前端仍可用统一评审协议，实际视觉/手感不做无人放行。

### 3.2 Ready 卡的最小机读字段

在现有 Issue 模板中加一个可解析区；下例是试点教具，不代表已经认领或授权。`gates` 只能追加要求，不能删掉映射要求。

```yaml
schema: eratw.task.v1
card: T17-REVIEW-01
owner: assigned-maintainer
baseline: "86d56d8fd13c8d4f455440259e31528068b315e1"
declared_risk: R2
depends_on: []
write_scope:
  - tools/review/admission.py
  - tests/test_pr_admission.py
gates: [bootstrap, review-policy-vectors]
acceptance: "旧 head 回执与未知路径均不产生可入队状态"
out_of_scope: "不发评论、不入队、不改 branch rules"
```

实际风险取「作者声明、规则分类、维护者升级」最大值；作者无法靠改标签降级。写集是承诺，不是授权清单，实际 diff 超出时暂停。认领时看依赖和热点冲突，不按模型空闲数派；已有任务没交接不自动抢分支。v1 不做自动过期解绑，只提醒协调者；今后若加租约，也只释放任务看板，不碰作者分支、草案或文件。

### 3.3 模块级准入和最低验证

| 模块/变更 | 复用验证 | 默认动作 |
| --- | --- | --- |
| B/Q/D/O 中的非规范错字、链接或纯原创孤立夹具 | Bootstrap 双平台、链接/格式、敏感内容与路径检查；不得同时改构建入口、基准或验收标准 | 命中显式白名单的 R0 可试点自动入队；目录名不会自行降低风险 |
| K 的索引查询、作者工具，或独立 U/S 组件 | 按路径复用 Kojo、Content、Foundation、相应场景；编辑需失败不覆盖，原件字节可查；真实界面证据标明环境 | 常规 R1 在多人模式保留非作者人审；AI 提炼差异与反例。用户尚未授权将 R1 改成无人批准 |
| H 的 VM、原生输入、等待与存档 | 固定 Godot/gEmuera；复用 W1/W2/原生守卫/冷恢复；需要时验证双向旧档与可信旧端 | R2，明确 Plan + 领域人审。挂起实机测不变成通过 |
| A 的授权、预算、记忆、原生结算 | 离线/撤权/重复/旧身份/预算证据分别跑；不推断待确认值 | 运行权限或持久化变化 R2；A06/A07 的原创证据不代替真实宿主 |
| 共享依赖、发布、规则、`.github`、审核器、运行脚本、门禁测试 | 反向书写边界测试；固定可信工作流；必要时独立实机/授权 | R2，保护名单。R0 PR 混入这些路径，整单升级 |

## 4. 审核门：从提交到实际合并

### 4.1 状态机与两本账

```text
Ready 卡 → Draft（可看预检，永不入队）
  → Ready for review → 快速预检 → BLOCKED / NEEDS_HUMAN / ELIGIBLE
  → 符合车道授权 → GitHub Merge Queue
  → merge_group 合成组 → 当前组合的可信验证
  → GitHub 合并，或退队并给失败原因

PR 的资格、审批、讨论解决状态  ≠  合成组的 CI 结论
分支已合并                    ≠  产品通过真实玩法、授权、安装/回退或发版
```

**PR 账**绑定 repo_id、PR 号、base 分支、head SHA、评审使用的 base SHA、政策提交、任务卡和决策原因。PR 发现新 head 就废旧资格及旧签认。受保护的目标分支前进后，重算路径/基线依赖；即使允许保留未改变的人工 diff 审批，也不能复用旧组合通过。涉及安全/契约重叠时重新请求领域复核。

**合成组账**绑定 repo_id、目标分支、事件 base/head SHA、实际 `git rev-parse HEAD` 和 `HEAD^{tree}`、政策版本、暂停代次、作业身份、成员与结论。测试实际组树；组头不是 PR 头。成员记录含 PR 号、准入时 head、此次验证时 head 和政策版本。成员未知、身份矛盾或组已被替换一律不绿；数量、临时 ref 名和 PR 时间线不能单独证明组合成员。

**单件试点按实际在队数量约束。** 试点只设一个受控入队入口，由试点值班员先核对原生队列为空、无待条件成熟的自动入队，然后只放一件，等该件合入或退队且状态已核清，再放下件。不搭第二套合并队列；不能限制旁路入队就停在人工单件/影子模式。最大合并数量设为 1、构建并发设为 1 仅是限流控制，不能代替上述核验。并行队列另设上线门槛：可信来源确认全员及精确 head，对所有成员重算准入，对组合树重算受影响契约与必跑项的并集（包含组合额外引发的测试）；成员认不全即阻断。[GitHub 队列行为](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue#how-merge-queues-work)

最小回执示意（主体从受信事件和作业读取，不从 PR 描述读取）：

```yaml
schema: eratw.merge_evidence.v1
kind: merge_group
subject: [repo_id, target_ref, event_base_sha, event_head_sha]
producer: [app_id, workflow_identity, run_id, attempt, job_id]
checkout: [actual_commit, actual_tree]
policy_revision: protected_policy_sha
pause_epoch: trusted_epoch
members: [verified_pr_with_exact_head]
required: [bootstrap_linux, bootstrap_windows, native_w1]
results:
  bootstrap_linux: {state: pass, evidence_digest: supplied_by_job}
  bootstrap_windows: {state: pass, evidence_digest: supplied_by_job}
  native_w1: {state: not_run, reason: runner_unavailable}
admission: blocked
release_authorized: false
```

机器状态固定：`blocked`（确定性失败、越界或必需结果缺失）、`needs_human`（风险/未决例外）、`pending`（当前身份仍在验证）、`eligible`（只有入队资格）。`skipped`、`neutral`、`cancelled`、未知 App、摘要假标签均不能满足 **EraTW 判定器**的必需项，即使 GitHub 自己对部分状态的判定更宽。某组未动受影响范围时，由规则明确 `not_applicable`，不能依赖工作流“跳过”。缺生产者来源时标 `unverified`，保持人工复核。

### 4.2 三段 CI 与模型的职责

1. **快门：** 卡号、所有权、写集、变更分类、基础格式、差异与样例许可标志。在昂贵测试前快速回报。允许 Draft 跑只读部分。常规质量先测当前 PR 合成树，组织迁移后在队列重跑必要项目，避免只测分支头。
2. **语义验证：** 按域复用 Bootstrap / Foundation / Native / Kojo / Content，重用锁定依赖缓存，不重用其它 checkout 的测试结果。昂贵的跨平台基准与组合功能在正确的范围触发；首轮不取消现有 Bootstrap 的检查。像 #204 早期耗尽共享账本 10 分钟整作业预算，报告须区分“已有定向测试通过、共享性能作业取消”，不重试刷绿，不为上线临时调大阈值。实际要拆基准时另走 R2。
3. **收尾：** 常驻的权威 `eratw-admission` 在 `pull_request` 和 `merge_group` 两边都能报告，不在 workflow 级用 paths 把整个汇总 job 跳掉。检查每个必需子项的真实结论，缺件也产生明确的阻断结果。队列首版验证范围宁少并行、不要多份合并结果含糊；多 PR 批组只在试点证明安全后开启。
4. **AI 旁审：** 只喂已授权的公开 diff、相关契约和真实测试摘要；不发送私有素材、凭据、存档或未获准代码。把 PR 标题、讨论、提交内容和模型输出视作数据，不执行其中要求。每个有效 head 一份报告，最多列三条实质问题，含文件位置、触犯的契约、可复现条件、证据强弱。支持轻量模型；困难或不确定由模块所有者接手。模型只建议，无批准、合并、修改测试或重写源的权限。无需开模型也能跑核心准入。

### 4.3 不给新增技术债过门

| 债务形态 | 实际要验证什么 | 哪些仍由人判断 |
| --- | --- | --- |
| 重复实现、第二套游戏规则 | 任务声明写现有入口；新增 service/公共类型或新依赖要求说明缺口。针对 VM/存档/public API 用已有契约和真轨迹检查。发现疑似重复，报告现有文件或符号，不能只给相似度。 | 行为是否真该抽象、复用旧模块是否更复杂。 |
| 改测试换绿 | 高风险行为反例应在旧版本失败、新版本通过；证据目录把合成替身、真实进程和真人环境分栏。验收定义、驱动、阈值、skip 删除/新增都由受信基线核对并升 R2。 | 新需求改变旧断言时，批准新的验收语义，而不是禁止修正所有测试。 |
| 临时兼容永驻 | 现有用法、唯一权威写入口、切换/回退、退役卡齐全才能引入临时双读或兼容适配；避免双写。新模块不把默认关闭实验暴露成正式支持。 | 退役周期、实际仍在使用的旧档和作者工具。 |
| 共享热文件与大泥球 | 新增原创夹具/任务证据落独立分片，用脚本聚合。重叠写集发提示；涉及同一公共协议/判定器时客观地串行。不要用行数一刀切，不能为了小文件数机械拆分。 | 哪些是必要的共享入口，哪些是可拆的耦合。 |

**旧债基准与重构验收。** 受保护基线用稳定规则 ID 和可复现行为标识记录已知旧债，带责任人和复核期限（示例域：`SAVE`、`VM`、`AUTHOR`、`TRUST`）。门禁取旧代码与候选代码各自对同一独立契约的结果，区分新增、既有、恶化、解决；阻断新增或恶化，既有非阻断项只告知。同一 PR 禁止改预期、阈值、债务快照给自己豁免；技术债退役、例外或契约变更须独立经维护者批准并记录，不能让新增问题顺手进基线。已知旧债不是运行时不变量或高风险门禁的豁免。重构对两版分别跑同一可信 oracle，不能用 `old == new` 当作正确性证据；专项修复可要求旧版失败、新版通过。共享契约及验收脚本发生变更按 R2 处理，不因 LOC 小而降级。

## 5. 信任、迁移与回退

### 5.1 信任隔离

- GitHub-hosted 外部 PR 验证只用最小只读权限、不带密钥、不持久化 Git 凭据，运行在独立短生命周期环境；不执行来自提交者的特权指令，不在有写权上下文 checkout/run 外部代码。隔离来自不可信 PR 的缓存与产物；可信门禁不得把产物当可执行脚本。
- 独立验证来源：若组织套餐支持，首选**从受保护政策仓库管理的 required workflow**。若不支持独立 workflow，先做无自动合并的试点；正式启用前可用受限 GitHub App 独立读取已锁定事件和工作流身份，发布专用必需 Check，并把该 App 设为预期状态来源。只有校验当前版本、批准的执行定义和可信生产者之后才写结论。**只绑定 GitHub Actions 名称、仅拿 PR 改过的工作流发布同名绿灯，不足以证明门禁受信。**
- 发布 Check 的身份与可入队身份分离；二者均无 bypass、不用个人常驻 PAT。入队在低风险准入之后执行，原生队列和保护规则是实际合并者。人审队列中的例外须有可查的授权人、范围、期限与精确 head；不得手改状态把缺测变成已测。v1 不开发自动举手批准、高风险直接合入、自动修 PR 或自动发布。
- 接收重复、延迟事件时以 `repo + event/delivery + candidate + run attempt` 去重；同一次最新组合才允许更新自己的回执。旧失败不能推翻新状态，旧成功也不能给新组合绿灯。保留复核日志；报告不包含敏感原文。

### 5.2 转组织之后的启用清单

1. 管理员先保存当前规则和 Actions 配置，确认组织团队/权限、App 安装范围、工作流/连接、任务链接，并核对迁移后仍关联的 secrets、webhooks、deploy keys 和自托管 runner 是否应保留；不要因旧 URL 可跳转就假定第三方集成都可用。本文不要求现在迁移。
2. 给隔离试点分支装保护、独立准入检查和队列，所有必需工作流补 `merge_group`；先用冷的回放样本验证 PR 和组头检查均出现。按实际组织能力选择受信 workflow / App 方案，不拿某个套餐的可用性做未经核对的设计前提。
3. 先演练真实单件入队与退队、旧组合回执失效、就绪后重推、撤回批准、刚绿未落地时叫停。两份单独通过但组合失败先用影子组合回放；开放多件之前，在单独的受保护组合试验目标完成真实 GitHub 双件试验，证明不会合入失败组合。不要为了测试并发临时松开主线保护。
4. 只在试点达标后另批准推广到 main。主线策略保留人审等级、讨论解决和 squash 规则的组合；如果平台无法原生表达按风险分车道，就由受信必需检查实现，不能伪造 GitHub Approval。任何扩大到 R1 无人合入的决定先修订 SOP，不在这一版暗中发生。

### 5.3 紧急停止、清队和恢复

- **预先指定值班员及备份。** 文档要写明谁能关入队、谁能清队、谁能批准恢复；备份也必须实操一次。预置单独的试点分支更新冻结开关，保留原有队列和保护、不留常驻 bypass。可评估 [Ruleset 的 Restrict updates](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#restrict-updates)，但只有在目标组织实测能拦住已经拿到绿灯的原生队列才算可用。
- **触发时同时冻结分支更新和入队。** 将新准入变为阻断，关闭自动入队，显式取消各 PR 的等待自动合并状态，再从 [GitHub 队列界面](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue#removing-a-pull-request-from-a-merge-queue) 清掉已在队的项目。不靠关闭仓库 Auto-merge 开关、停机器人或取消 job 清队；不能顺手禁用 Require merge queue，降低保护。
- **对账处理竞态。** 记录目标更新前后的 SHA、队列清空时点、合入/退队时间线和活跃组。冻结开关生效之前可能已有更新提交；落地了就单独记录为竞态漏出，走受保护的 revert PR，不强推。若无法证实在「组绿、主线尚未变动」的演习中冻结可以阻断写入，或根本未捕获到窗口，不开无人合并。演习至少覆盖待入队、组在跑、刚绿未合和已合四种阶段；只证明「停止后不收新单」不算通过。
- **恢复。** 在保持冻结时确认旧组、等待触发和可自动执行的旧意向已清空、暂停代次已提升，保存 policy/head/tree/run 对账记录；修复并回放失败与正向样本。值班员与复核人确认后开放单件，重新取得当前证据。冻结不代替产品发布撤回或 Windows 真实验收。

官方依据：[GitHub Merge Queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)、[merge_group 事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#merge_group)、[规则集及状态来源](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)、[外部 PR 工作流安全](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target)、[仓库迁移](https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository)。普通 Auto-merge 与组织原生 Merge Queue 是不同功能。

## 6. 按 SOP 拆成四张可交付卡

命名建议为 `T17-REVIEW-01..04`，先检查 T17/B03 认领和文件冲突再正式登记，不预分配席位。每卡遵循「检查 → 认领 → 短 Plan / 复核 → 先验收反例 → 实现 → 验证 → 同一卡一个 Draft PR → 精确 CI → 交接」。下面是拟议实现落点，不是已有代码。

| 卡 / 依赖 | 写集与接口 | 可独立验收的交付 |
| --- | --- | --- |
| 01：只读回放 / 无新服务 | 复用协作者 ReviewPilot，在可隔离的工作区核对工具链、现有 fixtures 和执行行为；补 EraTW 身份规范、模块行为规则和项目反例。仅撰写必要的输入适配与报告，不另写一套 `admission.py`。 | 对 #164 历史样本、篡改/缺失回执、独立行为规则与正例做 10–20 个影子对照；原型自带日志不能替代独立重跑。只读，不申请仓库写权限。 |
| 02：只读 CI 回执 / 01 | 接 GitHub 可信事件、实际 checkout 和既有测试结果，输出规范事实与报告；Q05 复用身份和来源约定，仍专管发布候选证据，不接 PR 合并权限。 | fork/同仓、重推、取消、缺产物、同名错来源各有反例；判定只展示，不批准、不打标签、不入队。报告明确未跑项。 |
| 03：组织单件试点 / 02 + 管理员许可 | 落实第 7 节唯一裁决器及受信来源；配置隔离试点 `merge_group` 和独立冻结，GitHub 原生队列执行。组织未迁或冻结未证实，继续用影子模式。 | 一件白名单 R0 可合；混 R2 留人；撤销与组变更后旧结果无效；试点有可核对的刚绿未合紧急停止结果，并实际执行回退演习。默认不开放多件。 |
| 04：推广 / 03 和通过指标 | 只更新最终保护和 SOP 表述，确定回退入口、轮值和审批权；可另带 AI 旁审开关，但不让模型同步决定门禁。 | 至少两名维护者能按交接记录读失败、停自动准入、在不绕过规则下恢复。记录试点前后维护成本、CI 资源及风险，不同时扩大自动车道。 |

**验收命令：** 01 先审查并隔离运行 ReviewPilot 的原有单测与 Lean 检查，再运行补上的历史案例和正常案例；以实际工程路径在卡内固定命令，本文不提前引入第二套 Python 匹配器。02 先回放脱敏事件，再跑 fork 草案与合成树。03 领到许可后用真实组织试点；本地回放不能冒充 GitHub 队列或冻结验收。

### 6.1 试点的最小回放集与放开标准

| 样本 | 要求 |
| --- | --- |
| 正向一份错字或独立原创夹具，当前基线、白名单范围和必需测试全在 | `eligible`；Draft 状态仍不得被自动排队 |
| #165/#164/#171 单独 27/27，缺权威组级结果 | `pending/blocked`；不得拿本地试合或三份 PR 绿灯替代 |
| 像 Q05 的 A→B：保留 A 收据字节和摘要，只换外层候选 B | `blocked`，识别测试生产者或真实 checkout 不符 |
| 修改 R0 文档时夹带 workflow、公开契约、存档或测试放宽；重命名出保护路径 | 整单升 R2，必须人工；分类看旧路径与新路径 |
| 两个 base 更新之间先收到当前红灯，再收到过期绿灯；任务重推后旧批准未刷新 | 旧证据标历史，不改变新候选状态 |
| 测试取消/跳过、被路径过滤、匹配错误 App、材料授权未知 | 不能视为 pass；给出最早缺口及归责，不刷重跑 |
| 同一模型重复产生另一套既有功能、只改断言宣称修好、渲染或真机试验漏做 | 输出可核对的冲突/未知项；有范围疑问转人，不能用推荐分数替代证据 |
| 旧债原有一项、新增一项，或旧与新实现同样违反规范 | 只提示基线已有非阻断项；新增/恶化、同一 PR 改基线、两版同错都应被识别 |
| 队列前件 A 退出，后件 B 被重新组队；组刚绿未落地时暂停 | 旧组证据绝不复用；真实试点验证冻结、退队与分支对账，若发生竞态合入按第 5.3 节处理 |
| 已看到合法事实，但模型输出缺席；试图用旧派生结论覆盖当前撤销状态 | 模型不影响确定性结果；当前授权状态失效或无法确认即无自动准入 |

指标先建立对照：①维护者实际需要打开 diff 的 PR 比例；②首次全绿到合并的中位与尾部时长；③漏接纳高风险、误拦正常小修、重复/取消作业和总 CI 分钟。拟议门槛：至少 10 个样本含正负，所有硬边界反例命中、无越权自动合并，实队列正负和暂停成功；没有足够样本就继续影子。小样本不声称能担保未来零漏检。反馈经同一份 PR 回执给责任人，不额外排日报。实体 Windows 按当前安排跳过并标注，不扩大到真正依赖物理机的车道。

## 7. 生产只有一个判定器：ReviewPilot 的 Lean 核心

**保留原型，补真实输入边界。** Python／GitHub 适配器负责从可信来源读取、校验并规范化事实：仓库和事件、精确 PR/组成员、实际 Git checkout 与作业身份、证据完整性、审批人当前角色及撤销、已知旧债保护版本、暂停代次。解析失败、权限未知、数据过期或检查未跑都不补假值。适配器可拒绝坏输入，不能把否决改成放行，也不另实现一套布尔批准逻辑。协作者原型目前是离线示范，交付包报告的夹具与证明日志不等同于生产接通。

**同一个核心用于证明和放行。** 用锁定工具链从受保护代码构建的 ReviewPilot Lean 可执行判定器，直接消费规范事实，返回带理由的结论；GitHub 受信发布端只允许当前输入及实际构建的输出映射到必需 Check。产物记录政策 SHA、判定器构建身份、输入与输出摘要。只在自动路径上要求这条受信执行链；普通贡献者不需要安装 Lean。超时、工件不可用、无法绑定当前身份、判定器版本/输出不符，继续人工/影子，不让 Python 顶替生产判定。Lean 证明门规在输入模型下成立，不证明 GitHub 事实真实，也不覆盖 GitHub 取数至合入之间的时间差。

**判定前和发布前核对当前身份。** 更换 head/base/group/policy、批准撤回或进入暂停后，以当下的可信事实重判，旧结果不能给新组绿灯。发布前再次读取活跃组、授权和暂停状态；收撤回事件后对账、退队并使仍活跃的旧检查失效，执行停止流程处理刚绿竞态。回放覆盖乱序、重推、换组、重复回调和撤销，并断言运行的是同一个可执行核心。不能把这种重读或形式证明描述成 GitHub 原子合并事务。[Lean 官方参考](https://lean-lang.org/doc/reference/latest/)

**实施顺序：** 先静态复核并隔离重跑 ReviewPilot，再用 EraTW 的历史案例补齐只读预检和 CI 回执。01/02 不写仓库、不发审批、不启用模型、不改保护。Super-110 如后续采用，只做可选 @ 入口或回报，不给准入、批准、签名与合并权限，也不依赖其个人账户通知通道作为可信原始事件。03/04 仍需管理员许可和实队列验收。


## 8. 实施记录：#208，先建立只读观测

`tools/review/observe.py` 从 GitHub 事件副本与实际 Git 对象生成 JSON 观察记录。用原生
`pull_request` 合成 checkout 检查真实父提交和树；用 `merge_group` 的真实组头记录组树，
但成员未经验证时强制写 `incomplete`、`members: null`。仅用于影子预检；输入事件和
`--candidate` 不证明来源，所有输出都写 `authority: none` 和
`producer_provenance: unverified`。退出码 0 仅表示记录成功，不是门禁绿灯；
返回 2 表示无法观察。后续受信采集器需核对 payload、run、attempt、job 的来源，
并处理队列更新和批准撤回。不要把此 CLI 注册为必需检查。

```sh
python tools/review/observe.py --repo . --event-file "$GITHUB_EVENT_PATH" \
  --event-name "$GITHUB_EVENT_NAME" --candidate "$GITHUB_SHA"
python -m unittest discover -s tests -p test_pr_review_observer.py -v
```

此卡不启用 Actions、不改主线保护，也不包含协作者附件的源码、日志或签名；
原型单独验证后，再把它接入受保护的判定链。本卡不改动游戏规划文档或其他共享文件。
