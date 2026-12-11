# 协作经验调研与本项目取舍

核查：2026-12-11。只将一手维护者文档、实际开源项目实践作为主要依据。
这些实践已有真实使用背景，但不构成“在本项目、任何人数和技能组合下必然高效”的实验保证。
具体的认领窗口、风险等级和任务拆分，是本项目建议，不是假借上游的硬标准。

| 来源与实际背景 | 有用经验 | 在 EraTW-Next 的采用与限制 |
|---|---|---|
| [GitHub Flow](https://docs.github.com/en/get-started/using-github/github-flow)：GitHub 也将其用于文档、政策等协作 | 分支、独立变更、早期 Draft PR、关联 Issue | 单主线、短分支；不用长寿命 develop 和复杂发布分支 |
| [GitLab Communication Handbook](https://handbook.gitlab.com/handbook/communication/)：远程团队公开工作手册 | 异步优先、书面上下文与可追踪决策 | Issue 记录状态，docs 记录规则；不复制公司会议、考勤和岗位层级 |
| [Google Small CLs](https://google.github.io/eng-practices/review/developer/small-cls.html)：工程审查指南 | 小而完整的变化更便于理解、审查、撤回 | 一个 PR 一个可解释变化；不机械按代码行数拆功能 |
| [Google Review](https://google.github.io/eng-practices/review/reviewer/looking-for) | 看设计、正确性、复杂度与测试，不只看格式 | 风险分级，阻塞与建议分开；不用无限 review 追求零风险 |
| [Godot PR workflow](https://contributing.godotengine.org/en/latest/development/workflows/pr_workflow.html) 与[贡献入口](https://contributing.godotengine.org/en/latest/ways_to_contribute/development.html) | 一个 PR 聚焦一个变化，测试和非代码贡献同样重要 | 为新人准备复现、教程、样例和 UI 验收任务，不把所有人赶去写核心 |
| [OpenAI Agents SDK 的 Skills 实践](https://developers.openai.com/blog/skills-agents-sdk?site_locale=en) | 项目级 AGENTS.md、重复流程封装为 Skills、验证与 PR 规则结合 | 提供五个本地原创 Skill，保留人工决策和真实执行证据 |
| [GitHub Issues planning](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/planning-and-tracking-work-for-your-team-or-project) | 用 Issue 与关联工作追踪任务 | 先 Issue 后可选 Project；不要同时维护多个手工进度表 |

## AI 协作证据应该怎样理解

上述 OpenAI 实践文章报告 Agents SDK 两个仓库的合并 PR 数，从此前一个季度的 316 增至
2025-12-01 至 2026-02-28 的 457，并描述 Skills／AGENTS／CI 的使用。
这是作者的观察性案例，不是随机对照实验；贡献者、需求、项目成熟度等因素也可能影响数量。
不能据此承诺本项目速度提高多少，更不能把 PR 数量当成质量。
我们只采纳可复用机制：明确任务上下文、执行可复现检查、把稳定流程收敛到仓库文件。

## Skills 的格式与发现

[Agent Skills 规范](https://agentskills.io/specification)定义 `SKILL.md` 和必要元数据。
[Gemini CLI Skills](https://geminicli.com/docs/cli/skills/)、
[Gemini 上下文文件](https://geminicli.com/docs/cli/gemini-md/)说明相应工具的加载机制。
本项目提供可直接阅读的 Markdown，不把某客户端的自动发现作为使用前提。
可选参考：[Superpowers 验证](https://github.com/obra/superpowers/blob/main/skills/verification-before-completion/SKILL.md)、
[拆 Plan](https://github.com/obra/superpowers/blob/main/skills/writing-plans/SKILL.md)。
本次未执行这些外部 Skill，不推荐未经审计整体安装。

## 必须保留的上游差异

[Godot contribution rules](https://contributing.godotengine.org/en/latest/development/contribution_rules.html)
对 AI 生成代码、代理提交和沟通有自身限制；
[Dialogic README](https://github.com/dialogic-godot/dialogic)也有 AI 交流／贡献规则。
不能把“本项目允许 AI 辅助”推导成“上游允许同样操作”。向上游贡献前重新核对其现行政策。

[CODEOWNERS](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners)
用于定位审查责任，但强制审查仍需要保护规则。
[Actions 安全指南](https://docs.github.com/en/actions/reference/security/secure-use)
支持最小权限、完整提交 SHA 固定依赖等做法；本项目不让陌生 PR 获得密钥或运行私有游戏包。

## 我们主动不采用什么

不以模型数量代替审查能力；不要求所有贡献者同时在线；不要求每个错字改动先写 ADR；
不自动关闭长期无人处理的有效兼容问题；不把十个人拆成十个互不兼容的“架构组”；
不把 AGENTS.md 写成数百页全量上下文。流程负担应小于它避免的返工。

后续观察：认领到首个 PR 的阻塞、Review 积压、返工原因、主线可用性、交接成功率。
发现流程使工作更慢时，依据具体案例删减，而不是为了“标准化”保留所有步骤。
