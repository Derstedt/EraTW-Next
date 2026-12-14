# EraTW-Next

**继承 EraTW 社区内容，用 Godot 建设现代沙盒 AVG，并让口上创作对人和 AI 都更友好。**

我们希望承接「画蛇又添足」生态，而不是让社区从零重写内容：保留 ERB／ERH／CSV 的兼容路径，提供现代地图、对话、立绘和演出，以及可独立使用的口上创作工具。

> 本页区分主线和开发分支。主线提供[产品设计](docs/product/README.md)、研究记录和管理工具；原生联调、Godot 工作台和作者工具的复现入口见[候选接续手册](docs/product/CANDIDATES.md)。原型验证不等于完整兼容或发版。

## 从这里开始

- **想加入开发**：[新人入口](docs/ONBOARDING.md) → [工作卡与依赖](docs/product/WORK.md) → [协作 SOP](docs/COLLABORATION_SOP.md)。
- **想了解方向**：[项目定位](docs/PROJECT_CHARTER.md) → [全周期总案](docs/product/README.md) → [实施计划](docs/IMPLEMENTATION_PLAN.md)。
- **主要靠 AI 编程**：[AI 协作指南](docs/AI_WORKFLOW.md)；仓库内置五个轻量 Skill，支持按文件读取，不要求购买某一模型。
- **负责维护与招募**：[维护者手册](docs/MAINTAINER_GUIDE.md) → [路线图](docs/ROADMAP.md) → [全部文档](docs/README.md)。

[GitHub Issues](https://github.com/EraTw-Next/EraTW-Next/issues) 是任务、认领和交接的唯一实时记录。聊天讨论的结论要回填 Issue／PR；无需大家同时在线。

## 接手已有工作

先查[既有移植与组合顺序](docs/product/BASELINE.md)，用[验收手册](docs/product/VERIFY.md)核对目标版本和未覆盖项；不要从主线缺少某个目录推断需要重做整个模块。

**4.910／CH2024.01** 是历史样本，不代表目标发行基准。沙盒首次副本截断，后续完整副本已做只读核查；可读取不代表已获素材使用或再分发许可。见[材料审计](docs/research/SOURCE_AUDIT.md)。

## 本仓库目前可以运行的检查

需要 Python 3.11 或更新版本；无需游戏、模型密钥或 Godot：

```sh
python tools/check_repo.py
python -m unittest discover -s tests -v
```

Windows 上 `python` 不可用时可改用 `py -3`。这些命令只验证文档／管理工具，**不代表游戏测试通过**。游戏工具链版本将在技术探针通过后锁定。

## 许可与素材

本仓库既有 MIT 许可证保留，适用于本项目原创代码和文档，不会自动覆盖第三方引擎、GPL 编辑器、口上、立绘、配音或其他游戏包。当前不再分发上传的 ERA 源码包与沙盒程序。详见[上游与授权](docs/UPSTREAM_AND_LICENSING.md)。

本项目为非官方社区协作计划；不代表东方 Project、原 ERA 开发者或任何候选组件作者。
