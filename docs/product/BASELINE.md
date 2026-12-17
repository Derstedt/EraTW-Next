# 继承清单与集成顺序

[总案](README.md) · [任务分解](WORK.md) · [验证手册](VERIFY.md)

## 为什么不重做移植

以 2026-12-13 协作快照为例。**先找实现，再开缺口任务。** 下表的 SHA 是核对过的代码坐标，不是要求永远锁死它们。`main@6cbbf5d` 已有协作底座、[原创验收稿](../../tests/fixtures/synthetic/t05-riverside-lantern.md)和 [kojo 探针](../reports/T03_KOJO_PROBE.md)，尚不是有全部运行入口的游戏树。其余证据来自开发分支；换基线先读 [PR 列表](https://github.com/Derstedt/EraTW-Next/pulls) 与关联 Issue。不要从 main 找不到 `apps/` 推断应新建引擎。

| 锚点（当次观察） | 继续使用 | 下一步／禁止重复 |
| --- | --- | --- |
| [#11](https://github.com/Derstedt/EraTW-Next/pull/11) `70ab8a8` | `packages/runtime/` 会话约束、`apps/player/` 合成底样，`tools/authoring/`、固定上游组合和原生夹具 | 当回归基线；不能让合成驱动和生产 VM 同时结算。保留尚未解决的上游测试和许可记录。 |
| [#14](https://github.com/Derstedt/EraTW-Next/pull/14) `3bfde76`、[#16](https://github.com/Derstedt/EraTW-Next/pull/16) `74c6e4b` → [#18](https://github.com/Derstedt/EraTW-Next/pull/18) `d30d0c8` | 原生日志／重启、无硬链接发布、作者恢复与完整差异；`fd2b421` 的两个父提交已含两线 | 选 #18 及以后树时不再重复摘取。历史标题里的 T13/T15 不等于[任务目录](../TASK_CATALOG.md)中同号任务完成。 |
| [#20](https://github.com/Derstedt/EraTW-Next/pull/20) `e19f15a` → [#22](https://github.com/Derstedt/EraTW-Next/pull/22) `7c3562b` → [#24](https://github.com/Derstedt/EraTW-Next/pull/24) `2d2c5a6` | 真实内容目录、MCP、原生观察／输入、兼容修正、可玩切片。见[运行指南](https://github.com/Derstedt/EraTW-Next/blob/2d2c5a6417a52478994c4bc7f17a776ca72b85e4/docs/NATIVE_PLAYABLE.md) | 以 #24 作多线已验证共同祖先，非发布版。#20、#22 曾有 Windows 失败；逐项证明后续修订消除了同一反例，不能按旧 PR 序号盲合。 |
| `d7b4cce` → [#28](https://github.com/Derstedt/EraTW-Next/pull/28) `672b734` | dot 的阅读舞台、局部原生、计时提示、键盘翻读、主题和字体；连同 `feat/nova-scene-slice` 首次样板 | #28 的 PR diff 不含它的整个基座；从 #24 对比全树。Windows 字体候选 [#40](https://github.com/Derstedt/EraTW-Next/pull/40) 的策略已纳入此快照，注释／提交不一定相同，复核行为而非再次应用。 |
| [#30](https://github.com/Derstedt/EraTW-Next/pull/30) `cf80c71` → [#37](https://github.com/Derstedt/EraTW-Next/pull/37) `ee10100` | `tools/content/catalog.py` 不可变代次、刷新及 ZIP 双句柄同源比较 | 保留最终字节核验，不能把旧代行号当稳定身份；组合时选包含修复的树。 |
| [#34](https://github.com/Derstedt/EraTW-Next/pull/34) `240cf5f` | `tools/content/upstream_diff.py`、`source.py` 枚举异常中止 | 旧新包差异和歧义定位，配合 #30；不是补丁自动重放。 |
| [#32](https://github.com/Derstedt/EraTW-Next/pull/32) `58a43ac` → [#41](https://github.com/Derstedt/EraTW-Next/pull/41) `c89356f` | 本地背景、PCK/CTEX、`readers.py`、立绘/动画切片、图层导出 | 选含 #32 的 #41；验证当前人物状态绑定和 GPU 播放，不能重复实现解码器。#38 标题用 CM07，按原 CM08/09 资产职责对接。 |
| [#42](https://github.com/Derstedt/EraTW-Next/issues/42) | Web 后端负责离线优先 AI、受约束的动作提议、缓存和原创 NPC 夹具 | 盘点时为实施计划而非已验收服务。按其最新 PR 核对 `tools/ai/` 实际入口；不要并行发明第二套后端。 |

## 如何得到可验收的组合树（B03）

1. 集成人在 Issue 中登记目标主线和每个候选的完整 SHA、原 base、作者、许可、需要保留的测试、失败检查和明确排除项。只选团队认可的输入；先本地验证，不推到贡献者分支。用 `git merge-base --is-ancestor`、`git diff --name-status` 和文件内容三方核对；squash 后即使没有祖先关系也要核对等价内容。
2. 在独立工作区从最新主线试装**一条**已确认的基础历史（本快照到 #24），保留 #12、#35 及主线后续文档。先跑原生与作者基准，再按 #28 含样板、#37 含刷新、#34、#41 含背景、#42 有候选后逐条引入。每步只比较本次增量，记录首个失败组合；未就绪的可选层不阻止基础试装。B03 不是把所有草稿一次性合到主线。
3. 必查交界：`docs/README.md` 同时保留总案与开发线导航；`tools/compose_gemuera.py` 和 `tools/ci/native.py` 不丢 UI 与关闭标记；`NativeModels.cs` 的仅显示属性不得改线协议；`catalog.py` 调 `readers.py` 后比较完整行集；`Bundle` 错误不能伪装删除；#42 必须适应代次、权限、刷新与旧工具行为。路径不重叠不证明语义兼容。
4. 每一组提交保存候选 tree 与验证记录；B03 同时按[验证手册](VERIFY.md)核实 CI 能阻断失败，不把工作流存在当必需检查生效。先确认原生关闭、输入只生效一次、旧内容未改和作者恢复；随后核对 [V0–V9](VERIFY.md) 相应范围。冲突由两端负责人确认意图，障碍未解则隔离该组，保留上一个可玩的候选和原样本；不可用删测试、重写历史或改目标框架换通过。
5. 正式集成走目标分支保护与人审。若必须 squash，维护者选择按已审能力逐组移植或从已审树提净增量 PR；按新主线重算后续 PR 的 base、提交集和改动清单，记录被替代的旧 PR 与署名。不可既合祖先又无差别合整条链；禁止自动改他人 base、关闭旧稿或删分支。最终对实际目标 tree 重跑，不复用父分支绿灯。

**无返工约束**：若一张卡要求重写 VM、改写全部口上、重做 dot 的舞台、再写一套保存或图集解析，暂停并给出无法在现有扩展点做成的最小反例。先提薄适配、增量版本、双读单写与移除条件；只有不可修的兼容、许可或性能证据才触发 [ADR 0001](../decisions/0001-compatibility-first.md) 复议。此设计降低返工风险，不保证未知版本零修改。

## 同一份材料，几种不同分母

- A 是历史样本 4.910 / CH2024.01，不等于 B。原件身份见[初次审计](../research/SOURCE_AUDIT.md)。`Bundle` 活动树在 A 上有 4,337 文件（含两项根配置），其中 2,777 个 ERB/ERH；只对四个活动子树的 4,335 项做过完整性比对，不要混称。历史补丁、说明、可执行文件与存档另列。
- [Round 5 清单](https://github.com/Derstedt/EraTW-Next/blob/2d2c5a6417a52478994c4bc7f17a776ca72b85e4/docs/reports/round5-content-coverage.json)含 160 个角色编号、11 个地点组和 300 个互动编号。对 A 复核：按 `records` 筛 `kind=interaction` 且带 event，CSV 侧 218 个不同编号，脚本侧 294 个，交集 212，并集 300。所有类别的 event 都算又是别的集合。词法分类 69,225 个口上入口不等于独立剧情；缺少角色归属也单列，不从分母抹去。B01 重算各集合，记录索引器版本与过滤式。
- [实玩证据](https://github.com/Derstedt/EraTW-Next/blob/2d2c5a6417a52478994c4bc7f17a776ca72b85e4/docs/reports/native-playable-local-evidence.json)只覆盖 A 的一条真实轨迹：160 初始化、400 移动 53→22、300 会话、时间 432→442、同进程重启后八个观察值。不是 B、整档、独立进程或 Skia 互读的证明。
- 初始报告的 7z 截断是旧副本状态。[#7](https://github.com/Derstedt/EraTW-Next/issues/7) 已补充可读副本、8,621 个成员和 226 个背景导入项；未解决授权。[#41 复核](https://github.com/Derstedt/EraTW-Next/blob/c89356f7c10767bd288f9ec569cfcd4fe265c117/docs/reports/LOCAL_SPRITES_REVIEW.md) 的 ERA 8,933 条定义含可选项，139 个严格失败（40 越界、98 引用、1 坏图）。派生补边不改写严格失败。仅测试数据，不随仓再分发。

**B 冻结单**：来源和取得条件、原件指纹、引擎与方言、编译及加载顺序、热修前像/后像、启用的作者和 DLC、地图/资源包、编码、字体、平台、设置、旧档取得方法、许可证据和复验脚本。#1 的目标分支/热修提议不能仅凭同名 ZIP 认定已应用。每次上游变化新建档案，不重写 A。详细路径与个人内容留本地，只提交去标识统计与可公开反例。
