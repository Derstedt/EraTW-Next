# Round 4：作者冲突恢复、完整差异预览与原生组合验收

关联 #17、#15、Draft #18；原任务目录对应 T12/T13/T14/T16/T20。
本轮在独立分支组合 #14@3bfde766 与 #16@74c6e4b；两者的父提交保留。
不改 main、T05/#12、#1/#2 的认领或公共 Schema。这里的 JSON 操作仍是内部作者服务。

## Plan 与两轮设计复核

施工前完整 Plan 在 #17。第一轮否决第三次 hash 校验、盲目自动重试和自动回滚：
它们不能构成文件系统 compare-and-swap，并可能覆盖另一位作者更晚的写入。
第二轮否决删除完整差异预览、限长截断、大文件不支持，以及通用事务数据库。
采用小型系统调用适配、单文件恢复记录、协作锁和精确范围差异；不建立通用事务系统。
模型重新读代码和构造反例是实施者自审，不是另一名工程师的独立批准。

## 写回与恢复：实际保证

正常写回仍先校验 revision、字节范围、编码和 expected 文本，再保存原始快照。
临时内容完成并 fsync 后，在目标目录所在文件系统建立私有恢复目录：
`<目标父目录>/.eratw-next/recoveries/<recovery_id>/`。
这里不是新游戏存档，也不是网络服务。

- `proposal.bin` 是提议内容的独立副本；即使随后有人覆盖工作文件，提议仍可检查。
- `intent.json` 在系统替换前写入，包含文档、预期和提议 revision。
- Linux 通过 `renameat2(RENAME_EXCHANGE)` 交换名称，`candidate.bin` 成为实际被换下的文件。
- Windows 通过 `ReplaceFileW` 的备份参数保留实际被替换的 `previous.bin`；使用扩展路径处理长路径。
- 替换后核对实际被换下的内容和当前工作文件，再写 `result.json`。

**这不是 CAS。** 外部程序恰好在最后校验之后修改源文件时，本次提议可能已经发布。
服务返回非零退出码和 `conflict_after_publish`，并明确 `publication: performed`，
不会假称磁盘没变；实际被换下的外部内容和提议均保留，可显式选择恢复。
系统调用或回执失败返回 `write_uncertain` 与恢复 ID；Windows 部分失败也可能移动了名称。
服务不自动回滚、不自动重试，也不立即删除成功写回后保留的旧文件：
外部程序持有的旧句柄仍可能继续写入该文件，查询时重新计算其当前 revision。

## 人工与 AI 使用同一个接口

运行：`python -m tools.authoring --workspace <作者工作区>`，stdin 为一个 UTF-8 JSON。
`apply`、`restore`、`recover` 还需要显式 `--allow-write`。
原成功字段继续保留，新增恢复 ID；错误仍是 `ok:false/error.code/message`，增加可选 `details`。
调用方遇到发布后冲突必须刷新文件和恢复记录，不可显示“保存失败所以内容没有改变”。

```json
{"operation":"recoveries","path":"ERB/SCENE.ERB"}
```

结果包含 `records` 和 `errors`，不能把存在错误的列表当成“没有历史”。
每个记录返回现存的 `materials`、其 SHA256/大小以及旧文件是否在回执后又被修改。
从列表中选择确切 ID、材料名和 revision，再读取：

```json
{"operation":"read_recovery","path":"ERB/SCENE.ERB","recovery_id":"<列表返回的32位ID>","material":"<列表中的材料名>","material_revision":"<材料SHA256>"}
```

返回 base64 原始字节和 revision；可解码时另有 text/encoding，不可解码也不丢原始内容。
恢复时同时提交刚读取的当前工作文件 revision 和选定材料 revision：

```json
{"operation":"recover","path":"ERB/SCENE.ERB","expected_revision":"<当前文件SHA256>","recovery_id":"<列表返回的32位ID>","material":"<选中的材料名>","material_revision":"<材料SHA256>"}
```

只有确实选择恢复一个缺失的工作文件时，才用 `expected_revision:"missing"`。
重建使用不覆盖发布；期间其他程序创建同名文件会冲突，不会覆盖它。
现存文件恢复本身也走保留实际 displaced 内容的路径；恢复时再发生竞争同样可见。
恢复材料的命名依平台不同，客户端必须用列表返回值，不能硬编码 candidate/previous。
恢复不会强制把无法解码的原始内容转码，正常编辑的严格编码校验也没有移除。

## 完整预览的算法与边界

`preview_diff.py` 使用已校验的原字节编辑范围作为锚点，建立紧凑 LF 行偏移表，
仅解码受影响的完整行及上下文。窗口合并后输出所有变化，不对整文件做模糊相似度搜索。
CR、BOM、编码和没有末尾 LF 的内容都保留；patch 的记录分隔符是 LF，其他 Unicode
分隔符仍在行内容内。没有末尾 LF 使用标准标记说明。

这是完整 unified 展示差异，不承诺全局最小差异；同一个合并窗口里的不变行可能呈现为
删除后新增。全文件替换仍可展示整个变更，不截断输出。将它作为审查预览，而非改变原编码
的导入 API。保留 `SourceDocument.edit` 为唯一字节验证/编辑路径。

