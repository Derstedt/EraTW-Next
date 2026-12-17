# D02 — 候选制品身份与逐卷空间预检

> 候选记录，非主线实装。命令、相对路径与结果仅按原分支及文内指定的测试基线解读，不能替代[整体验收](../product/VERIFY.md)。 [#200 原稿 · 736bbb7](https://github.com/EraTw-Next/EraTW-Next/blob/736bbb7bca7a040a7af1a7330eaa4bff990ee8a2/docs/reports/D02_RELEASE_PREFLIGHT_PLAN.md)

关联 [#199](https://github.com/Derstedt/EraTW-Next/issues/199)。整卡仅一份 Draft PR，基准候选 86d56d8。没有 Q05 和 D01 正式签认之前，不制作或放行正式 RC。参照 [#44](https://github.com/Derstedt/EraTW-Next/pull/44) 的 RELEASE/D02 与 VERIFY/V9。

## Plan / 施工前复核

1. 增加只读验收命令。用调用者给出的已冻结源码树 SHA 和当前制品的实际 SHA256 核对一份局部发行计划。计划不是签名或构建来源证明，不从制品名推断授权。
2. 四阶段明确下载、暂存、切换和回滚中同时存活的新增文件；角色目录映射实际卷。复用现有只读测量，按分配单位估算，合并同卷目录但绝不合并不同卷余额。任一阶段、测量或重要目录缺失都不能预测通过。不得将删除既有程序或玩家档预支成可用容量。
3. 用原创文件验证同卷别名、安装卷足够但备份卷不足、未知及非法数量、错树和错制品、不落盘；Windows 真实多卷与干净机安装本轮不测。据实报告而不是宣称发布通过。
4. 对照 D01：原工具只验证开发试装的目标复制卷；本工具不改其启动、工作流、组装或报告。拒绝执行任何制品，拒绝拿模拟值冒充磁盘实测，也不将一次成功空间预检称作安装、升级或退回成功。

## 可执行入口和限制

从仓库根运行 `python -m tools.release.preflight PLAN.json ARTIFACT --expected-tree TREE --download DIR --staging DIR --install DIR --backup DIR`，可加 `--cache DIR`。目录须已经存在。计划由操作者明确给出 v1、`source_tree`、`artifact_sha256`、每卷预留字节 `reserve_bytes`、`phases`（download、stage、activate、rollback）。每阶段以目录角色对应**仍占空间的新增文件**的字节数数组；块取整按文件计算，目录与其他开销纳入明确预留。下载阶段大小不得小于当前制品，回滚阶段必须同时说明安装与备份量。零大小/未分配角色仅在确知没有新增使用时声明，不用减去旧安装。

退出 0 只表示当前测量可容纳给出的显式估算；3 表示任一卷不够，2 表示证据不完整或不匹配。目录映射同卷时需同时计入；备份卷有缺口时安装卷余额不能抵扣。这个检查不制造制品、验证签名、自动发现遗漏项、复制/安装、删原档、执行包或证明升级回滚；最终候选冻结和真实两卷验证仍须完成。
