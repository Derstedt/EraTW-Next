---
name: eratw-compatibility
description: Investigate ERB runtime, input, resource or save compatibility using a fixed baseline.
license: MIT
---

# eratw-compatibility

读取仓库根 docs/research/SOURCE_AUDIT.md、任务基准和相关运行时源码。
先记录游戏、引擎、配置、资源、补丁的版本／摘要，区别活动语料与全包库存。
构造最小中性复现，保留原引擎对照；分别记录加载、等待输入、状态与保存结果。
未知随机性、未跑平台、作者声明和真实测试分开。不执行未知 EXE，不上传真实语料。
差异可归为基准 bug、运行时缺口或表现差异；不能静默修正以掩盖不兼容。
输出复现、证据、影响范围、建议和未验证项；只对实际测试范围作结论。
