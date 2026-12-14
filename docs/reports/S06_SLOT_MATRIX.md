# S06 · 逐槽素材选择与异常回退矩阵（#217，R1）

这是给 Q02 的离线核对工具，不是美术签收、发包许可、舞台或新公共协议。主线 `d0d4989` 无候选导出器；按 [#32 背景](https://github.com/EraTw-Next/EraTW-Next/blob/58a43acc14830e78aa5c39a0717e2c7a8d6b81d7/tools/content/backdrops.py)、[#41 立绘](https://github.com/EraTw-Next/EraTW-Next/blob/c89356f7c10767bd288f9ec569cfcd4fe265c117/tools/content/sprites.py) 和同头 `benchmark_sprites.py` 的字段读内存快照，不再实现解码器。计划与认领在 Issue；撤回即停用该工具，无持久化写入。

## 三种分母分开交

1. **定义**：[历史复核](https://github.com/EraTw-Next/EraTW-Next/blob/c89356f7c10767bd288f9ec569cfcd4fe265c117/docs/reports/LOCAL_SPRITES_REVIEW.md) 记载 ERA 8794/8933，引用问题 98、越界 40、坏图 1；139 项含 43 个可选定义。另一个来源 4254/4254。仅为旧报告，未拿本轮输入重跑。`strict_matrix(inventory, audit)` 用事前冻结的 `{来源: (归档 SHA256, 定义总数)}` 对照该版本 `audit.json`，按来源、描述符路径摘要和条目逐项留码、可选性与处置。表未读全、版本不符、丢行、重号或统计对不上就阻塞，不能改小分母；无摘要的目录不适用。未知失败留待查。摘要不证明授权，也不能用汇总数还原逐条证据。
2. **槽×状态**：按 [CLIENT](../product/CLIENT.md) 在已获准观察值上冻结唯一 `Target` 清单。`slot` 带命名空间和舞台位置；`state` 为当前角色/服装/姿态/表情/遮挡组合，背景为已知观察键 `observation` 下实际值。无绑定证据不猜，留空资源退文字。`roles` 固定层序。每套 `SetReview` 仅一个包和来源，逐层列角色、导出别名与事先审核的 `fingerprint(entry)`。绑定人、画风组、分辨率/锚点/构图和裁切评语来自美术，不由代码评分。首选、显式有序备选、兼容默认分别填入；未登记的新作者不会自动启用。不要从待验包重新生成审核指纹。
3. **槽×套系**：`evaluate(targets, packages, decoded, rights)` 在每行的 `attempts` 保留所有备选检查，即使首选已通过。`packages` 是包 ID → 文件名 → 字节；仅使用授权的可信快照，非任意外部包解析入口。`decoded` 是独立解码回执，PNG SHA256 → 实际宽高，失败为 `None`，缺证不通过。`rights` 为 B02 外部台账投影，键 `(包 ID, 来源, 审核条目指纹)`；仅 `cleared` 进入发行候选比较，`local-only` 限显式 `private=True`，未知、未核和拒绝均不可选。此工具绝不授予再分发权。`preferred_passed / targets` 只算首选，备选、默认和文字另列。清单和授权、审核回执由调用方独立冻结，不能把工具输出当输入背书。

| 反例或变化 | 应见记录与处置 |
| --- | --- |
| 首选缺当前微笑层或某帧文件 | `resource`，核引用与歧义；整套换备选，另一背景槽不变。补回后同一清单自动恢复，不写玩家偏好 |
| PNG 字节损坏、解码失败或没跑 | `image` 隔离原件，不自行修图；`decode-not-run` 要求补证 |
| 源矩形越界或透明补边 | `bounds`，交美术核裁切；派生不冲销严格失败。负目标偏移不是越界 |
| 来源、依赖、帧序、时长、构图版本变化 | 原审核指纹失效，重新审核。成套失败不能借另一版本补层；同图两帧不合一 |
| 默认也不合格 | `text`，无层、不阻塞文字、不更改 VM。无降级可用不从目标清单删行 |

## 复跑与余项

在仓库根用 `python -B -m unittest discover -s tests -p test_slot_matrix.py -v`。见 [原创最小输入](../../tests/test_slot_matrix.py)：构造单像素 PNG 和模拟的清单、解码与许可回执；只验证决策、字节核验和分母，不是实际导出或实机播放。交 Q02 时仅传脱敏统计，原始回执与素材留本地；另按 [VERIFY](../product/VERIFY.md) 记录候选 SHA、七列证据与未测项。仍缺同树 S05、B02、全量绑定/异常逐行实证、双来源整体风格人审、V5 实机时序与像素对照，不能签整卡。
