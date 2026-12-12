# 本地图集、立绘切片与分层交付

任务 #38；建立在 #32 的只读 Bundle/PCK/CTEX 之上。本工具供人工或本地 Agent 离线准备资源，不执行 EXE/脚本，不改世界状态、原文件或存档。界面/主题仍由 dot 的 #28 负责；没有替它新增控件或立绘舞台。

## 安装与查询

使用仓库 Python 环境，图片能力安装既有依赖：
```sh
python -m pip install -r tools/content/requirements-audit.txt
python -m tools.content.sprites --help
python -m tools.content.sprites --era /private/game.zip tables --source era
python -m tools.content.sprites --sandbox /private/sandbox.exe tables --source sandbox --query layered_portraits
python -m tools.content.sprites --era /private/game.zip list --source era --descriptor resources/portraits.csv --limit 40
```

路径为示例，先使用实际 `tables` 返回值。沙盒参数是用户解压后的普通 EXE/PCK，仅按数据读取。没有下载/执行上传程序或自动解包运行。ERA 支持 ZIP 和活动目录；历史补丁仍不混入活动树。

`tables` 只是资源描述符候选，不证明其已被游戏激活。`list` 保留同名不同定义、注释可选行、原始参数及源码字节范围。角色、衣服、表情与图层顺序不从名字推断。跨页携带首屏的 `descriptor_revision`：

```sh
python -m tools.content.sprites --era /private/game.zip list --source era --descriptor resources/portraits.csv --after 40 --descriptor-revision SHA256_FROM_FIRST_PAGE
python -m tools.content.sprites --era /private/game.zip inspect --source era --descriptor resources/portraits.csv --entry 0 --descriptor-revision SHA256_FROM_LIST
```

旧编码使用明确的 `--encoding cp932` 等选项，不猜编码。条目序号只在同一描述符版本内有意义。`inspect` 返回该定义及全部帧、依赖 SHA256 和 `revision`；导出必须提交这个 revision，图片/导入映射/描述符变化都会拒绝旧选择。数字 ID 不是跨版本永久角色身份。

## 明确选择并导出

下面是原创字段示例，不对应用户游戏的实际角色：
```json
{
  "sprites": {
    "coat": {
      "source": "era",
      "descriptor": "resources/portraits.csv",
      "entry": 0,
      "revision": "REPLACE_WITH_INSPECT_REVISION"
    },
    "face": {
      "source": "sandbox",
      "descriptor": "assets/layered_portraits/example.csv",
      "entry": 3,
      "revision": "REPLACE_WITH_INSPECT_REVISION"
    }
  },
  "previews": {
    "portrait": {
      "layers": [
        {"sprite": "coat"},
        {"sprite": "face", "translate": [0, 0]}
      ]
    }
  }
}
```

这是显式两来源组合示例，不代表任意两个来源的头身天然匹配。先核对画风、尺寸和锚点；同角色优先成套选择，不由工具自动择优。

```sh
python -m tools.content.sprites --era /private/game.zip --sandbox /private/sandbox.exe export --selection /private/selection.json --output /private/new-sprite-package
```

`previews` 可省略，生成原像素切片和元数据即可。输出目录必须不存在并位于原游戏之外；生成完整临时包、文件刷盘、依赖复核后，复用既有 no-clobber 发布整目录。失败不产生成功入口，已有包不覆盖；没有自动清理旧包、重试或恢复覆盖逻辑。最终核验不等于跨文件事务，仍不能阻止核验后的外部修改。

每个包包括 `sprites.json`、去重的切片 PNG，以及可选预览 PNG。manifest 使用实验格式 `eratw-local-sprites-experimental-1`，不是 #2 冻结的公开扩展包规范。它包含来源、原始定义/字节位置、图片/映射依赖、坐标、签名偏移、目标尺寸和像素/PNG 指纹。包可能含私有资源和名称，不能直接上传公共仓库/CI。

## 坐标、动画与派生处理

源矩形、signed offset、destination size 各自保留，不能拿 offset 当裁剪坐标。原始切片不缩放，目标尺寸只放元数据。合成预览按给定顺序做 source-over，逻辑原点和负偏移保留；透明画布取包含原点/动画画布/所有已选图层的并集，不偷偷裁边或居中。`origin` 是输出图片左上角的逻辑坐标，消费者要据此放置，不能丢掉它。

动画保存全部声明帧、顺序、画布和各自时长；PNG 相同也不会合并帧记录或丢时间。静态预览选择动画时必须写 `frame`，不会默认冒充完整动画。CSV 动画表与“背景栅格文件自己是 GIF 动画”不是同一件事；后者的整段解码目前没有新增支持。原 CTEX PNG/WebP 读取能力复用 #32，其他 GPU/native codec 仍报明示错误。

若目标尺寸要求预览缩放，必须在该 preview 指定 `sampling`：`nearest`、`bilinear` 或 `lanczos`。这是明确派生策略，不声称与原引擎过滤器一致。颜色按解码通道处理，不进行显示器/ICC 色彩空间转换。

越界默认报错而不改坐标。用户明确检查后可在 inspect 使用 `--bounds transparent-pad`，并在导出对应 selection 中填 `"bounds": "transparent-pad"`。输出保留原矩形、越界标记和透明补边策略；它不证明原引擎的裁边行为。原坏图/坏色彩块不自动修复。

`--max-pixels` 是切片/预览的单次实际输出分配预算，默认 64000000，可显式提高，不自动降采样。它不承诺限制 Pillow 读取原图时的全部内存。大逻辑动画画布只输出元数据时不申请该画布，因此不会阻断小切片；真正生成预览才检查所需画布。单操作只保留一张解码 atlas 缓存；相邻同图切片复用，没有持久数据库或无界图像缓存。

固定 gEmuera CSV 的数值默认行为保留并输出 notes，包括未解析矩形/偏移、静态未使用的空 delay。未知尾字段保留而不执行。静态文件里明确非正 delay 仍按固定 loader 拒绝，动画的无效 delay 也不猜测。可选/重复定义是候选全集，不代表我们重演了引擎加载优先级。

## Python 与验收入口

人工 CLI 与本地工具调用同一个 `SpriteReader`/`export`，本轮没有新增 MCP 工具、云模型请求或另一套游戏规则。直接使用 `SpriteReader` 时，以 context manager 释放图片，并显式调用 `verify()` 检查本次读取依赖；`export` 自带最终复核。

```sh
python -W error::ResourceWarning -m unittest discover -s tests -p test_content_sprites.py -v
python -m unittest discover -s tests -v
python tools/check_repo.py
python -m tools.content.benchmark_sprites --era /private/game.zip --sandbox /private/sandbox.exe --selection /private/selection.json --output /private/new-evidence --samples 3
```

审计读全部描述符和定义，记录严格失败，不靠跳过坏资源变绿。返回 0 表示本次审计无失败，1 表示完整报告仍有资源失败，2 表示请求/IO 错误。benchmark 会保留私有 PNG 包；只可分享经确认脱敏的 `audit.json`，不能上传整个输出目录。计时包括读取已打开来源中的字节、解码、裁剪、编码、依赖复核、刷盘和发布，不包括打开来源容器、UI、模型或 VM。

接入 dot 时消费包中的帧、signed offset、destination size、origin 和时间，而不是只取 PNG。实际人物状态绑定、Godot 图层/动画/GPU 呈现、昼暮夜、多来源视觉质量和 Skia 行为对照仍须另验。本任务没有用离线 PNG 成功代替那些门禁。
