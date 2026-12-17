# 文档导航

**先判断自己要找的是设计、实现还是验收记录。** [全周期总案](product/README.md)写产品目标；[候选接续手册](product/CANDIDATES.md)说明各开发分支能复用什么；认领、阻塞和交接看 [Issues](https://github.com/EraTw-Next/EraTW-Next/issues)。文档进入主线不表示配套代码已合并。

## 参与与管理

| 要做的事 | 入口 |
| --- | --- |
| 第一次贡献 | [新人入口](ONBOARDING.md) → [模块与依赖](product/WORK.md) → [协作 SOP](COLLABORATION_SOP.md)；按旧 PR 找工作包用 [T01–T23 对照](TASK_CATALOG.md) |
| 划定单次 PR | [实施计划](IMPLEMENTATION_PLAN.md) · [AI 协作指南](AI_WORKFLOW.md) · [维护者手册](MAINTAINER_GUIDE.md) |
| 核对审批与授权 | [上游与授权](UPSTREAM_AND_LICENSING.md) · [第三方声明](../THIRD_PARTY_NOTICES.md) · [自动审核和队列提案](plans/PR_REVIEW_AND_MERGE_AUTOMATION.md)（非生效规则） |
| 选择验收方法 | **[测试治理 v3](TESTING_GOVERNANCE.md)**（日常选择最小验证与批处理）· [证据等级与兼容矩阵](QUALITY_GATES.md) · [验证 V0–V9](product/VERIFY.md) · [发行与维护](product/RELEASE.md) |

## 产品与工程

| 问题 | 现行设计入口 | 边界与追溯 |
| --- | --- | --- |
| 为什么做、分几阶段 | [项目章程](PROJECT_CHARTER.md) · [路线图](ROADMAP.md) | [产品术语](product/CONTEXT.md) · [早期继承关系](product/BASELINE.md) |
| 谁推进游戏状态 | [运行架构](product/RUNTIME.md) · [玩法与贯通样板](product/GAMEPLAY.md) | [兼容边界](ARCHITECTURE.md) · [接口草案](CONTRACTS.md) · [ADR 0001 提案](decisions/0001-compatibility-first.md) |
| 怎样写口上与维护作品 | [工作台与包](product/CREATION.md) · [跨日事件与编译边界](product/NARRATIVE.md) | [编辑器细节](EDITOR_DESIGN.md) · [T03 复用探针](reports/T03_KOJO_PROBE.md) |
| 如何呈现、何时允许 AI | [客户端与音画](product/CLIENT.md) · [AI 权限、记忆和渲染](product/AI.md) | [分支案例和反例](product/CANDIDATES.md) |

## 调研与证据

- [输入材料审计](research/SOURCE_AUDIT.md)：初次副本与后续复核分开；[候选组件审计](research/DEPENDENCY_AUDIT.md)记录调查时的选型依据。
- [B01 热修对照](reports/PRO06_B01.md)与[复查记录](reports/PRO06_B01_RECHECK.md)只证明各自记录的条件；[初始协作检查](reports/BOOTSTRAP_VALIDATION.md)不是当前发行验收。
- [协作经验调研](research/COLLABORATION_RESEARCH.md)供追溯。模板：[任务](templates/TASK.md) · [Plan](templates/PLAN.md) · [交接](templates/HANDOFF.md) · [ADR](templates/ADR.md) · [测试报告](templates/TEST_REPORT.md)。

## 规则优先级

从 [AGENTS.md](../AGENTS.md) 和[协作 SOP](COLLABORATION_SOP.md)进入；日常验证按[测试治理 v3](TESTING_GOVERNANCE.md)，仍须遵守项目的批准范围、必需 CI 和发布门槛。冲突回原 Issue 说明，不默默改规则。
