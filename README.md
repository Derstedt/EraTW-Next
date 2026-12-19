# EraTW-Next

**继承 EraTW 社区内容，用 Godot 建设现代沙盒 AVG，并让口上创作对人和 AI 都更友好。**

我们希望承接「画蛇又添足」生态，而不是让社区从零重写内容：保留 ERB／ERH／CSV 的兼容路径，提供现代地图、对话、立绘和演出，以及可独立使用的口上创作工具。

> 本页区分主线和开发分支。主线提供[产品设计](docs/product/README.md)、研究记录和管理工具；原生联调、Godot 工作台和作者工具的复现入口见[候选接续手册](docs/product/CANDIDATES.md)。原型验证不等于完整兼容或发版。

> 当前开发分支已提供可构建的 Godot 联调客户端、固定 gEmuera 的真实 ERB 接入、作者工具与真实预览闭环。**这是经过实跑的集成原型，不是完整画蛇又添足移植或正式发行版。** 已验证范围、运行方法和仍阻塞的验收见 [基础框架状态](docs/FOUNDATION_STATUS.md)。

## 从这里开始

- **运行或接手原型**：[实际运行与验证](docs/FOUNDATION_STATUS.md) → [接入 Plan](docs/plans/NATIVE_INTEGRATION.md) → [代码复核与证据](docs/reports/FOUNDATION_INTEGRATION_REVIEW.md)。
- **想加入开发**：[新人入口](docs/ONBOARDING.md) → [工作卡与依赖](docs/product/WORK.md) → [协作 SOP](docs/COLLABORATION_SOP.md) → [测试治理](docs/TESTING_GOVERNANCE.md)（先定最低证据和共享硬上限，验够即停）。
- **想了解方向**：[项目定位](docs/PROJECT_CHARTER.md) → [全周期总案](docs/product/README.md) → [实施计划](docs/IMPLEMENTATION_PLAN.md)。
- **主要靠 AI 编程**：[AI 协作指南](docs/AI_WORKFLOW.md)；仓库内置六个轻量 Skill，支持按文件读取，不要求购买某一模型。
- **负责维护与招募**：[维护者手册](docs/MAINTAINER_GUIDE.md) → [路线图](docs/ROADMAP.md) → [全部文档](docs/README.md)。

[GitHub Issues](https://github.com/EraTw-Next/EraTW-Next/issues) 是任务、认领和交接的唯一实时记录。聊天讨论的结论要回填 Issue／PR；无需大家同时在线。

## 接手已有工作

先查[既有移植与组合顺序](docs/product/BASELINE.md)，用[验收手册](docs/product/VERIFY.md)核对目标版本和未覆盖项；不要从主线缺少某个目录推断需要重做整个模块。

**4.910／CH2024.01** 是历史样本，不代表目标发行基准。沙盒首次副本截断，后续完整副本已做只读核查；可读取不代表已获素材使用或再分发许可。见[材料审计](docs/research/SOURCE_AUDIT.md)。

## 开发和验证怎么做

1. 在已有 Issue 查认领、基线和改动范围，从最新适用基线建自己的任务分支。接手候选时先确认入口在哪棵树。
2. 在原 Issue／PR 写清验收结果。**同因口上成批修，复用现有 CI、Lean 和相关结果，只补尚未覆盖的行为。** 不把逐件实机、宿主回编或多轮联审当常规步骤。
3. 核对 diff 后提 PR，说明实际命令或复用的证据，以及未验证项。仓库的必需 CI 和人工审批照旧。

只改文档时，从仓库根目录用 Python 3.11+ 运行 `python tools/check_repo.py`（Windows 可用 `py -3 tools/check_repo.py`）。改到管理工具再选定向单测。管理检查通过不代表游戏跑过；运行时按所选候选的入口验证。

## 许可与素材

本仓库既有 MIT 许可证保留，适用于本项目原创代码和文档，不会自动覆盖第三方引擎、GPL 编辑器、口上、立绘、配音或其他游戏包。固定上游只在独立工作目录中组合构建；本仓库不再分发上传的 ERA 源码包与沙盒程序，也不发布未经核实授权链的第三方整包。详见[上游与授权](docs/UPSTREAM_AND_LICENSING.md)。

本项目为非官方社区协作计划；不代表东方 Project、原 ERA 开发者或任何候选组件作者。
