# 内容索引增量刷新：给编辑器和 AI 的后端入口

关联任务 #29。UI、主题、字号、字体、场景编排继续由 dot 工作线负责；
此功能不改变窗口布局，不重建播放器，也不修改正在运行的游戏状态。

## 何时使用

口上作者保存/恢复 ERB、替换资源表、增加作者变体或更新游戏包后，
旧内容索引中的字节偏移与当前文件可能不再一致。原来的 revision 检查继续保留；
刷新提供的是正确取得新索引的途径，不是放宽旧偏移的检查。

刷新仍哈希读取整个活动树，发布前再次流式核对全部文件字节，只重新解析变化文件。增加、删除、改名、编码策略
及解析器版本变化都会处理；未变化的同名变体、动画帧、诊断和条目 ID 保留。
内容读取/索引成功不是 ERB 执行、地图可达或剧情触发成功。

## CLI：显式生成新快照

```sh
python -m tools.content build --source /path/game.zip --database /path/cache/initial.sqlite
python -m tools.content refresh --database /path/cache/initial.sqlite --output /path/cache/next.sqlite
```

返回 `changed`、`generation`、`database`、`refresh` 计数与完整耗时。
无变化时 `changed=false`，不创建 output，database 指向原快照。
存在的 output 从不覆盖；源游戏目录内不能存放缓存。
旧数据库不修改，其他进程可继续查询原有元数据；若原文已经改变，
旧读者读取源码仍返回 revision 冲突，不会假装旧版本正文还在。

迁移或升级源包可显式指定 `--source`，包括原位置已不存在的情形：

```sh
python -m tools.content refresh --database /path/cache/initial.sqlite --output /path/cache/upgraded.sqlite --source /path/new-game.zip
```

`--encodings CODECS.json` 替换编码覆盖表；不传则继承，空对象 `{}` 恢复 BOM/UTF-8
自动识别。无 BOM 的旧编码仍要明确声明，不猜测。
没有记录编码策略/解析器版本的旧 format-2 索引会重新解析一次；已知非 UTF-8 编码
先保留，BOM 冲突明确报告。之后可用显式编码表调整。

## 同一 MCP 进程内刷新

```sh
python -m tools.content mcp --database /path/cache/initial.sqlite --refresh-directory /path/cache/generations
```

未提供 `--refresh-directory` 时，仍为原来的只读内容服务，没有刷新工具。
指定目录后只授权写**生成缓存**，不授权写口上、资源或存档。
当前 MCP 仍使用仓库已固定的 `2025-06-18` stdio 协议，本任务不更换协议版本。

初始化后先调用 `content_status` 取得 `generation`。以下是 `tools/call` 的参数：

```json
{"name":"search_content","arguments":{"kind":"kojo","character":"1","generation":"从 status 取得的值"}}
```

作者在独立授权工作区保存之后：

```json
{"name":"refresh_content","arguments":{"generation":"刷新前的值"}}
```

刷新成功返回当前 generation。`changed=true` 后，客户端须重新开始相关查询和分页：

```json
{"name":"search_content","arguments":{"kind":"kojo","character":"1","generation":"刷新后的值"}}
```

开启刷新时，除 status 外所有内容工具都要求 generation。旧代次返回
`generation` 错误及当前代次，既不悄悄从第一页重试，也不把旧数字 ID
映射到另一段口上。`native_*` 仍使用自己的会话/请求/意图校验，不要求内容代次。
关闭刷新时，旧客户端的参数方式仍兼容；也可以可选携带 generation 进行检查。

该 MCP 适配器原本就是串行处理；不新增后台 watcher、轮询、数据库服务或线程池。
只有完整候选成功打开，服务才切换连接。失败仍能查询之前的索引。
正常退出关闭当前连接。重启进程时可使用刷新返回的 database 路径；
没有隐式全局 latest 指针，也不会擅自清理其他进程使用的快照。

## 给 dot / UI / 编辑器的集成约定

- 可以在“保存成功后刷新内容”或“重新扫描资源”动作调用此入口；不要逐键扫描整包。
- 刷新开始时保留当前页面与编辑草稿；成功后使用新 generation 重新取得条目。
  UI 如何显示进度、错误与重选由其现有设计决定，本后端不添加弹窗。
- 内容 fingerprint 只代表文件内容集合；generation 还区分编码/解析策略和 ID 所属快照。
  ID 不是跨项目的永久业务键。稳定引用仍使用来源/路径/变体/内容版本等已审核数据。
- 目录元数据和发布前字节核对能发现常见并发变化，但不是跨文件原子快照；未来读取仍校验 SHA256。
- 刷新导航不会热替换 VM 已加载的脚本。预览/运行会话的重载走既有宿主流程，不能
  把 `adopted=true` 解释成剧情或资源已经在屏幕显示。
- 新格式字段为实验性内容服务元数据，不冻结或替代 #2 的公共游戏状态契约。

## 复跑

```sh
python -m unittest discover -s tests -p "test_content_refresh.py" -v
python -m unittest discover -s tests -v
python tools/check_repo.py
python -m tools.content.benchmark_refresh --source /path/original-game.zip --output /path/private-audit.json
```

最后一个命令会复制活动内容到临时目录，测试真实口上修改、恢复、改名、
资源描述变化、增删文件、独立 MCP 与全量重建对照。仅向指定报告写聚合值和哈希，
不上传语料。需为临时游戏副本和多个数据库留足磁盘空间；源 ZIP 只读，不执行 EXE。
基准先预热一次，再各测三次，包含读取、哈希、数据库处理、刷盘和发布；
不含 UI、VM 或模型推理，不得报告成游戏帧率提升。

旧缓存由维护者在不再需要时显式清理。本轮不承诺断电持久事务、不隔离恶意文件系统、
不替代源版本冻结与全量游戏兼容验收。候选打开失败可能留下已完整发布但未采用的
缓存文件；失败不会覆盖旧缓存或游戏，不要把缓存写入结果当作作者文档事务。
