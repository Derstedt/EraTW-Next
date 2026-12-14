# 03-K04：作者伴随面板（实验性）

复用现有 `tools.authoring` CLI，不是上游 kojo 插件，不执行 ERB、不联网，不新增项目依赖。
任意已有目录始终只读。仅**本次新建的原创练习副本**可以在看完整差异后逐次确认保存、恢复。
这是隔离写回实验；私人作者稿正式启用仍需 R2 确认。K03/S01 未闭合，不宣称整个 K04 完成。

## 启动

从包含固定基准 `7d5ed067f6b590c5b9757f23d3bfe88395bb96f6` 和本片的仓库根运行。
需 Python 3.11+、其 Tk 组件与实际桌面显示；Windows 官方 Python 可用 `py -3` 代替 `python`。
Tk 不可用或无显示时返回 2，不把服务测试当 UI 成功。不需要 Godot、Node、API Key 或私人游戏包。

```sh
# 由使用者明确命名一个不存在的新目录；创建原创副本并打开可写练习窗口。
python -m integrations.kojo.pro03 --practice "../03 作者练习"

# 已有目录只能查看/提议；即使它曾是练习副本，也不会自动恢复写权限。
python -m integrations.kojo.pro03 --workspace "../03 作者练习"

# 或无参数启动：选择已有只读副本，或点击“新建可写练习副本”。
python -m integrations.kojo.pro03
```

`--make-sample NEW_DIRECTORY` 保留原有“只创建原创副本后退出”的入口。
已有目标一律拒绝，不清理目录；无通用 `--allow-write` 或任意目录解锁入口。
权限只随本次新建的客户端实例存活，且仅允许 `ERB/LANTERN.ERB` 的 `apply/restore`。
这是防误用的本地边界，不是抵御恶意本地进程的安全沙盒。

## 一次完整操作

筛选 `GREETING`，选择第一处完整片段，点第 6 行，把句子改为 `PRINTL 星光正好，欢迎歇脚。🙂`。
生成完整差异：读取快照、完整提议与原服务 diff 分页显示，原字节尚未改变。
确认保存会再次携带原 `expected_revision` 和同一份 edits，只有原服务发布成功才显示成功收据。
取消不写入；修改缓冲使差异立即失效。写回后重新索引，不自动沿旧函数位置重绑。

“恢复上次保存前”明确显示当前必需 revision 与 `backup_revision`，只调用原 `restore`。
取消不写入；外部改动导致 `conflict`，不覆盖外部稿。成功后恢复逐字节相同的 BOM、混合换行、注释、重复片段和未知结构。
只支持本次窗口最近一次有变化的成功保存；更多恢复材料由原作者工具处理，不另外构建版本系统。

原稿含 UTF-8 BOM、CRLF/CR/LF 和无末尾换行。UI 字符位置不能当字节位置：整份读取结果必须按原编码重建并通过 revision 验证，才生成最小字节编辑范围。
非规范 CP932 等不能精确重建的输入仍可查看但不能编辑。首片只改一行，不增删换行，不往返整个 AST。
静态文本预览不是语法通过或自然触发证据。

## 冲突和故障

提议后用外部编辑器改变练习文件，再确认保存，应返回 `conflict`/2，作者缓冲保留，外部内容不被覆盖。
保存后再外部改变文件，恢复同样拒绝；不得通过刷新偷偷把恢复的 expected_revision 换成新值。
普通冲突不自动重试。`conflict_after_publish`、`write_uncertain`、缺失/坏写回响应不能声称“未写入”：
完整错误与原服务 details 保留在“写回收据”，暂停该窗口的写入，可点击“查看恢复记录”只读核查。
不自动删备份、displaced 材料或恢复记录。写入进行中拒绝关闭窗口；服务本身超时保留不确定状态，不延长既有 30 秒期限。

## 复验

```sh
python tools/check_repo.py
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p test_pro03_panel.py -v
# 以下实际驱动 Linux Tk 控件和真实模态确认窗口；需显示或 Xvfb。
xvfb-run -a -s "-screen 0 1440x1000x24" python -m integrations.kojo.pro03.ui_smoke --record ../pro03-ui-new.json
```

UI 证据输出必须是新文件。脚本只创建自己的原创临时副本；外部冲突的写入与前置复位来自测试驱动，正常保存和最终恢复来自真实 UI→CLI→文件系统。
不模拟服务成功。错误协议/超时单测的 mock 只测试客户端错误传播，不能当真实发布证据。
UI 自动化点击 Linux Tcl 模态按钮，不等于 Windows 原生对话框、人类 IME 或上游 IDE 验收。

## 接收与撤出

04 使用“04 交接”页内**重新读取磁盘**得到的 files/revision，交原 `Workspace.export` 再核验；未保存提议不得作为已保存版本。
作者、许可和 baseline 由接收人显式填写；本原创样例可使用 `PRO03 neutral fixture`、`MIT`、`pro03-original-lantern-v1`，不代表目标 B。
Snow 在独立固定工作树执行相同命令；实际 Windows 窗口/IME 验收另记。不得把旧 CI 绿灯当当前提交通过。

撤出只撤本片新增代码；关闭窗口不会删除练习文件、备份或恢复记录。
已经保存的文件必须先明确选择原服务恢复，撤代码不会回滚作者稿。
[实际验收报告](../../../docs/reports/PRO03_PANEL.md) · [实际 UI 记录](evidence/ui-smoke.json)
