---
name: eratw-verify
description: Check real diffs and run relevant checks before claiming completion or opening a ready PR.
license: MIT
---

# eratw-verify

读取关联 Issue 验收和实际 diff，检查范围、依赖、授权、秘密与未跟踪文件。
在仓库根运行 python tools/check_repo.py 和 python -m unittest discover -s tests -v。
这些仅为管理工具验证；有游戏工程时额外运行该任务真实构建／回归命令，不凭空发明命令。
记录环境、退出码、结果；未运行、失败、Mock 与真实引擎测试分别说明。
测试预期必须来自需求／基准，不能删除失败测试或用伪成功返回值通过。
给出剩余风险、回滚方式与需人类审查点。模型的赞同不计独立审批。
