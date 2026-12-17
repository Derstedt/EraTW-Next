# K08｜作者交接的只读取证与隔离演练

> 候选记录，非主线实装。命令、相对路径与结果仅按原分支及文内指定的测试基线解读，不能替代[整体验收](../product/VERIFY.md)。 [#202 原稿 · 057c3ab](https://github.com/EraTw-Next/EraTW-Next/blob/057c3ab43ed0bc083cd6666303f40b899c3a90c3/docs/reports/K08_AUTHOR_HANDOFF_PLAN.md)

依据 #44 CREATION 的投稿→角色复核→候选→升级→撤回/保档；认领 [#201](https://github.com/Derstedt/EraTW-Next/issues/201)，候选 86d56d8。一张卡只开一个 Draft。

1. 复用 Workspace.export 与 K06 本地 lab；准备同一个原创角色事件两个版本，不使用未授权游戏内容。退修改稿后只让第二个操作者按记录升级，再选回旧版本。
2. 只读验收命令把每步绑定到正确的包 SHA 与角色角色标签，保留候选正负场景及许可证据；用实际 lab 最终状态与早晚演练档字节核对，不只听“退回了”。拒绝错误版本、角色不独立、证据缺失/损坏或档变动。
3. 先写上述真实命令反例和两个原创包的实际 K06 路径；定向、全量、Bootstrap、自审和同一 Draft PR 交接。若没有 Windows 实机、独立真人与真实游戏，明确标未测，仍非完整 K08。

设计复核：不新建市场/发行服务，不用包内自报许可证明授权，不把合成角色标签当独立真实人审；不主动联系作者、不签发、不写输入 ZIP、原稿或档案。工具只验证记录、摘要和现有 lab 一致，证据文件里的陈述仍须人工核实；没有真人和真实 K06 安装时不晋级。

### 复跑

```text
python -m tools.authoring.author_handoff RECORD.json OLD.zip REVISED.zip LAB PROOFS BEFORE.sav AFTER.sav
```

记录格式是本地实验 v1：`version`、`baseline`、`authors`（author/reviewer/maintainer 三个稳定标签）、按工具 `STAGES` 排列的 `stages`（每项 step/role/package/evidence_sha256）、`save_sha256`。每步提供 `PROOFS/<step>.txt` 的本地原始证据；包括许可、正向与负向触发，审查者需自行核对实际内容。存档参数只用两份独立授权的演练副本，不能直接用同一玩家档。工具不输出证据内容、不写任何文件。缺任何输入、包摘要、当前选择、保留修订或档案摘要的检查都会拒绝；成功只表示本地记录一致，`release_authorized` 恒为 false。

使用项目已有原创日文/中文测试包导出路径生成两个真实 ZIP，调用 K06 create→upgrade→rollback，另进程通过 CLI 读相同证据。实验角色标签不是真人，保存标记是原始夹具字节，不算玩家存读档。正式 K05/K06/K07 适配、许可/真作者、两位真实角色复核与 Windows 操作路径仍未验收。
