# 半成品轮子：复用建议与证据边界

核查：2026-12-11。所有候选均未在本环境编译运行。
本次读取的文件 blob SHA 用于定位证据，不等于完整项目的锁定 commit。
正式选型必须记录完整提交、工具链、许可证和可复现结果。

| 候选 | 核对内容 | 建议 |
|---|---|---|
| [gEmuera](https://github.com/wwwXiaoHan17/gEmuera) | 根目录、`AGENTS.md`、`Scripts/EmueraThread.cs` 前 220 行及项目说明 | 第一顺位 Godot 兼容探针；不直接宣布选型完成 |
| [kojo-editor](https://github.com/Poboking/kojo-editor) | README 的功能、运行说明和授权 | 优先扩展／联动，不重写完整 IDE；保存边界需源码与测试再审 |
| [Emuera lazyloading／Skia](https://github.com/PrunusSerrulata/emuera_lazyloading_selfmodified_version) | 当前公开项目说明 | 目标方言与实现参考；不替代上传包实际引擎基准 |
| [EraCore](https://github.com/LaoBro/era-core) | README 的解耦与接口方向 | 第一候选失败后的备选，不同时建设两套生产后端 |
| [Dialogic 2](https://github.com/dialogic-godot/dialogic) | README、MIT 标识与使用要求 | 可选演出组件，须评估 API 与 Godot 版本；不是原规则权威 |
| Kotera 等重写运行时 | 本轮未做等量源码／构建审计 | 不作为开工前置条件，不沿用先前讨论中的成熟度判断 |

## gEmuera：能省事，但不是拿来即用的独立 VM

`AGENTS.md` blob：`a80b81b1f5a467a1ad06efd36051858b228e1945`。
其说明强调 C#、Godot 4.7 mono、Android 优先，桌面测试不能代替其 APK 目标。
本项目首发 Windows 的建议与其重点不同，需要独立验证，不能直接继承其平台结论。

实际解释器位于 `Scripts/Emuera/GameProc`、`GameData` 等目录；
`src/Core/` 是独立编译的纯 C# 核心契约，不应表述成“已经完整抽离的解释器”。
还存在 `Scripts/uEmuera` 的 Drawing／Forms 兼容层及 Godot 宿主、显示和诊断组件。

`Scripts/EmueraThread.cs` blob：`00191879da16d939263bda490e9d3d249d64b2e6`。
所读代码有线程生命周期锁、可唤醒输入等待、待消费输入槽、重复提交拒绝和停止清理。
这说明已有值得复用的线程桥工作，但静态实例与全局状态仍需评估会话隔离。
不能因看到了锁和取消机制就宣称不存在竞态。

上游文档列出 xUnit、gdUnit4 和测试入口；本次没有运行。
其贡献流程使用 `dev`，本项目用 `main`；回流上游时遵守上游分支约定。
授权追溯、完整依赖清单、构建版本与实际 TW 兼容都列为 T02／T04 的输出。

## kojo-editor：优先查扩展点，而不是另造 IDE

README blob：`3345552be3b2b59396382ad0b92c7bd1c09761d7`。
上游声明使用 Tauri 2、React、Monaco，支持 ERB 跨文件导航、编码／换行保留、
游戏目录默认只读、口上浏览／诊断／导出，当前发行平台为 Windows 10／11。
这些是**作者声明**，本次未证明在目标语料上全部有效。

上游明确 `.kojo` 2.0 尚不转译为 ERB；不要以它作为无损迁移基础。
README 标注 GPL-3.0-or-later，且说明仓库不含游戏内容、演示用合成数据。
本项目适配应先评估独立插件／外部服务／上游贡献；
不能将其代码复制进 MIT 仓库后继续笼统称全部 MIT。独立进程也不是自动免除授权义务。

T03 需审查 `docs/DEVELOPER-GUIDE.md`、游戏适配器、保存服务、测试与真实扩展 API，
再判断能复用多少；这几个路径只是上游 README 指向的下一步入口，不冒充本轮已读完。

## 技术版本的处理

当前不发布虚构的“Godot＋.NET＋Node＋Rust 完整兼容版本矩阵”。
技术探针从候选锁文件／工程文件出发，固定能构建的组合并记录操作系统；
锁定后才写入开发环境指南与 CI。主动升级依赖必须另有任务和回归依据。

Godot 线程限制参考[官方 thread-safe APIs](https://docs.godotengine.org/en/stable/tutorials/performance/thread_safe_apis.html)。
已有上游项目的性能数字不代替本项目性能基线。