独立测试回放器不使用编辑区间或生产 diff 算法，通过读取每个 hunk 的位置、数量、上下文
和删除内容重建全文；另验证新字节与原编辑结果相同。覆盖随机 Unicode、多编码、重复行、
CRLF/CR/无末尾 LF、相邻编辑，以及精确 4 MiB 文件的 80 个独立变更。

## 复跑与组合验证

```sh
python tools/check_repo.py
python -m unittest discover -s tests -v
python -m tools.authoring.benchmark_preview
```

普通测试中的 >4 GiB 导出明确跳过；CI 使用 `ERATW_LARGE_EXPORT=1` 单独实跑，不能把 skip 当通过。
Windows 旧句柄共享模式与 Linux 旧 inode 句柄分别在对应系统执行，不互相冒充。
进程中止用真实子进程在系统替换后 `os._exit`；随后直接调用恢复，不手工删除锁。
施工后复核发现 mkdir 锁会阻塞正常崩溃恢复，因此按 #17 的补充 Plan 改为 OS 持有锁：
Windows `msvcrt.locking`、POSIX `flock`。文件描述符随进程退出关闭；不猜 PID、不设超时删锁。
锁文件保留为零字节文件，不能在释放时 unlink，否则会把竞争者分到两个 inode 锁域。
同路径历史目录锁仍拒绝并提示一次性迁移，不能未经确认删除可能仍由旧版程序使用的锁。
新版本和旧版本不要混用同一作者目录；迁移前停止旧实例、确认历史目录锁已不再使用。

组合原生门禁 `tools/ci/native.py` 在同一源码版本上执行：
读取→完整预览→写回→真实 VM 预览→原快照恢复→查询/读取恢复材料→恢复提议→
再次真实 VM 预览→恢复实际 displaced 内容并核对原始字节。
三个原生运行均保留 #14 的日志顺序、突发、同进程重启、旧输入、计时器、存读档和完整退出检查。
不把 native 自己的成功标记当成全部成功；仍检查完整 stdout/stderr 的迟到错误。
kojo 解析器回归保留，T05 的纸面稿未借作已运行场景。

基准脚本比较原完整预览算法与新实现：每例恰好 4 MiB、20 处实际编辑，重复行/不同文本行、
UTF-8/UTF-16LE，共四例；每种预热一次、测五次，内存独立测量。计时不包含读取文件、
备份、刷盘、UI 或游戏，不把预览性能改善说成整次保存或游戏相同倍率加速。
CI 将按精确 checkout SHA 保留该次原始报告，最终结果在 PR 中核实后更新。

## 施工后复核与仍然保留的门禁

已针对旧 test 的故障注入位置更新测试：真实替换现在在 recovery 原语，不再 mock 已移除的
`os.replace`。仍要求错误可见、原文件保全、临时文件正确归属；没有删除失败路径。
新 no-final-LF 测试和整段随机回放用于防止仅减少输出却漏掉编辑。

恢复记录不自动清理，因此磁盘用量会增长；完整清理 UI、跨平台断电持久性、网络文件系统、
macOS 的保留替换适配尚未完成。任意持续写入/恶意改目录的外部进程不是本服务可提供隔离的对象。
Linux/Windows 系统调用支持和失败语义需要实测，不能把调用不可用转换成不保留旧版本的静默降级。
原生日志保留/完整 AVG 样式、图片、音频、动画与时序协调、稳定事件锚点、真实画蛇又添足/Skia
对拍和跨引擎存档、公开 SDK 与 kojo GUI 仍是原计划后续事项，没有因本轮通过而销项。

回滚只撤回 #18 的本轮增量或整个组合分支；不改原 PR 历史，不自动合并 main。

## 原语参考

- [Microsoft ReplaceFileW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew)：备份、长路径及部分失败状态。
- [Linux rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html)：交换、不覆盖、已打开句柄与文件系统边界。
- [Python difflib](https://docs.python.org/3/library/difflib.html)：相似度算法的复杂度及重复内容行为；这里不是否定其通用用途。

- [Python msvcrt.locking](https://docs.python.org/3/library/msvcrt.html)：非阻塞字节锁，可锁 EOF 之后的区间。
- [Linux flock(2)](https://man7.org/linux/man-pages/man2/flock.2.html)：打开描述符的锁域与释放。

## CI 下载修复

52d01b 的 Linux Godot 安装因匿名 release API 限流返回 403，构建和场景测试未执行。
没有将它改成允许失败或删掉平台；改为固定官方资产 URL 和已核对的 SHA256 后直接下载。
固定 Godot 4.7 Mono 不变。官方资产 ID 为 Windows 451178653、Linux x86_64 451178184；
校验失败仍拒绝解压/执行。安装器测试通过内存原创 ZIP 验证无 metadata API 请求和校验先于执行，
但该 Mock 不冒充真实 Godot 下载；实际下载/构建/场景由后续两平台 CI 重新执行。
同时补上 native workflow 对 `tools/ci/godot.py` 的触发路径，没有引入额外 Token、重试框架或跳过校验。

另将合成 Godot smoke 的“只要出现 PASS 即成功”改为完整运行输出核验：迟到 ERROR/FAIL、重复或缺失成功标记均失败。普通警告保留，不与真实原生宿主的三阶段验收混淆。
