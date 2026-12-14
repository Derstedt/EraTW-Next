# 从分支接续开发：复现与证据边界

[总案](README.md) · [工作卡](WORK.md) · [早期继承关系](BASELINE.md) · [验收方法](VERIFY.md) · [发布条件](RELEASE.md)

**先选代码版本，再找命令。** 本页合并 [#214](https://github.com/EraTw-Next/EraTW-Next/issues/214) 整理时各开发分支的操作要点，不是发行说明。下文的「候选」默认指 [#159 的文档快照](https://github.com/EraTw-Next/EraTW-Next/tree/86d56d8fd13c8d4f455440259e31528068b315e1/docs) `86d56d8`。其他分支另列版本。不要在仅含管理工具的主线照抄候选命令，也不要把若干分支分别通过的项目相加，宣称同一组合可用。

## 如何选择起点

1. **只写或审文档**：按[新人入口](../ONBOARDING.md)跑管理检查。**接手已有实现**：先看[基础框架状态](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/FOUNDATION_STATUS.md)和[候选重建记录](https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/ALPHA1_INTEGRATION.md)，核对父提交、实际交点、适配和保留的回归。分支标题相近不等于能互换。
2. **判断某项是否已接入**：逐项核对代码树、生产者、消费入口、使用样本和检查作业。例如 #159 报告中的测试代码、带报告的提交和 PR 合成树是不同身份。若只知道报告放在哪个提交，运行来源仍需核查。
3. **选验证层次**：先用原创样例复现正反路径，再用获准的隔离副本对照真实规则。目标 B、物理窗口、真实模型、跨端存档和独立作者分别取证。原件、提取素材、备份档及含私人信息的报告留在本机。

## 作者修改一句话，怎样让下一次读取确实看到它

| 环节 | 操作与失败判据 | 固定来源 |
| --- | --- | --- |
| 初建 | 冻结 ZIP 或目录，在新位置建库。结构盘点、图片实际解码、可用资源与分发许可分别记录。目录能枚举不代表脚本能跑。人工和 AI 查同一份索引，未授权写入只给提案 | [迁移范围与 CM 分工][migration]、[建库、审计与 MCP][content] |
| 对比上游 | 两个版本均停写后比较。分出新增、删除、同名变化、无法归属与可能移动。候选重命名不自动重放补丁；来源读取异常中止，不将不可读当删除 | [#34 上游差异][diff] |
| 定位与保存 | 从实际发言定位作者和片段，显示完整差异并复核源版本。竞争时保留原稿、提案和实际被置换内容。`apply`、`restore`、`recover` 都需显式写权限；恢复前再次核对，不覆盖第三方新稿 | [候选作者发布][publish]、[Round 4 恢复][recovery] |
| 刷新 | 保存、恢复、换包后在新输出上刷新。失败沿用旧目录供查询，但不能据此向已变源写回。用新代次重新定位，按原始字节校验；与全量重建比较记录及诊断，不比临时行号 | [#30 刷新][refresh]、[刷新方案与审查][refresh-plan] |
| 导出素材 | 先确认图像及依赖表来源，分别验背景映射、帧序、缺帧、有符号偏移和图层组合。能解码不代表角色正在穿戴；缺图可退文字，错误版本不能拼层 | [#32 背景][backdrops]、[#41 立绘与动画][sprites]、[工作集测量][gpu] |

切换作品包不等于重载执行中的脚本，也不能靠恢复作者稿回滚玩家存档。正式走完一次更新还须按 [W3](GAMEPLAY.md) 在干净组合中验证可触发、不可触发和退版。

## 在同一场会话复现 W1

- **先识别数据源**。按[原生启动与观察][play]使用匹配的组合、隔离游戏副本和经过复核的观察配置。未加载真实配置时，界面应缺省或回原生，不能借用示例姓名。命令行能读到数据不代表现代界面已显示。
- **从阅读到地图**。在[工作台][w1]依次走阅读 → 探索 → 出口详情 → 同场人物 → 返回地图 → 原生菜单 → 返回阅读。分别用键鼠核查 1280×720 与 720×600 下的焦点、原选项和计时。查看详情不移动，查看人物不切目标；同号或多出口不能凭地点名猜输入。后续[河畔绘卷][river]是地图画幅，不是路线、距离或通行数据。
- **提交后先看等待，再看结果**。用 [H03 输入所有权][h03] 对应当前一次性提交；同一决策计时重绘不能解锁。以 [H04 区域观察][h04] 区分已请求、行进中、打断和实际到达；遭遇新等待时保留目标提示，不提前更换地点。缺回执只读对账。
- **交谈后核对归属**。先核对 [候选原生宿主日志][host] 的顺序与重启边界，再看 [H07 分派][h07] 的实际调用、变体与文本片段。目标不是说话者，同行多段不能整行署名。`COM300` 返回后仍可能在 `EVENTCOMEND` 输出和扣费；保留后续等待作证。历史回看和重绘不能重复触发行动。
- **离线优先**。依 [A01 已执行上下文][a01] 区分原作、明确可补、沉默、拒绝及未知。只有明确获准且精确匹配的内容可补；不因没有打印就发请求。按 [A03 共享预算][a03] 区分未发送预留和已记发送意图；后者不是远端收据，崩溃后不猜用量、不自动重试，核有依据的用量再对账。创作、运行与恢复边界见[双层 AI][hybrid]。

早期[阅读原型][reading]、[地图][map]、[人物][people]与[逐项界面计划][ui-plans]保留重现细节。它们的局部限制只适用于各自样板；工作台连续修订按上文组合复验，不能用早期样板替换当前[客户端目标](CLIENT.md)。

## 从局部结果到整体验收

| 需要回答的问题 | 有哪些可复用材料 | 仍然不能得出的结论 |
| --- | --- | --- |
| 为什么导入作业超时？ | [B03 单作业分诊](../reports/B03_IMPORT_EVIDENCE.md)：分开编辑器导入、后续游戏和关停警告 | 日志旁证不能单独定位根因；重跑成功不抹掉首跑失败 |
| 同一天是否能复现，旧端是否一致？ | [W2 原创跨日][w2]与[H06 对拍][compare]分别提供轨迹和比较器。删除关键输入或替换为过期等待，不能仍判通过 | 原创样本自比不证明目标 B、跨端存读或完整 W2 |
| 作品能交给另一人维护吗？ | [K04 练习副本][panel] → [K06 隔离升级][pack] → [K08 交接证据](../reports/K08_AUTHOR_HANDOFF_PLAN.md)。核对角色、包版本、独立操作人与前后档案 | 自制包、模拟身份或目录恢复不是正式发布与真人交接 |
| 渲染、记忆与互动是否会越权？ | [作者渲染预览](../reports/AI_RENDER_PREVIEW_PLAN.md)、[A06 保存点](../reports/A06_BRANCH_MEMORY_PLAN.md)、[A07 二次确认](../reports/A07_NATIVE_INTERACTION_PLAN.md)。分别注入过期批准、保存后迟到记录和缺最终结果 | 预览不等于激活，保存回执时间不等于世界截止点，明确确认也不等于规则已结算 |
| 能否据此冻结协议或发版？ | [B06 样例评审][b06]仅向 [#2](https://github.com/EraTw-Next/EraTW-Next/issues/2) 提交问题。[D01 试装][stage]、[D02 逐卷空间](../reports/D02_RELEASE_PREFLIGHT_PLAN.md)、[Q05 同树核验](../reports/Q05_SAME_TREE_GATE_PLAN.md)各有不同前置 | 试装不证明回滚；单卷余额不能跨卷借用。清单一致不证明执行来源，OFF 不能替代 FULL |

## 维护这份对照

产品要求改对应总案章节；可复现步骤、反例与原始结果跟随其[方案版本][plans]和[报告版本][reports]。接手时对比当前 PR 与下列固定来源，只补新增差异。历史报告、测试夹具和生成数据不按 PR 数量复制。代码分支实际合入后，再把相应操作改为仓内路径并核对命令；不能只把链接中的版本换成 `main`。

[migration]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/CONTENT_MIGRATION_PLAN.md
[content]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/CONTENT_AI_GUIDE.md
[diff]: https://github.com/EraTw-Next/EraTW-Next/blob/240cf5f36c8f8247924d907a790f90cac6f942db/docs/reports/T21_LOCAL_DIFF.md
[publish]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/T15_AUTHOR_PUBLICATION.md
[recovery]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/ROUND4_AUTHOR_RECOVERY.md
[refresh]: https://github.com/EraTw-Next/EraTW-Next/blob/cf80c71c26ec435cb0eee8f1dd26c321b8d83481/docs/CONTENT_REFRESH.md
[refresh-plan]: https://github.com/EraTw-Next/EraTW-Next/blob/cf80c71c26ec435cb0eee8f1dd26c321b8d83481/docs/plans/CONTENT_INDEX_REFRESH.md
[backdrops]: https://github.com/EraTw-Next/EraTW-Next/blob/58a43acc14830e78aa5c39a0717e2c7a8d6b81d7/docs/LOCAL_BACKDROPS.md
[sprites]: https://github.com/EraTw-Next/EraTW-Next/blob/c89356f7c10767bd288f9ec569cfcd4fe265c117/docs/LOCAL_SPRITES.md
[gpu]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/RESOURCE_WORKING_SET.md
[play]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/NATIVE_PLAYABLE.md
[w1]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/W1_WORKBENCH.md
[river]: https://github.com/EraTw-Next/EraTW-Next/blob/d38fad903139adb2e6ede947ae2e8ea472dfeee1/integrations/gemuera/art/README.md
[h03]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/H03_NATIVE_INPUT.md
[h04]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/H04_NATIVE_REGION.md
[host]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/T13_NATIVE_HOST.md
[h07]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/H07_NATIVE_KOJO.md
[a01]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/A01_EXECUTED_CONTEXT.md
[a03]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/A03_SHARED_BUDGET.md
[hybrid]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/AI_HYBRID.md
[reading]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/READING_FIRST_SLICE.md
[map]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/W1_MAP_STUDY.md
[people]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/W1_PEOPLE_STUDY.md
[ui-plans]: https://github.com/EraTw-Next/EraTW-Next/tree/86d56d8fd13c8d4f455440259e31528068b315e1/docs/superpowers/plans
[w2]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/PRO01_W2.md
[compare]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/PRO02_COMPARE.md
[panel]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/PRO03_PANEL.md
[pack]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/PRO04_PACK.md
[b06]: https://github.com/EraTw-Next/EraTW-Next/tree/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/pro07-b06
[stage]: https://github.com/EraTw-Next/EraTW-Next/blob/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports/PRO05_STAGE.md
[plans]: https://github.com/EraTw-Next/EraTW-Next/tree/86d56d8fd13c8d4f455440259e31528068b315e1/docs/plans
[reports]: https://github.com/EraTw-Next/EraTW-Next/tree/86d56d8fd13c8d4f455440259e31528068b315e1/docs/reports
