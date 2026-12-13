# 第三方来源与许可记录

**先区分随仓交付与技术探针。** [#1](https://github.com/Derstedt/EraTW-Next/issues/1) / T04，核对日期 2026-12-13。

| 范围 | 结论 |
| --- | --- |
| [主线基准 6cbbf5d](https://github.com/Derstedt/EraTW-Next/tree/6cbbf5dd2a8d9603b5ae5a61bde472ce575336ad) | 下列三个候选的源码、二进制和字体均未随该基准交付。本仓 [MIT 许可](LICENSE) 不替第三方授权。 |
| 仅核对来源 | [#11 的候选锁](https://github.com/Derstedt/EraTW-Next/blob/70ab8a8390d0356d7a67cd7021ea0c21f5816311/tools/candidates.lock.json) 与 [#76 的快照](https://github.com/Derstedt/EraTW-Next/blob/6dd6fbbc6589c5649955a6c24a245993e9b4ceb2/tools/candidates.lock.json) 内容相同。以下三项按其完整提交核对，不表示主线已选用、修改或发布，也不是游戏基线锁。 |

🔴 表示有待核实，不能据此勾选可分发。本页记录原文入口，不替代实际发行物所需的声明、许可全文或源码。

## 三个固定版本

### gEmuera · 运行时探针

[wwwXiaoHan17/gEmuera](https://github.com/wwwXiaoHan17/gEmuera/tree/ff3ce7e090f33c8f935878765e345e9cf1b8904c) · `ff3ce7e090f33c8f935878765e345e9cf1b8904c`

- [上游说明](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/readme/README.md?plain=1#L183-L191) 称从 Emuera 移植、沿用原许可；XEmuera 和 uEmuera 列作参考实现。该提交根目录未见独立许可全文。
- [gdUnit4 的 MIT 文本](https://github.com/wwwXiaoHan17/gEmuera/blob/ff3ce7e090f33c8f935878765e345e9cf1b8904c/addons/gdUnit4/LICENSE#L1-L13) 署名 Mike Schulze，属于测试插件，**不是引擎的许可证**。
- 🔴 需要将实际移植的文件对应到原版和各派生来源，核实适用条款及修改记录。不能用下方 EraCore 的文本替 gEmuera 补证；若携带插件，另核对其版权和许可声明是否一并保留。

### EraCore · 备选运行时

[LaoBro/era-core](https://github.com/LaoBro/era-core/tree/38a0ec9cebc083e26be1c36b8226675bd73bad4a) · `38a0ec9cebc083e26be1c36b8226675bd73bad4a`

- [上游说明](https://github.com/LaoBro/era-core/blob/38a0ec9cebc083e26be1c36b8226675bd73bad4a/README.md?plain=1#L198-L208) 追溯到 Emuera 及 EvilMask 的 Emuera.EM。[Emuera 原文](https://github.com/LaoBro/era-core/blob/38a0ec9cebc083e26be1c36b8226675bd73bad4a/Readme/License/Emuera.LICENSE.txt#L1-L9) 署名 MinorShift 等；要求如实标明来源、明确标注源码修改，源码分发保留原声明且不改写。产品文档致谢是建议，不混作强制条款。
- 🔴 另按制品清点 [LibWebP 声明](https://github.com/LaoBro/era-core/blob/38a0ec9cebc083e26be1c36b8226675bd73bad4a/Readme/License/LibWebp.LICENSE.txt#L1-L10) 和 [Android 字体清单](https://github.com/LaoBro/era-core/blob/38a0ec9cebc083e26be1c36b8226675bd73bad4a/EraCore.Native.Android/Assets/fonts/NOTICE.md?plain=1#L3-L9)。例如 EraGridMono 是 IPAGothic 的改名子集，另有 [IPA Font License v1.0](https://github.com/LaoBro/era-core/blob/38a0ec9cebc083e26be1c36b8226675bd73bad4a/EraCore.Native.Android/Assets/fonts/IPA_Font_License_Agreement_v1.0.txt)；不能把整个字体目录按引擎条款处理。未核验实际安装包。

### kojo-editor · 作者工具探针

[Poboking/kojo-editor](https://github.com/Poboking/kojo-editor/tree/c05f563c640c898f8db07a15d36d52934668fddb) · `c05f563c640c898f8db07a15d36d52934668fddb`

- [包元数据](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/package.json#L2-L6) 和 [上游说明](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/README.md?plain=1#L121-L124) 对应 0.4.3、`GPL-3.0-or-later`；[许可全文](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/LICENSE)。版本选择来自包声明，不是从 GPL 正文标题推定。
- 🔴 [T03](docs/reports/T03_KOJO_PROBE.md) 的跨进程联动不决定分发许可。若随包提供上游或修改版，先按交付形式核对 [GPL 第 4–6 节](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/LICENSE#L195-L341) 的声明、修改标识和对应源码提供方式。字体另查 [Nordwand Mono Air](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/packages/app/public/fonts/LICENSE-FONT.txt#L1-L6) 与 [OpenMono](https://github.com/Poboking/kojo-editor/blob/c05f563c640c898f8db07a15d36d52934668fddb/packages/app/public/fonts/LICENSE-OpenMono.txt#L1-L7) 的 SIL OFL 1.1 声明。

## 不在候选锁内的内容

- 🔴 [材料审计](docs/research/SOURCE_AUDIT.md) 中的 4.910 / CH2024.01 是历史样本；包摘要不能反推出 #1 指定的上游提交。脚本、口上、补丁原文、图像、字体、声音与 EXE 分别核对来源和权限，不随本清单提供。
- 🔴 [#7 后续记录](https://github.com/Derstedt/EraTW-Next/issues/7#issuecomment-7651850543) 显示维护者已拿到同名完整沙盒包（SHA256 前缀 `c44696da`）。早期截断记录只对应旧副本；能读取资源不等于已获作者合作、源码复用或素材再分发许可。

## 真正引入或发布前

按[上游与授权清单](docs/UPSTREAM_AND_LICENSING.md)逐件对照**实际输出包**：记录路径、来源版本、权利人、是否修改和分发方式，核对随附声明、许可证及所需源码的获取方式。换提交、换字体或更换打包方式后重查。此表不覆盖未审计的传递依赖；未确认的内容不纳入公开包。
