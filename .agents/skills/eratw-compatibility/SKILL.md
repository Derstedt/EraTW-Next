---
name: eratw-compatibility
description: Investigate an ERB or runtime compatibility difference using a pinned baseline and the smallest evidence.
license: MIT
---

# eratw-compatibility

先读 [测试治理 v3](../../../docs/TESTING_GOVERNANCE.md)、材料审计与任务基准。固定引擎、配置、输入和相关版本，复用已有对照；必要时用最小中性复现区分预期与实际。只检查本次受影响的加载、等待、状态或保存行为。

批量同构问题用 [eratw-batch-kojo](../eratw-batch-kojo/SKILL.md)。未知随机性、未跑平台、作者声明与实测分别写。不执行未知 EXE，不上传真实语料。报告实际结果和未覆盖范围，不把静态结果写成实机。
