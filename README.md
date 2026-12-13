# EraTW-Next

**继承 EraTW 社区内容，用 Godot 建设现代沙盒 AVG，并让口上创作对人和 AI 都更友好。**

我们希望承接「画蛇又添足」生态，而不是让社区从零重写内容：保留 ERB／ERH／CSV 的兼容路径，提供现代地图、对话、立绘和演出，以及可独立使用的口上创作工具。

> 当前开发分支已提供可构建的 Godot 联调客户端、固定 gEmuera 的真实 ERB 接入、作者工具与真实预览闭环。**这是经过实跑的集成原型，不是完整画蛇又添足移植或正式发行版。** 已验证范围、运行方法和仍阻塞的验收见 [基础框架状态](docs/FOUNDATION_STATUS.md)。

## 从这里开始

- **运行或接手原型**：[实际运行与验证](docs/FOUNDATION_STATUS.md) → [接入 Plan](docs/plans/NATIVE_INTEGRATION.md) → [代码复核与证据](docs/reports/FOUNDATION_INTEGRATION_REVIEW.md)。
- **想加入开发**：[新人入口](docs/ONBOARDING.md) → [认领任务](docs/TASK_CATALOG.md) → [协作 SOP](docs/COLLABORATION_SOP.md)。
- **想了解方向**：[项目定位](docs/PROJECT_CHARTER.md) → [架构建议](docs/ARCHITECTURE.md) → [实施 Plan](docs/IMPLEMENTATION_PLAN.md)。
- **主要靠 AI 编程**：[AI 协作指南](docs/AI_WORKFLOW.md)；仓库内置五个轻量 Skill，支持按文件读取，不要求购买某一模型。
- **负责维护与招募**：[维护者手册](docs/MAINTAINER_GUIDE.md) → [路线图](docs/ROADMAP.md) → [全部文档](docs/README.md)。

[GitHub Issues](https://github.com/Derstedt/EraTW-Next/issues) 是任务、认领和交接的实时记录。聊天讨论的结论要回填 Issue／PR；无需大家同时在线。

## 当前工作

基线与热修仍由 #1 协调，公共 Schema 仍由 #2 协调；真实接入与框架工作记录在 #10 / Draft PR #11。内部运行时类型、作者导出草案不冒充已冻结的跨端标准。

已有输入材料中，版本定义为 **4.910／CH2024.01**；它不是已经确认的最新「画蛇又添足」基准。另一个沙盒压缩包不完整，目前只能记录为产品参考线索。见[材料审计](docs/research/SOURCE_AUDIT.md)。

## 可运行检查

Python 3.11 或更新版本，无需游戏或模型密钥：

```sh
python tools/check_repo.py
python -m unittest discover -s tests -v
```

这组命令包含文档／管理工具、作者服务及合成语料测试，**不执行 ERB 游戏**。C#、Godot 与真实内核命令见 [实际运行与验证](docs/FOUNDATION_STATUS.md)，不要把 Python 全绿当成游戏兼容通过。

## 许可与素材

本仓库既有 MIT 许可证保留，适用于本项目原创代码和文档，不会自动覆盖第三方引擎、GPL 编辑器、口上、立绘、配音或其他游戏包。固定上游只在独立工作目录中组合构建；本仓库不再分发上传的 ERA 源码包与沙盒程序，也不发布未经核实授权链的第三方整包。详见[上游与授权](docs/UPSTREAM_AND_LICENSING.md)。

本项目为非官方社区协作计划；不代表东方 Project、原 ERA 开发者或任何候选组件作者。
