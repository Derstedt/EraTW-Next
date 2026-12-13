# 03-K04 / PRO03：作者面板隔离写回闭环

**实验分片已实测：找到完整片段 → Unicode 改句 → 完整差异 → 确认保存 → 恢复。**
任意已有目录仍只读；写回仅限本次窗口显式新建的原创练习副本。正式私人稿写入、K03/S01 和整个 K04 不在本片完成声明内。

## 基准、续作授权与范围

固定代码：`7d5ed067f6b590c5b9757f23d3bfe88395bb96f6`，tree `9c6ca5a91811881b8592a07f337518c3d3333e48`，#137 / `feat/nova-w1-empty-route-panel`。
计划 #44 固定 `2fd7c48224f350a7aefc2094c008f9fcacfb73e3`。未追随移动分支、未从 main 重建游戏。

继承上一轮本地 R1 补丁（SHA256 `d64c13d25f4a538068e6ea85f58c71097710e3f908e4e4586260d54e31336700`）。
用户随后要求补充运行前置、继续完成并实际提交 PR。续作 Plan 已回填 #17 comment `7672590732`：
仅限原创新副本的 R2 实验，保持既有目录默认且不可解锁的只读路径，不将该委托解释为私人原稿写入批准、独立人审或合并授权。
不接管 #17/#4 原负责人、不改指派状态、不以同账号新会话额外认领其他卡。

重读完整任务包、AGENTS、ONBOARDING、SOP、四份适用 skills、EDITOR_DESIGN、原 CLI/workspace/document/recovery、原 kojo 联动及本片全部代码；
核对 #4/#17 最新评论、#137、pro03 分支和同片 PR。既有底层备份/冲突/恢复已实现，不重复造轮子。
上游仍按 #35 / 固定 `Poboking/kojo-editor@c05f563c640c898f8db07a15d36d52934668fddb` 的扩展审计结论：不修改上游装配、不复制 GPL 实现，交付 Python/Tk 伴随窗口，不声称 IDE 插件。

底层源码来自公开 review-source artifact `16671603770`。本轮重新构建 292 文件 Git tree，与固定 tree 逐字节一致，并以原 author/committer/parent 元数据重建、核对完整 base commit SHA。
容器无法直接解析 github.com 做 git push；远端发布使用已连接 GitHub Git Data API。最终远端 head/tree、PR 和 CI 以对应 PR 记录为准，不使用历史基准绿灯冒充新提交。

仅新增 10 文件：

```text
integrations/kojo/pro03/__init__.py
integrations/kojo/pro03/__main__.py
integrations/kojo/pro03/client.py
integrations/kojo/pro03/panel.py
integrations/kojo/pro03/ui_smoke.py
integrations/kojo/pro03/README.md
integrations/kojo/pro03/sample/ERB/LANTERN.ERB
integrations/kojo/pro03/evidence/ui-smoke.json
tests/test_pro03_panel.py
docs/reports/PRO03_PANEL.md
```

不改原作者服务、共享装配/CI/根配置、VM、NextWorkbench、schemas、其他分支或 04 的打包逻辑。
不读取上传游戏包，不执行未知 EXE，不触碰私人稿、存档、字体、API Key 或云模型。

## 实际实现与复核

已有目录只允许 `index/read/propose/recoveries`。`--practice NEW_DIRECTORY` 或 UI 新建练习入口使用排他 mkdir，复制仓内原创稿；
只有返回的客户端实例可对唯一 `ERB/LANTERN.ERB` 调 `apply/restore`。同目录重开即只读；没有通用 `--allow-write`。
不是文件系统安全沙盒，不能抵御恶意本地进程；不将该机制推广为生产授权系统。

保存绑定原服务完整提议、原 revision 和最小字节 edits；缓冲变化/模态确认期间提议失效即拒绝。确认取消零写入。
原服务二次核对 revision；成功收据、备份路径、displaced 信息原样保留。写回后重索引，不沿旧偏移重绑。
恢复携带保存收据 revision 与明确的 backup_revision；外部修改拒绝，不自动刷新 expected_revision 或覆盖别人内容。

重点修正了原只读客户端的“关闭即杀子进程”和“失败必称未写入”假设：
写请求在途拒绝窗口关闭，读请求可取消；保留 30 秒期限，写超时/坏响应标 `write_uncertain`。
`conflict_after_publish`、`write_uncertain` 保留原 details 并封锁该窗口继续写入；可只读检查原恢复记录，不自动重试、回滚或清理。
协议失败注入的 mock 与真实文件发布分别计证据，不混称真实 IO。

