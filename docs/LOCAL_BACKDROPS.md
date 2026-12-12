# 本地双来源背景交付（实验性）

关联 #31；基于 #24，与 #30 平行。UI、主题、字体和场景交互继续由 dot 的 #28 负责。本工具不修改该分支、不定义公共 Schema，不改游戏规则、计时或存档。人工与脚本/AI 调用同一 Python API 或 JSON CLI；**本轮没有新增 MCP tool 或外部模型调用**。

## 输入和输出

只读 ERA ZIP/活动目录，以及用户自己解压得到的普通 Godot EXE/PCK。EXE 仅作为数据文件读取，从不启动，也不运行其脚本。7z 解压沿用用户的解压工具，不新增运行依赖。图片解码使用已有的可选依赖：

```sh
python -m pip install -r tools/content/requirements-audit.txt
python -m tools.content.backdrops --era /local/game.zip list --source era --query resources/ --limit 50
python -m tools.content.backdrops --sandbox /local/sandbox.exe list --source sandbox --query assets/backgrounds/ --limit 50
```

`next_after` 非空时传回 `--after`，直至为空；没有截断全量资源。列表仅是候选，不是质量排名、角色归属或可到达地点。两来源无全局优先级。

```sh
python -m tools.content.backdrops --era /local/game.zip inspect --source era --path resources/example.png
python -m tools.content.backdrops --sandbox /local/sandbox.exe inspect --source sandbox --path assets/backgrounds/example.jpg.import
```

路径应从实际列表选取，示例不是内置素材。检查结果包含尺寸、实际依赖路径和 SHA256、`revision`、RGBA 像素指纹。沙盒 `.import` 按实际 `remap` 找到 CTEX；导入描述和纹理**共同**参与 revision。不要以清单名、mtime 或旧数字 ID 替代它。

人工确认观察字段及对应场景后，保存如下选择文件；revision 替换为刚取得的实际值：

```json
{
  "observation": "configured_native_watch_key",
  "scenes": {
    "observed-value-a": {
      "source": "era",
      "path": "resources/example.png",
      "revision": "copy-the-inspected-revision"
    },
    "observed-value-b": {
      "source": "sandbox",
      "path": "assets/backgrounds/example.jpg.import",
      "revision": "copy-the-inspected-revision",
      "fit": [1920, 1080]
    }
  }
}
```

`observation` 必须是宿主实际配置的只读观察键；本工具不求值 ERB、不从图片名猜世界地点。不确定映射时先做私有测试包，不把测试键冒充可玩地图。可选 `crop: [x,y,width,height]` 为像素坐标，先裁剪后缩放；不隐式补边。`fit` 保持比例、不放大，且只有明确填写才缩小。动画图必须明确 `frame`，不默默取第一帧；静态背景包不等于动画演出支持。CTEX 的原始显示尺寸另记录，不被自动变成裁剪或缩放指令。

```sh
python -m tools.content.backdrops --era /local/game.zip --sandbox /local/sandbox.exe export --selection /local/selection.json --output /local/new-backdrop-package
```

输出目录必须不存在且位于原游戏目录外。成功返回 JSON 和退出码 0，失败返回错误 JSON 和退出码 2。包含：

- `background-map.json`：只有既有消费端的 `observation` 与 `scenes`，后者指向安全的 PNG 文件名。
- `bg-<SHA256>.png`：选定图片，保留 alpha；相同选择只解码一次，内容相同的 PNG 去重。
- `provenance.json`：来源、依赖指纹、实际裁剪/缩放/帧及生成文件指纹；不写本机绝对源路径。

**生成本地预览不授予再分发权。** 原图、字体、口上、EXE、私有选择文件及输出美术包不得随 PR 上传。没有自动美术优选，也不混拼角色画风。

## 与 dot 现有入口衔接

消费端核对到 #28 `6f2141295b2a6e6215443eaad0e6e8927996ab1c` 的 `NextWorkbench.Backdrop.cs`。在包含该 UI 分支的工作树中，保留原有运行参数，追加：

```text
--background-map /local/new-backdrop-package/background-map.json
```

本后端分支不包含 dot 的 UI；不能在只有 #24 的工作树上宣称已经接通此参数。入口目前是单一观察值：昼暮夜与地点复合绑定、动态热换配置及立绘层需与 dot 后续协调，不偷加 profile 字段。

当前消费端限制为 1–128 个映射、32 KiB 配置；每张 PNG 不超过 12 MiB、单边 4096、总像素 8,400,000。导出检查这些限制并给出明确错误，不删除映射或偷偷降低画质；必要时显式 `fit`。这些是该版本 UI 的约束，**不是整个迁移计划的资源上限**。

## 发布、并发和兼容边界

整包先在同文件系统临时目录生成、逐文件刷盘，再复用已有 no-clobber 发布原语。已有目标和竞争者创建的目标不覆盖；失败没有可被 UI 当成成功的新入口。输出是不可变版本，新选择另导出新目录。关闭使用者后可由用户明确删除旧包；工具不自动清理，也不自动回滚别人的修改。

当前整目录发布验证范围是 Windows 与 Linux（`os.rename` / `renameat2(RENAME_NOREPLACE)`）。其他系统、网络盘以及断电持久性尚未验收；目录 fsync/断电后的完整保证不能由文件 fsync 推导。发生普通进程异常可能留下隐藏临时目录，但不发布成功入口。这里只保证输出原子可见，不保证多个外部源文件的跨文件事务快照。

普通 PCK v2/v3/v4、独立包或有效 EXE 尾标可读；每个选中成员核对 MD5，派生身份另用 SHA256，二者都不等于作者签名。加密、稀疏包、delta、只有 PE section 而没有尾标的嵌入方式没有伪装支持。CTEX 当前读取 PNG/WebP 及全部 mip；原生/GPU codec 明确报错，仍保留原文件及后续原生导出任务。普通 PNG/JPEG/WebP/BMP/GIF 由 Pillow 解码；坏 ICC/CRC 不静默修复，不承诺跨显示器色彩管理一致。

## 复跑与验收

```sh
python -W error::ResourceWarning -m unittest discover -s tests -p test_content_backdrops.py -v
python -m unittest discover -s tests -v
python tools/check_repo.py
python -m tools.content.benchmark_backdrops --era /local/game.zip --sandbox /local/sandbox.exe --selection /local/selection.json --output /local/new-private-evidence --samples 3
```

最后一条完整核对 ZIP CRC、PCK 成员 MD5、沙盒 backgrounds 与 ERA resources 图像，并预热一次、测量指定选择的完整导出。输出目录中会有**私有图片包**，不能整体发布；`audit.json` 只有汇总、路径指纹和代码指纹。某图失败时仍记入分母，命令返回 1；不可把已知坏图当全部通过。没有提供 selection 时只做读取核验。

纯读取、实际包生成、Godot 呈现、真实地图绑定及游戏存读档分别验收。本轮证据见 [审查报告](reports/LOCAL_BACKDROPS_REVIEW.md)。完整角色差分、音频、现代地图和原版行为对拍的原定任务继续保留。
