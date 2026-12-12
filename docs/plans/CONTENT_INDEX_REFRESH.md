# 内容索引刷新：后端任务 #29

基准：#24 `2d2c5a6417a52478994c4bc7f17a776ca72b85e4`。独立分支
`feat/content-index-refresh`。UI/主题/字体/舞台由 dot 工作线优先负责；
本轮不改 `integrations/gemuera/`、场景、公共 Schema、存档或 T05。

## 问题与验收

旧内容服务长期持有启动时 Catalog。作者修改、恢复或上游增删口上之后，
旧偏移虽会被 revision 检查挡住，但没有同会话的可靠刷新途径。
不能只重新扫描一个角色、忽略删除文件，或把旧数字游标套到全量重建后的另一条口上。

交付：显式 CLI/MCP 增量刷新，完整活动树的哈希核对，增加/修改/删除/改名、
显式编码变更、资源与动画定义更新，旧分页代次拒绝，失败保留旧索引。
新索引与独立全量构建的文件/条目/字节范围/诊断相等（ID 与时间不参与语义比较）。

## 设计复核 A：状态与一致性

复用 Bundle、SourceDocument、readers 和 SQLite；以 SQLite backup 在独立候选中更新。
旧数据库不改写；候选事务完成、刷盘、no-clobber 发布后才切换现有串行服务的连接。
未变文件的 ID 保持不变，变化与删除 ID 不复用；generation 不同则旧工具请求明确失败。
目录/归档先检查元数据，再流式核对候选中所有文件的 revision/size，不能依赖 Windows ctime
检测同大小/mtime变化。二次读取不重复解析；仍不是跨文件原子快照。后续源码读取仍验证 revision。
刷新导航不重载/暂停原 VM，不凭静态索引给出合法行动。

## 设计复核 B：范围与复杂度

显式动作，无文件监听器、线程池、常驻新服务、自动重试、通用事务框架或第二份世界状态。
默认只读调用不变；启动时指定 refresh-directory 才允许 AI 写入生成缓存。
启用后所有内容操作（status 除外）携带 generation；native 工具的协议与权限不变。
编码覆盖继承或显式替换，不用概率猜测；旧数据库无解析器版本时全量重新解析一次。
无变化不发布新代次。不删除旧缓存或用户资产来“清理”失败。

## 验证步骤

1. 原基线测试与真实缺口复现。
2. 单元/随机增删改名/UTF-8、UTF-16、CP932/目录与 ZIP/重复定义/失败与双发布。
3. 独立 MCP 子进程查询→副本修改→刷新→新查询→恢复；旧代次与分页被拒绝。
4. 真实上传 ERA ZIP 与隔离工作副本：全量对照、作者服务修改恢复、资源引用、性能。
5. 实际 diff 二次复核；当前 SHA 的 Windows/Ubuntu 与既有 native/kojo 回归；
   独立人员尚未审批时保持 Draft，不自动合并。

参考：SQLite backup API（https://www.sqlite.org/backup.html）；
Python sqlite3 backup（https://docs.python.org/3/library/sqlite3.html）。
这两者说明数据库副本机制，不证明外部游戏目录具有事务隔离。
