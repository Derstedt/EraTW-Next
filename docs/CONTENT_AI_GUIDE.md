# 真实内容与 AI 接口指南（实验版）

关联 #19；基于 Round 4 作者服务和原生宿主。本模块不是另一个 ERB 解释器。
只读导航与迁移审计已实现；完整游戏执行、Godot 演出、运行时 AI 和编辑器 GUI 的出口见
[整包迁移主计划](CONTENT_MIGRATION_PLAN.md)。

## 输入、缓存和版本

Python 3.11+；普通功能只用标准库。图像审计额外需要已安装的 Pillow；
未安装时明确报缺依赖，不把解码测试标为通过。真实游戏只留在自己的私有目录。
可直接读取 ZIP，无需展开其中的 EXE、脚本或美术，也不会执行游戏。

```sh
python -m tools.content build --source "/private/eratw-sub-modding-main.zip" --database "/private/index-v1.sqlite"
python -m tools.content audit --database "/private/index-v1.sqlite"
python -m pip install -r tools/content/requirements-audit.txt
python -m tools.content audit --database "/private/index-v1.sqlite" --decode-images --private-report "/private/assets-audit.json"
python -m tools.content.benchmark --database "/private/index-v1.sqlite"
```

目录输入选择游戏根目录而不是历史补丁。活动范围是 ERB/CSV/resources/lang 和已知配置；
ZIP 中并列多游戏根不能自动猜一个。历史文件不冒充运行内容。
生成 SQLite 是可重建的本地缓存，含私有路径/名称/原始CSV字段，不能上传公共仓库或云模型。
`--database` 必须在游戏目录外。重建使用新文件名，现有读者保持其快照；确认新库后再切客户端路径。
这是明确的快照方式，不是实时文件监听；`read_source`/`read_blob` 和资源描述解析会检查实际字节 revision。
源改动后旧位置报冲突，不把老索引继续当成正确定位。

默认识别 UTF-8/BOM/UTF-16；不猜遗留编码。需要时提供精确 `--encodings /private/codecs.json`，
内容为文件相对路径到实际 Python codec 的对象，例如 `{"ERB/notes.txt":"cp932"}`。
未知编码仍在库存/诊断中，可通过 `read_blob` 完整取得原字节；确认后重建。不能静默替换乱码。
目录快照不是与任意外部编辑器的全树事务；在稳定副本上建立迁移基准。

## 人工与 AI 使用同一业务服务

单次调用使用 stdin JSON：
```sh
python -m tools.content call --database "/private/index-v1.sqlite"
```

输入示例：
```json
{"name":"search_content","arguments":{"kind":"kojo","character":"1","event":"300","limit":20}}
```

返回的 `next_after` 用于下一页。角色/地图/互动 ID 取实际索引，不应直接复制示例认定所有版本相同。
`read_source` 使用返回的 `id` 和 `revision`；读取结果中的 `next_start` 是字节游标，不是JS UTF-16位置。
每页最多 1 MiB，可连续读完任意长度，未删除尾部内容。界面可选小页，编辑提议依旧支持完整多行范围。

| 工具 | 行为与边界 |
|---|---|
| `content_status` | 包/活动树指纹、种类数量、诊断数量，明确静态范围 |
| `search_content` | 按 kind/名称/路径/角色/命令/地图检索源码位置；不是当前合法操作列表 |
| `read_source` | 验证原字节版本，分页读完整函数或文档，保留所有口上变体 |
| `resolve_resource` | 返回所有同名定义、动画帧和注释候选、实际路径/大小写/缺失状态；不暗中选优 |
| `read_blob` | 按路径与 revision 读取原始二进制/未知编码文档，base64分页，逐次全文件SHA验证 |
| `content_diagnostics` | 可分页读完所有解码/描述错误，不跳过未知材料 |
| `build_context` | 同时定位角色、口上、互动与地图的相关来源，各组分别给续页游标 |
| `propose_patch` | 复用 SourceDocument 的字节编辑与完整diff，不另写保存算法，也不自动写原包 |

