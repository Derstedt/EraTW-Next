# A03：创作与运行共用预算预留

任务 #99，堆叠于 [A01 事件接入](A01_EXECUTED_CONTEXT.md) / #90。
本片不改变原 VM、口上优先级、原生输入权限、公共 Schema 或客户端视觉。
计量是本机同一付费账户的协作约束，不是游戏存档或剧情记忆。

## 接入一次，所有请求共用

先在**不随游戏读档、回滚或作品包复制**的本机私有目录配置账本。目录需存在。
同一付费账户的编辑器制稿、运行演出、已获准的行动提议，必须使用同一文件及
同一 `account`。账户标签由受信本地配置指定，不从 API Key 哈希、模型名、
路由 URL 或游戏角色推断。不同 API 路由仍可能属于同一个付费账户。

```sh
python -m tools.ai budget-configure --database .local/account-budget.sqlite --account personal-main --expected-revision 0 --window-seconds 86400 --max-calls 20 --max-input-bytes 1048576 --max-output-budget 8192
```

在原有 `tools.ai serve` 启动参数后，同时增加：

```text
--budget-database .local/account-budget.sqlite --budget-account personal-main
```

原有 `bake`、`narrate`、`decide` 都经同一个 `HybridRuntime._ask` 预留。
网络、私有内容外发、自动补空和 NPC/玩家行动仍分别授权，配置预算不授权它们。
旧的 `--max-calls` / `--max-output-budget` 仍是当前进程的额外上限；
账户和进程限制同时生效，取更严格的结果。

没有传共享参数的旧调用仍保持 #45 的**单进程**语义。JSONL `status` 的
`shared_budget` 此时为 `null`，不能显示为“共享账户已保护”。
面向付费账户的产品接入必须统一配置这两个参数，不能给不同进程各配一份账本。
配置过的账本缺失、忙、格式错误或不可写时会拒绝外发，不静默退回单进程上限。
这不是防范有权限修改代码/数据库的恶意本机用户的安全系统，也不是多机账本。

## 单位与时间窗

- `max_calls`：每个固定账户时间窗允许的请求尝试数。
- `max_input_bytes`：该窗已发送或预留的完整规范化 HTTP JSON 请求体 UTF-8 字节。
  不是输入 token；不把它乘上未经验证的价格作为硬货币上限。
- `max_output_tokens`（CLI `--max-output-budget`）：发送前按本次提供商配置的
  `max_output_tokens` 占用，返回后以可校验的已报告 output 结算。
  请求上限不是远端必然遵守的证明；报告超过预留会完整记账并标出 overrun。
- 新账户按 Unix 时间固定分窗。更改时长不重开当前窗口，从既有窗口结束后生效。
  小幅时钟回退被持久 `last_now` 限制；本机时钟仍是信任边界，不宣称对抗任意跳时。
- 未确认请求跨窗继续占用，不因读档、服务重启或进程消失而自动释放。

`input/output/cached/written` 保留提供商上报的计量，未知值为 `null`，不是零。
`billing: "unverified"` 明确表示没有经过实际价格与账单核对。
本片限制次数、实际请求字节和已知输出预算；没有真实云模型、货币费用、
缓存读写折扣或代理路由等价性验收。

## 状态、检查与恢复

```sh
python -m tools.ai budget-status --database .local/account-budget.sqlite --account personal-main --first 0 --limit 50
```

返回中央配置 `revision`、当前窗口、`charged_or_reserved` 汇总和分页 `records`。
分页按不可删除的插入顺序，`next` 是下一页起点；记录会显示任务、
不透明会话关联摘要、请求字节、输出预留/计量和状态。
这些不是存档分支锚点，也不含提示词、口上、API Key、端点或原始存档。

| 状态 | 含义与处理 |
| --- | --- |
| `reserved` | 发送标记尚未提交。取消会阻止随后发送，可释放预算。 |
| `sent` | 发送意图已持久化，**不证明远端已收到**。崩溃可能发生在实际联网前后，不能猜作免费。 |
| `unknown` | 返回/送达或 input/output 计量不完整；保留未知部分的预留。 |
| `settled` | input 和 output 已有计量；不是官方货币账单确认。 |
| `cancelled` | 未发预留已取消，不再占额；重复取消幂等。 |

只在本机操作者入口取消明确未发的记录：

```sh
python -m tools.ai budget-cancel-unsent --database .local/account-budget.sqlite --account personal-main --reservation <receipt-id>
```

已标记发送的记录不能用该操作“退款”。获得可核对的提供商计量后，
在私有 JSON 文件中填写 `input`、`output`，以及已知的 `cached`、`written`
（未知保持 `null`），再按精确 receipt 对账：

```sh
python -m tools.ai budget-reconcile --database .local/account-budget.sqlite --account personal-main --reservation <receipt-id> --usage .local/verified-usage.json
```

同值重入不重复扣/退，已知计量不能被不同值覆盖。不要让模型生成“估计 usage”
后运行此命令，也不要因没有回复就填全零。确认未发生费用但缺乏计量的个案，
仍需人工核查；没有提供删除/重置历史的捷径。

调整中央限制前先读 `revision`，将上面的配置命令中的
`--expected-revision 0` 改为当前修订。两个操作者并发修改时只允许一个成功；
失败方重新读取并判断，不自动覆盖。限额更新保留既有消耗，
降低额度可阻止已预留但未发的请求。数据库不随游戏保存/载入被覆盖；
删除、还原旧账本或另起账户会破坏共同额度，属于明确的管理操作，不是正常恢复。

## 给客户端与作者服务

收到 `shared_budget` 表示额度不足；收到 `shared_budget_unavailable` /
`shared_budget_format` / `shared_budget_unconfigured` 表示协调不可用。
均保留原生/本地回退，不自动重试、不换账户、不代答原生输入。

每次确实创建预留的结果携带 `budget` receipt。在等待模型期间，
同一账户的其他进程已经能看到占额；不是回包后才汇总。
晚到回复即便被 A01 的 guard 丢弃，也照实记入计量。审核库命中和经典/
离线模式零请求；经典和离线甚至不读取可选预算文件。

SQLite 的锁只覆盖短事务，绝不跨 HTTP。账本操作放在既有 worker/侧车，
不放 Godot 帧回调。检查/管理命令也不暴露为模型可调用的 JSONL 操作。
UI 面板布局、启用引导和费用展示仍交 dot/NOVA；本后端不自动打开 AI。

## 最短验证与证据层级

```sh
python -m unittest discover -s tests -p "test_ai*.py" -v
python tools/ci/hybrid_ai.py .local/gemuera
python -c "from pathlib import Path; from tools.ci.kojo_trace import run; run(Path('.local/gemuera'), exercise_ai=True)"
```

第一条的 `A03_LAST_ALLOWANCE` 用真实两进程/loopback HTTP，但原生端是协议替身。
后两条需要按已有装配文档准备固定 gEmuera/Godot，运行真实 VM：
前者在实际结算后等待点让制稿与演出竞争最后额度，保留原生数值与作者回写恢复；
后者保留 H07 七路径、已审离线复用及真正 restart/LOAD 后的迟到拒绝，
并检查账本没有被回档退款。没有公共私人语料，不运行用户上传的 EXE。

[审查与结果](reports/A03_BUDGET_REVIEW.md)、
[原失败基线](reports/A03_BUDGET_RED.md)。精确 CI 结果以关联 PR 的最终 SHA
和实际步骤/产物为准，不能拿上一片或上一提交的绿灯替代。
