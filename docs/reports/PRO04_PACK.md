# PRO04 · K06/W3 隔离作品包预演、升级与回退

范围：仅 04-K06 隔离原型，关联 [#143](https://github.com/Derstedt/EraTW-Next/issues/143)。不是生产安装器，不关闭 K06/W3 父卡。默认只读；写入必须显式 `--experimental-write`。未获得独立人类代码审查，不合并或发行。

## 委托、基准与短 Plan

上一轮已交本地三文件补丁与七点 Plan。用户在读交付后明确要求补足运行前置、继续本片并实际提交 PR；本轮按这一限定委托交 Draft，不把它当公共契约、生产安装、其他任务认领或独立人审的批准。#143 记录施工范围，不改其他负责人的状态，不把会话代号作为新增 DRI 配额。

- 代码基准：#137，`7d5ed067f6b590c5b9757f23d3bfe88395bb96f6`，tree `9c6ca5a91811881b8592a07f337518c3d3333e48`。2026-12-13 续作核验 `feat/nova-w1-empty-route-panel` 仍为此 SHA；不追随后继移动分支。
- 计划基准：#44 `2fd7c48224f350a7aefc2094c008f9fcacfb73e3` 的 CREATION、WORK/K03/K06/K08/Q04、VERIFY/V6/V7。重读 AGENTS、SOP、编辑/验证/交接技能与 #2/#17 最新评论；未找到 K06/pro04/pack_preview 同题 Issue/PR。
- 直连 git 的 DNS 失败，退出 128。源码取自已有 review-source 工件：run `49103634414`、artifact `16671603770`、外层 ZIP SHA256 `2a1ba4866feebfb8b4dd1ee9d14b7adcc94fe0935c7b70eaeaeeb939dd594812`。工件 checkout 为 merge `e6d9b77c7b63f128c004470f24ab853f61a1e4d8`；恢复 292 个文件后 `git write-tree` 与固定 head 的 tree 完全相同，未把 merge SHA 冒充 head。
- 独立分支：`feat/pro04-pack-preview`；Draft base 为匹配固定快照的 `feat/nova-w1-empty-route-panel`。远端提交以真实 `7d5ed067...` 为父，不上传本地归档锚点，不把堆叠历史提向 main。

延续 Plan：核对原导出/发布/恢复链 → 默认只读完整预演 → 新临时根内 v1→v2→v1 → 原创实际导出及关键故障 → 三文件自审与完整回归 → 一个 Draft、精确 CI → Snow/K04/K08 交接。CI 状态与最终 SHA 在 #143 关联 PR 回填，本文本地结果不冒充远端结果。

## 实际写集与复用

仅新增 `tools/authoring/pack_preview.py`、`tests/test_pack_preview.py`、本报告。原 292 个文件零修改；Workspace、现有 `__main__`、publication、recovery、file_lock、Schema、玩家、CI、共享装配器、根配置和上游均未改。无新依赖。

真实调用链：`Workspace.export` → 验证完整 ZIP → `publication.publish_new` 无覆盖发布完整版本目录 → `Workspace.apply` 切换实验选择文件。沿用 revision、OS 文件锁、displaced 内容与恢复记录；没有另写发布算法、解释器或通用包管理器。

全部样例为原创中性文字。用户的两个游戏归档没有打开、解包、执行或外发；没有私有游戏、字体、存档、密钥或云 API 输入。

## 清单含义与拒绝规则

只消费原生产者的五字段：`format`、`baseline`、`author`、`license`、`files`。格式为 `eratw-next-authoring-draft`；`files` 是完整相对路径到原文件 SHA256 的映射，不是补丁前像。baseline 是作者填写的不透明声明，与调用方独立给定的 `--baseline` 精确比较，不是目标 B 或游戏指纹。author/license 是声明，不证明身份或分发权。

预演列每份文件的新增、删除、修改、不变及前后摘要，并列元数据差异与适用理由。`applicable_to_experiment` 只表示本临时实验的字节和声明检查通过。依赖、来源授权、旧档兼容、稳定作品身份/语义版本、运行兼容均为 `unknown`。这些是工具报告字段，不写回 manifest；未来未知清单字段先拒绝，不能无声忽略必需语义。

完整验证成员集合、CRC、文件摘要和 ZIP 摘要。不完整包、额外成员、重复 JSON 键/ZIP 成员、文件目录冲突、大小写/Unicode 别名、绝对/越界/反斜杠/Windows 保留路径、内务目录、链接/特殊文件、加密、未知压缩、坏 UTF-8 文件名、坏 CRC 与截断均拒绝；不略过文件后报成功。保留版本的 ZIP、解压树、额外目录和硬链接也在选择前重验。

小作品预算：ZIP ≤64 MiB，总展开 ≤64 MiB，manifest ≤1 MiB，成员 ≤2049。超限明确拒绝，不截断；这不修改原导出服务的 ZIP64 能力，也不是总内存峰值保证。

## 写入、冲突与中断边界

默认 `preview` 与 `status` 不创建锁、缓存、恢复材料或目标目录。使用 `python -B`，避免解释器自行写 bytecode 缓存。

`create` 不接收安装目标，仅通过 `tempfile.mkdtemp` 创建独占实验根。后续只接受该临时根，不接纳作者目录或现有安装。`versions/<ZIP SHA256>` 保存原 ZIP 与原成员字节；完整版本发布后才改 `selection.json`。不执行包内脚本、不读写玩家档、不接启动器。实验标记不是安全凭证，不防御有任意本机写权限的恶意进程。

每次写入需已审的包 SHA256 与当前选择 revision；每次选择生成新代次，v1→v2→v1 后旧确认也无效。回退恢复原版本字节，不把收据代次倒回。现有目标拒绝覆盖；已暂存的完整包可显式 `rollback --to` 选择，不自动重试。

外部不合作写入仍可能造成 `write_uncertain` / `conflict_after_publish`，保留原服务恢复材料，不声称文件系统 CAS。进程退出后可重新取得 OS 锁，不手动删除锁文件。文件刷盘/目录发布不等于跨文件断电持久事务，不能按错误退出推断磁盘从未变化。

## 本机实测与真实红例

2026-12-13，Python 3.13.5 / Linux x86_64。以下均为实际文件系统或进程结果，非 VM、旧端对拍或实机游戏兼容证据。

| 命令/步骤 | 退出码与结果 |
| --- | --- |
| 恢复上一轮补丁后完整 unittest | 0；256 项，254 通过、2 既有跳过 |
| 补坏文件名反例，修复前专项 | 1；坏 UTF-8 文件名导致原始 UnicodeDecodeError 与 CLI 堆栈，确实复现 |
| `python -B -m unittest discover -s tests -p test_pack_preview.py -v` | 0；15 组全部通过，15.611 s |
| `python -B tools/check_repo.py` | 0；295 文件 |
| `python -B -m unittest discover -s tests -v` | 0；257 项，255 通过、2 既有跳过，26.636 s |
| `python -B -m tools.authoring.pack_preview --help` | 0 |
| 仓外原创 CLI 回放 | 0；13 条子命令，各有 argv/stdout/stderr/退出码 |

两个本机既有跳过：Windows 共享旧句柄；需要 `ERATW_LARGE_EXPORT=1` 的 >4 GiB 导出。均未计为通过。本轮没有放宽或删旧断言。已有 CI 将显式跑 ZIP64 与 Windows，而不是由本机跳过推断通过。

本轮仅补一组跨进程完整 CLI 流程，并在原损坏 ZIP 分组加入中央目录/本地头两种坏 UTF-8 名字。实现只在 ZIP 读取边界增加 UnicodeError 的受控拒绝，不使用替换字符或猜编码。依据 [Python 3.11 zipfile 文档](https://docs.python.org/3.11/library/zipfile.html#zipfile.ZipFile)：文件名编码由头部 UTF-8 标志决定，不能用容错解码改写包名。

历史失败保留：首次仓外证据脚本缺仓库 import path，修正脚本后通过，不改生产导入机制。本轮一次组合执行超过容器单次调用时限；未提高任何测试/CI 超时，拆成单独执行后上述完整套件通过。首次损坏名红例日志保留，不抹成从未失败。

### 实际 CLI 与字节结果

默认预演、创建、升级、回退、status 均退出 0；缺写入开关退出 2；错基准退出 1；过期选择、缺一份 ERB、旧 revision 回退均退出 2。预演为新增1、删除1、修改1、不变1。

```text
v1 ZIP: 4b4f3d61579fb4167cd56ed8d5dff8b5de65181c2c9d306ddd88c04a36a861d0
v2 ZIP: 2ba024b8012dd868cb17479aeaf5b2e491ce39a224b5e64bfae4e3ca109e4442
v1 scene: 946fc399f7e2705a98079aa81deb8f10858d2e8310d1bbf3116476bd041c9b03
v2 scene: dd4edcc64302cc4ca7385a711e370587ae14ec65b5cd9b733b7a302eff12dddd
restored: 946fc399f7e2705a98079aa81deb8f10858d2e8310d1bbf3116476bd041c9b03
```

源目录和两版本树逐文件字节快照一致；UTF-8 BOM/CRLF、Unicode 修改及未改 UTF-16LE/BOM 保留。成功包由真实 Workspace.export 生成；只有失败反例制作损坏副本。

实际子进程分别在暂存中、完整目录发布后、选择交换后 `os._exit(73/74/75)`。前两次仍选完整 v1；最后一次选完整 v2，完整 v1 仍可读。三次均经正常 rollback 回到 v1，不删锁。ENOSPC/EACCES/目标竞争/EIO 是故障注入，不冒充真实磁盘满/Windows ACL/断电。选择 EIO 沿原服务报 uncertain，保留双方和记录。

## 从精确提交复验

在独立干净工作树检出本片 PR 的精确 head；不要把整条堆叠链合入 main。Python 3.11+ 标准库足够，不需要 Godot、.NET、pip、私包或 API Key：

```sh
python -B -m tools.authoring.pack_preview --help
python -B -m unittest discover -s tests -p test_pack_preview.py -v
python -B tools/check_repo.py
python -B -m unittest discover -s tests -v
```

上述专项已包含真实原服务导出、独立子进程 CLI 全流程及三处进程中断。Snow 在 Windows 从同树执行即会使用 Windows 原生发布/替换与锁适配器；Linux 链接专项在 Windows 明确跳过，Windows reparse/junction/ACL 和 API 部分失败仍另列未验。

需要手工查看两份包时，从仓库根执行以下 Python（PowerShell 可存为仓外脚本再 `python -B <脚本>`；不写入已有作者目录）：

```python
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "tests"))
sys.path.insert(0, str(Path.cwd()))
from test_pack_preview import export_original, BASELINE
root = Path(tempfile.mkdtemp(prefix="pro04-manual-original-"))
v1, v2 = export_original(root, 1), export_original(root, 2)
print(json.dumps({"source_root": str(root), "v1": str(v1), "v2": str(v2),
                  "baseline": BASELINE}, ensure_ascii=True))
```

用本次输出替换路径与标签；包 SHA256 取 preview，选择 revision 取本次 preview/status，不复制旧收据：

```sh
python -B -m tools.authoring.pack_preview <v2.zip> --against <v1.zip> --baseline <标签>
python -B -m tools.authoring.pack_preview create <v1.zip> --baseline <标签> --expected-package <v1包SHA256> --experimental-write
python -B -m tools.authoring.pack_preview preview <v2.zip> --lab <新实验根> --baseline <标签>
python -B -m tools.authoring.pack_preview upgrade <新实验根> <v2.zip> --baseline <标签> --expected-package <v2包SHA256> --expected-revision <当前revision> --experimental-write
python -B -m tools.authoring.pack_preview rollback <新实验根> --to <v1包SHA256> --baseline <标签> --expected-revision <升级后revision> --experimental-write
python -B -m tools.authoring.pack_preview status <新实验根> --baseline <标签>
```

0 是限定操作成功，1 是基准不适用，2 是输入/权限/冲突/IO 拒绝。1/2 不保证磁盘没变化：遇 uncertain 或发布后冲突先查看原 `Workspace(lab).recoveries("selection.json")`，按原服务显式恢复，不无条件重试。

## 接收、风险与撤出

K04：输入仍是 `Workspace.export(entries, destination, author=..., license_id=..., baseline=...)` 的 ZIP。entries 使用每个文件的当前 revision；ZIP SHA、文件 SHA、选择 revision 三者不可互换。不需要 03 面板或新 API。作者内部备份/恢复记录、原游戏、存档、端点不进包。

K08：此输出只能作为待审完整性/差异附件；权利链、身份、依赖和存档影响未知仍走原投稿审查。没有自然触发、正式安装、旧档往返或新作者独立接手证明，不能以预演成功放行作品。

未闭合：正式契约/H05、真实游戏/旧端、断电持久性、更多文件系统、恶意本机隔离、多包依赖/同槽冲突、角色复核、非作者/Snow 签认与独立人审。CI Windows 不等于 Snow 实机/新人验收；不声称整个 K06/W3 完成。

撤出：省略本片提交或在独立干净树撤三个新增文件即可，生产消费者从未接入。停止试验进程后仅清理本次记录的 source_root/lab；不以通配符清理系统临时目录。不确定时先保存 `.eratw-next/recoveries` 和完整 versions，勿删锁或覆盖玩家目录。其余任务和原件不受本片影响。
