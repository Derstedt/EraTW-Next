# 暮色试场：阅读优先的原生 UI 样板

基于 #24 的 `2d2c5a6`。这是独立的一幕样板，不代替 #26 或 #27 的完整主题、导入和素材工作。

## 试玩

按[原生运行指南](NATIVE_PLAYABLE.md)准备独立的上游 gEmuera 副本、Godot 4.7 Mono 和 .NET。留在本分支，省略 `--game`，可直接运行原创测试场景：

```sh
python tools/run_player.py --upstream .local/gemuera --godot "/path/to/godot-mono"
```

在初始菜单选 **Refresh**，进入暮色河岸的一段中文和一个跨行选项。开启“大字”，缩到 720 px 再放回宽屏；用 Tab 到选项、Enter 确认。菜单会每 80 ms 重新发布，但选择意义不变时，已经按下的选项仍可交给原生输入邮箱；意义变化则拒绝，不替玩家重试。历史和原生视图仍可用。此场景的河岸矢量图是原创、固定的装饰图，不宣称接上了真实地点资产。

## 布局理由

- 舞台负责气氛；不在图上堆叠长读文字。纸色阅读栏保持不透明，字号与装饰分开。
- 当画布不足 920 px 时，舞台变成浅横幅，正文和操作区在下面占满窗口，而非整屏缩小。
- 输入来源只有原 VM；诊断、完整历史和原生兼容入口都保留。暂停/重启不是日常阅读区的高频动作。
- 借鉴 [Pentiment 易读字体](https://pentiment.obsidian.net/)、[Xbox 文本对比度](https://learn.microsoft.com/en-us/gaming/accessibility/xbox-accessibility-guidelines/102)、[Xbox 焦点](https://learn.microsoft.com/en-us/gaming/accessibility/xbox-accessibility-guidelines/113)及 [W3C 中文排版说明](https://www.w3.org/TR/clreq/)。这不是无障碍认证。

## 边界与回滚

不改原版 ERB、存档格式、计时器或游戏规则，不复制外部游戏素材、不增依赖。自动化使用原生 VM 加仓库原创夹具；原游戏资产、GPU 实际像素、跨平台字形和完整键鼠可达性仍需图形窗口验收。切回原生视图不重启会话；回退整个样板可直接切回 #24 基线分支，无需改存档。

## 验证记录（Linux）

- Godot 4.7 Mono / .NET SDK 9.0.308：原生宿主编译 0 警告、0 错误。
- 新断言在基线实测报“Reading-first scene stage missing”；改版后实际 Godot 节点宽度从 1280 改为 720 再返回，23 px 中文选项仍完整换行且焦点保留。用实际按钮的按下／激活信号复验：定时刷新时选择一次，新菜单拒绝旧的按下事件。无头运行验证场景树，不是实体键鼠或截图验收。
- 仓库管理测试：184 项，182 通过、2 个已标注跳过。无头编辑器有上游 Android 编辑器设置提示；运行期已有旧原生布局警告。
- 极长的选项有时已被原生输出拆成多个点击片段；样板按原快照忠实显示，不依据相同值猜测合并两个选项。

[场景原画 SVG（不是实机截图）](../integrations/gemuera/reading-scene.svg)
