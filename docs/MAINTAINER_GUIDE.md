# 维护者手册

仓库：[EraTw-Next/EraTW-Next](https://github.com/EraTw-Next/EraTW-Next)。谁拥有管理权限以 GitHub 为准；本文不自动授予权限。
本次不修改仓库原有 MIT LICENSE，不改写其他贡献者的 Issue 或已有分工。

## 1. 与现有任务对齐

以下为早期编号对照，不是认领队列。先查[工作卡](product/WORK.md)与最新 Issue，再按[候选版本](product/CANDIDATES.md)接续：
- [#1 基线／热修／仓库骨架](https://github.com/EraTw-Next/EraTW-Next/issues/1)：对接本计划 T01、T04 及相关构建准备。
- [#2 跨端 JSON Schema](https://github.com/EraTw-Next/EraTW-Next/issues/2)：对接 T06；该 Issue 是协议冻结入口，本文档示例不是第二套已定协议。
- [#3 协作底座](https://github.com/EraTw-Next/EraTW-Next/issues/3)：本批文档与管理工具的交付记录。
- [#4 编辑器探针](https://github.com/EraTw-Next/EraTW-Next/issues/4)：T03。
- [#5 原创合成场景](https://github.com/EraTw-Next/EraTW-Next/issues/5)：T05。
- [#6 新人上手试跑](https://github.com/EraTw-Next/EraTW-Next/issues/6)：T18。
- [#7 沙盒合作与授权](https://github.com/EraTw-Next/EraTW-Next/issues/7)：T19。完整副本已[只读复核](research/SOURCE_AUDIT.md)，不能据此授予再分发权。

Txx 是文档工作包编号，不等于 GitHub Issue／PR 编号。
涉及共享文件先在关联 Issue 标明写入范围。热修先看 [B01 复查记录](reports/PRO06_B01_RECHECK.md)，不把适用性检查当成已应用。

## 2. 仓库设置：需要真正去确认

下列是管理员待核实的清单，**不是配置完成声明**。分支中的[审核自动化提案](plans/PR_REVIEW_AND_MERGE_AUTOMATION.md)不替代现行审批，也不授权启用队列：

- Actions 工作流是否成功进入仓库并实际运行；首次 Fork PR 是否需批准。
- `main` 禁止强推和删除；需要 PR；要求通过实际存在的管理检查。
- 有至少两位可相互审查的维护者时，开启一次独立批准并处理过时批准。
- 只有一人时，不要求不可获得的独立批准；按单维护者自审规则留证据。
- 复查 `.github/CODEOWNERS` 的兜底人员在当前组织是否仍有对应权限。添加模块负责人前征得同意并确认写权限。
  只有所有者一个 code owner 时，别让“必须 code owner 批准”锁死其本人提交。
- 允许 squash merge，清理已合并任务分支；保护正在复用的依赖分支。
- 暂时不用自动关闭 stale Issues、复杂机器人、自动发布、带密钥的 PR 工作流。
- 稳定形成多个并行任务后才建立 Project 看板；启用后以它为状态事实源。

管理 CI 的 job 名是 `bootstrap (ubuntu-latest)` 和 `bootstrap (windows-latest)`；
必须在真实运行后从 GitHub 的可选检查中选择，不凭此文字确认已启用保护。
本批 CI 只运行标准库工具，不调用模型、不下载游戏、不执行上传 EXE、不需要任何自建密钥。

## 3. 轻量权限与评审

未熟悉项目的外部贡献者从 Fork PR 开始；不要为了认领任务直接给管理权限。
熟悉模块的人可成为 Reviewer，不一定长期承担实现；协调者只负责范围和冲突，不替代技术判断。
`CODEOWNERS` 是审查路由，不是目录私有产权。任何人可提改进。
维护者离开时交接 Issue／发布／权限，不把知识只留在私人聊天和本机。

若贡献者主要用 AI，要求实际验收和风险说明，不审问模型品牌、不按生成比例简单判分。
高风险且无法解释的实现暂留 Draft；可把有效测试／文档先独立合并。
以尊重的方式指出错误，允许暂停；不要求志愿者满足固定工作时长。

## 4. 每次维护窗口做什么

先看阻塞与待审 PR，再看新认领；检查是否两人同时改共享接口。
Ready 队列保持少量明确任务，初学者至少有文档／复现／合成样例入口。
问题卡住时先拆范围；不以“再拉几个人”替代不明确的设计。
新版本上游进入前跑已有回归，写差异，不无条件追最新。

## 5. 社区招募说明可以直接使用

> EraTW-Next 正在建设兼容画蛇又添足生态的现代 Godot 客户端与口上创作工具。
> 当前是基准验证和原型阶段，不是已完成的移植游戏。
> 欢迎 C#／Godot、编辑器工具、ERB 作者、测试者，以及愿意用 AI 辅助学习的贡献者。
> 不要求固定在线时段；按小任务认领、异步交接。先看 docs/ONBOARDING.md 和 Ready Issues。
> 既有内容和作者许可会被尊重；AI 是可选增量，不是运行和参与的前提。

不要宣传“完整兼容”“性能提升多少倍”“合作作者已加入”或尚未运行的功能。