检索当前是**源码导航**，名称/路径字面匹配和结构过滤，不是全文向量语义搜索。
“口上入口”“地图函数”“命令定义”都是词法分类；动态调用、条件满足和实际使用的变体由 VM 决定。
XML 的 `line` 是元素索引而非源码行号，data 中明确标注；不会制造精确行号。
资源注释候选的 activation 是 `commented-runtime-specific`，不能当作默认启用。
相同名字返回全部候选，不拿排序结果推断原引擎加载优先级；资源 `file_snapshot` 给精确物理文件版本。
非规范/越界路径返回诊断，不用模糊 basename 搜索把别的角色图片误绑上。

`read_blob` 可实际读取立绘/背景图集/动画/音频等字节，原始资源参数仍由描述表提供。
它不将错误图片偷偷修成新版本，也不是 Godot 渲染或图像质量打分。
AI 客户端如将工具结果送往云模型，应由使用者决定；服务本身不会主动出网或发送全语料。

## MCP stdio 配置

固定支持 MCP `2025-06-18`。支持 initialize → notifications/initialized → tools/list/tools/call、ping、
UTF-8 每行一条 JSON-RPC、工具错误 `isError`。不声称已实现 HTTP、采样、资源订阅或所有协议版本。
协商请求版本不支持时返回本服务支持版本；不支持该版本的客户端应退出。

以下是常见客户端配置形态；将 Python 路径和项目根目录换成实际路径。
```json
{
  "mcpServers": {
    "eratw-content": {
      "command": "/path/to/python",
      "args": ["-m", "tools.content", "mcp", "--database", "/private/index-v1.sqlite"],
      "cwd": "/path/to/EraTW-Next"
    }
  }
}
```

部分客户端不支持 `cwd`，请从项目根目录启动，或把项目路径设入该客户端子进程的 `PYTHONPATH`。
stderr 用于诊断，stdout 只有协议JSON。退出关闭 stdin，服务关闭文件与数据库。
没有 endpoint/key 的本轮验证使用实际子进程客户端，不宣称某个云模型已完成创作或实玩。

## 写回并未被取消：复用已有作者接口

MCP 导航端保持只读，避免把扫描游戏包等同于允许改动玩家目录。需要写回时使用已授权的作者副本，
沿用已有作者 CLI；无需另起一套编辑逻辑。新端 UI 未来封装同一业务入口，而不是要求文手手写这些 JSON。

```sh
python -m tools.authoring --workspace "/private/author-copy" --allow-write
```

输入的 `operation` 可为 propose/apply/restore/recoveries/read_recovery/recover；字段和失败语义见
[Round 4 作者恢复指南](ROUND4_AUTHOR_RECOVERY.md)。
`propose_patch` 返回 before_revision/after_revision；apply 的 expected_revision 必须是 before_revision。
写回后当前索引仍是旧快照，先重建/切换快照再定位下一次编辑；不允许把旧偏移强行复用。
当前尚无增量索引刷新/可视化预览联动；它们保留在 CM11，不宣称 CLI 等于完整编辑器。

## 复跑与隐私

```sh
python tools/check_repo.py
python -m unittest discover -s tests -p "test_content*.py" -v
python -m unittest discover -s tests -v
```

公开测试均为原创中性数据。真实包报告只提交脱敏数量、摘要和测量，不提交台词/图片/字体/EXE/缓存。
完整私有报告含路径与资源名，默认不生成；`--private-report` 显式创建，且不覆盖已有报告。
普通单测不安装 Pillow、不访问网络；图像实际解码结果单独记录。
无模型费用、真实包解析、单元测试、原生执行、渲染和模型调用分别记账。

协议依据（固定版本一手资料）：
- https://modelcontextprotocol.io/specification/2025-06-18/server/tools
- https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle
- https://modelcontextprotocol.io/specification/2025-06-18/basic/transports

资源语义核查：
- gEmuera `ff3ce7e090f33c8f935878765e345e9cf1b8904c` 的 `Scripts/Emuera/Content/AppContents.cs`；
  CreateFromCsv / BuildLazyResourceIndex 与源码导航不同，动态状态仍交给原生解释器。
