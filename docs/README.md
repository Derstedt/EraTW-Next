# 文档导航

版本：协作底稿 v0.1 · 核查日期：2026-12-11。

**不必一次读完。** 新成员读新人入口、协作 SOP 和自己的任务；核心开发者再读架构、实施计划与材料审计。状态归 GitHub Issue，文档记录长期规则；不要每天在多个文件同步同一进度。

## 参与与管理
| 文档 | 用途 |
|---|---|
| [新人入口](ONBOARDING.md) | 不同能力的入口、环境、第一次贡献 |
| [协作 SOP](COLLABORATION_SOP.md) | 认领、异步沟通、分支、评审、暂停与恢复 |
| [任务目录](TASK_CATALOG.md) | 可拆分工作包、依赖、难度、验收 |
| [AI 协作指南](AI_WORKFLOW.md) | GPT／Gemini 工作方式、提示词、Skill 推荐 |
| [质量门槛](QUALITY_GATES.md) | 证据等级、测试矩阵、发布标准 |
| [维护者手册](MAINTAINER_GUIDE.md) | GitHub 设置、人员伸缩、评审与招募 |
| [上游与授权](UPSTREAM_AND_LICENSING.md) | 原创／第三方边界、素材、贡献回流 |

## 当前内容迁移入口
- [蛇版整包迁移主计划](CONTENT_MIGRATION_PLAN.md)：口上/地图/互动/双来源美术/AI/发布的完整工作包与验收。
- [实际内容与 AI 工具指南](CONTENT_AI_GUIDE.md)：原包建库、资源读取、MCP与既有作者写回。
- [Round 5 真实材料与代码审查](reports/ROUND5_CONTENT_REVIEW.md)：本轮实跑、失败与未完成项。

## 产品与工程
| 文档 | 用途 |
|---|---|
| [项目定位](PROJECT_CHARTER.md) | 目标、不做什么、成功定义 |
| [架构建议](ARCHITECTURE.md) | 单一规则权威、Godot 表现、复用边界 |
| [接口草案](CONTRACTS.md) | 多人并行前必须对齐的最小契约 |
| [口上编辑器设计](EDITOR_DESIGN.md) | 无损编辑、预览、人工与 AI 共用服务 |
| [路线图](ROADMAP.md) | 阶段出口与串并行关系 |
| [具体实施 Plan](IMPLEMENTATION_PLAN.md) | 推荐施工顺序、分 PR 产物、停止条件 |
| [架构决策提案](decisions/0001-compatibility-first.md) | 兼容优先路线，最终内核仍待实测 |

## 调研与证据
| 文档 | 用途 |
|---|---|
| [协作经验调研](research/COLLABORATION_RESEARCH.md) | 成熟项目实际实践、采用与不采用的部分 |
| [输入材料审计](research/SOURCE_AUDIT.md) | 上传 ZIP 的真实版本、源码入口、当时挂载的 7z 状态 |
| [候选组件审计](research/DEPENDENCY_AUDIT.md) | 复用建议、证据等级、未解决项 |
| [本次交付验证](reports/BOOTSTRAP_VALIDATION.md) | 已跑检查与尚未运行的内容 |

模板：[任务](templates/TASK.md) · [Plan](templates/PLAN.md) · [交接](templates/HANDOFF.md) · [ADR](templates/ADR.md) · [测试报告](templates/TEST_REPORT.md)。

## 规则优先级
目标与硬约束 → 已接受 ADR → 已批准的任务 Plan → 实现细节。候选建议不能冒充已接受决策。
发现冲突开一个 Issue 说明，不要求全团队同步开会。将来的 ADR 接受／替代须记录维护者确认链接。
