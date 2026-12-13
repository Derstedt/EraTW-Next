# 07-B06 推送前验证记录

本记录只对应本 PR 文档/原创样例增量和固定 #137 源码，不是 public Schema 或原生游戏验收。
远端 CI 结果以 PR 中精确 head 对应的检查为准；本文件不借用历史 #137 绿灯。

## 来源重建

- 代码基准：`7d5ed067f6b590c5b9757f23d3bfe88395bb96f6`。
- 预期/重建 tree：`9c6ca5a91811881b8592a07f337518c3d3333e48`，相等。
- 取得方式：Review source evidence run `49103634414` / artifact `16671603770`。
- artifact ZIP SHA256：`2a1ba4866feebfb8b4dd1ee9d14b7adcc94fe0935c7b70eaeaeeb939dd594812`。
- artifact 的 checkout commit 是合成 merge `e6d9b77c7b63f128c004470f24ab853f61a1e4d8`；
  经 GitHub Git commit 元数据与本地 Git tree 重建确认与上述 head 同树。
- 本地验证仓库的导入提交仅用于保存 diff；不冒充远端源提交。
- 验证前该隔离副本 `git status --porcelain=v1` 为空。未触及他人工作树。

## 环境与未改基准

Linux，隔离 CPython 3.13.5，复用环境中已安装且符合现有锁的 Pillow 12.3.0。
新建无全局 site-packages 的 venv；仅链接既有 Pillow/PIL 原目录与其已安装库，
未联网安装或新增项目依赖，未改仓库解释器/锁文件。

初次默认 `/opt/pyvenv/bin/python` 启动报了环境附加的 spreadsheet warmup 异常。
当时 `tools/check_repo.py` 仍退出 0；全套 242 项退出 1：
`test_author_recovery.RecoveryTests.test_terminated_process_leaves_a_discoverable_recovery`
的子进程达到既有 15 秒 timeout，另有 2 项原 skip。其余测试没有新增失败。
这是任何本片文件加入前的基线结果，保留记录，不归因于本片。
隔离解释器下原树的全部 242 项在 4.853 秒内跑完，exit 0、240 通过/2 skip。
没有提高 timeout、删除断言或禁用这项测试；环境差异不等于已证明 timeout 的唯一根因。

## 专项实际执行

所有命令在仓库根执行，前缀均为干净环境的 `python -B`。

| 命令 | 实际退出码与观察 |
| --- | --- |
| `tools/check_repo.py`（未改基准） | 0；292 文件 |
| `-m unittest discover -s tests -v`（未改基准） | 0；242 方法、240 通过、2 既有 skip |
| `docs/reports/pro07-b06/verify.py` | 0；六份 JSON 可解析、原字节引用一致；不是 Schema |
| `docs/reports/pro07-b06/exercise.py` | 0；下述真实 Python 服务观察 |
| `-m unittest discover -s tests -p test_ai_execution.py -v` | 0；3 方法，原断言未改；native transport 明确为替身 |

`exercise.py` 的实际输出：
```text
EXPORT_ROUNDTRIP_OK two_labels=true stale_revision=conflict no_clobber=true
ACTIVATION_NOT_IMPLEMENTED exporter_accepts_both_nonempty_baselines=true
EXECUTION_GATE_OK missing_train_wait=unsettled same_text_without_spans=unknown
OFFLINE_CONSUMER_OK approved_literal=true late_generation=rejected native_actions=0
Python service checks passed; native/model are doubles; Schema/VM/cues: NOT RUN.
```

导出确实调用原 `Workspace.export` 并创建/读回临时 ZIP，不是模拟返回成功。
两个清单与各自 JSON 相同，原脚本字节不变；错误 revision 不产生目标，
已存在 ZIP 不被覆盖。两份不同 baseline 都能导出；没有假称激活负例已实现。

执行上下文练习调用原 `capture_execution`，复用现存 `Journal` 原创模拟日志；
缺训练等待返回 `AuthoringError.code=unsettled`，相同 literal 去掉 spans 后为 unknown。
批准库由原生成草稿/approve 流程建立，生成器仅为内存 GeneratorStub；
离线消费者通过原 HybridRuntime 查库，真实 `read_reviewed_supplement` 接受文字、
拒绝晚到 generation。没有 native action；没有运行模型、联网或原生解释器。

检查器自检在临时复制的 samples 上运行，不修改仓内正反例：
- 损坏/截断 JSON：exit 1 / JSONDecodeError。
- 重复对象键：exit 1 / ValueError。
- NaN：exit 1 / ValueError。
- 改坏原创字节摘要：exit 1 / ValueError。
- 缺一份样例：exit 1 / ValueError。

这些是检查器反例；六份合法的正反样例依然应解析成功。
它们不是 JSON Schema 的正反测试，也不是业务激活/演出执行结果。

## 最终树复验

提交前再次运行仓库检查、全套既有测试、两个专项脚本和 diff 检查。
最终实测结果附在本节末尾；未执行不写 PASS。
所有新增文件必须只位于 `docs/reports/pro07-b06/`，没有旧文件 diff。
两份原创 `.erb` 沿用已有 `-text` 属性保留字节，不改根配置。

## 未运行/不授予的事项

没有本地 .NET/Godot/原生 VM、Windows、物理 GPU、真实旧端或目标 B 验收。
没有正式 Schema 可验证，未定义规范化/锚点算法，也未实现 mod 激活/cue 执行。
许可、维护者批准与下游签收未由本片替代；不自动合并，不关闭 #2。
新增 Python 练习是人工可复验入口，不修改/伪造 CI 状态，也不称 CI 自动执行了它。

### 最终实测汇总

- `python -B tools/check_repo.py`：exit 0，305 文件。
- `python -B -m unittest discover -s tests -v`：exit 0，242 方法，240 通过、2 skip；4.815 秒。
- `python -B docs/reports/pro07-b06/verify.py`：exit 0，六份 JSON 与字节引用通过。
- `python -B docs/reports/pro07-b06/exercise.py`：exit 0，输出与上节一致。
- `git diff --cached --check`：exit 0，无输出。
- 写集：13 个新增文件，均在本目录；无旧文件修改。
- 两项继承 skip：Windows 专用文件占用语义；需显式 ERATW_LARGE_EXPORT=1 的 >4 GiB 回归。
  没有将 skip 算通过；后者由既有 CI 的独立步骤运行，不改其门禁。
