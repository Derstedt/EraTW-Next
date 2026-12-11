---
name: eratw-editor-roundtrip
description: Verify lossless ERB editing, revision checks and failure-safe writes.
license: MIT
---

# eratw-editor-roundtrip

先读仓库根 docs/EDITOR_DESIGN.md 和真实保存服务；确认权限与作者工作区。
空改动保存前后 SHA256 相同；一个字面量变更只影响目标字节范围。
测 BOM、换行、编码不可表示、注释／未知语法、目标重复、磁盘外部修改、只读失败。
expectedRevision 不匹配时返回冲突，不自动覆盖；禁止工作区路径和符号链接逃逸。
先生成差异、验证，再在授权范围写入；不在玩家会话预览有副作用的函数。
输出真实命令与样例结果；任何未覆盖编码或语法明确声明。
