---
name: eratw-verify
description: Select minimal verification, reuse applicable evidence, and report what was not checked.
license: MIT
---

# eratw-verify

先读 [测试治理 v3](../../../docs/TESTING_GOVERNANCE.md)、Issue 与真实 diff。核对改动在授权范围内。优先引用能覆盖当前行为和版本的证据；只补改变收口判断的检查，不把未运行、Mock 或静态结果写成实机。

只改文档通常跑 `python tools/check_repo.py`。批量共因用 [eratw-batch-kojo](../eratw-batch-kojo/SKILL.md)。不得删测试、吞异常或放宽断言凑绿；保留仓库现有必需 CI 与审批。够用即止，不默认回编、实机、冷批或另派 AI 审查。在原 Issue／PR 留结果和未验证项。