完整差异不截断，原文中的 CR 显示为可见符号；整份源重编码必须等于 revision 才可映射字节。
六种编码、UTF-16/Unicode、非规范 CP932 只读降级、未知结构、同名函数和长行差异沿用原 14 项检查，未删改旧断言。
新增 2 个分组方法覆盖真实练习保存/冲突/恢复/重开权限，以及错误协议/关闭/超时传播。

## 本地实测（Linux）

独立环境：CPython 3.13.5、Tk 8.6、Xvfb；Python venv 内复用本机已有 Pillow 12.3.0，未更改仓库依赖。
先前宽泛系统 venv 的一次全套命令被外层 45 秒执行上限打断（停在原 MCP 子进程检查），不计通过。
隔离环境重新跑固定基线和最终树，原测试自身 timeout 不变，未扩大任何旧门槛。

| 实际命令 | 退出码 | 结果 |
| --- | --- | --- |
| 固定基线 `python tools/check_repo.py` | 0 | 292 文件 |
| 固定基线 `python -m unittest discover -s tests -v` | 0 | 242 项：240 通过、2 条件跳过，11.134 s |
| 本片 `python -m unittest discover -s tests -p test_pro03_panel.py -v` | 0 | 16 项全部通过 |
| 本片 `python -m unittest discover -s tests -v` | 0 | 258 项：256 通过、同样 2 条件跳过，14.141 s |
| Xvfb 下真实 Tk/CLI 两条 UI 路径 | 0 | 原只读 10 步 + 写回 8 步；6 次实际 Tcl 模态按钮 |

两项跳过为 Windows 专属 sharing-mode 和需要显式开启的 >4 GiB ZIP64 用例。原来缺图像解码器的 3 项在补前置后实际通过。
Windows 原生原语与 ZIP64 另由既有 CI 验证；未运行的状态不得自动记成功。
UI 中既有目录不写、新副本取消不写、提议后外部变化拒绝保存、保存后外部变化拒绝恢复、关闭在途写入被拒、恢复后重开只读及 980×700 控件边界均有实际记录。

原创样例 381 字节，UTF-8 BOM 3 字节、CRLF 7、独立 CR 1、独立 LF 4，无末尾换行。
原稿/恢复 revision：

```text
da8dc22e98a2aededc144b878b9d8d3e1b046e7ef5ba50330df2db3ccf85b301
```

第 6 行改为 `PRINTL 星光正好，欢迎歇脚。🙂` 的实际提议/保存 revision：

```text
e03620074348326677a98922438823a8e27e57edc95cb2256dbead99beb32f12
```

保存备份逐字节等于原稿，恢复后整个文件逐字节等于原稿，保留 2 份原服务恢复记录。
冲突均为 CLI 2 / `conflict`；作者缓冲及外部文件保留。测试驱动为构造冲突写入/复位自己的新副本，不冒充 GUI 恢复；最终恢复确由 UI→原 restore 完成。

默认 `git diff --check` 仍对原创 ERB 夹具 7 个刻意保留的 CRLF 报尾随空白（退出 2）；其余 9 文件同检查为 0。
不转换夹具换行、不用 `--whitespace=fix`、不修改共享 Git 配置消警告。它不是全绿 diff 声明。

[实际 UI 记录](../../integrations/kojo/pro03/evidence/ui-smoke.json) · [启动与复验](../../integrations/kojo/pro03/README.md)

## Snow / 04 接收与撤出

从 PR 精确 head 或同基准完整增量补丁建立独立工作树。按 README 先跑管理/全套检查，再从含中文和空格的新目录启动 `--practice`。
照实际 UI 操作保存、取消、冲突、恢复、关闭保护；Windows 原生目录/确认对话框、人类 IME、物理显示另外记录。
Linux UI 自动化使用真实 Tcl 窗口，不能外推 Windows/macOS、人类 IME、kojo IDE 挂载或 VM 自然触发；这些仍未验。

给 04 的 `files` 必须取重新读取的磁盘 revision（未保存提议不合格）。原服务 export 继续核验作者、许可和 baseline；不自造包协议，不接管 04-K06。
本分片仍实验性：私人作者稿 R2 正式启用、K03/S01、Windows/macOS GUI、人工 IME、正式 IDE/VM 预览均不在完成声明内。
实施者自审未获得独立人类评审；保持 Draft、不自动合并、不发布。

撤回只删除本片新增文件；已保存练习稿需先由原服务明确恢复。撤代码不回滚磁盘，也不自动删除任何备份/恢复材料。
