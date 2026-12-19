# T15 作者文件发布：第一批修复

基准为 #11 的 `70ab8a8390d0356d7a67cd7021ea0c21f5816311`；本分支与 #14 平行。
关联 #15，但不自动关闭它。没有修改 T05、运行时、公开 Schema、存档或依赖。

## 设计与复核

原来备份和 ZIP 用硬链接发布，流式 ZIP 成员又没有提前启用 ZIP64。
本批只增加一个小型 `publish_new` 函数，不引入事务框架或第二套锁系统。
Windows 用 `os.rename` 的不覆盖语义；Linux 用 `renameat2(RENAME_NOREPLACE)`；
其他平台保留原硬链接路径，不宣称已完成可移植性实测。

文件仍在目标目录的唯一临时文件中完成写入并 fsync，随后一次发布。
已有目标、目标在预检查之后出现、发布失败均不能覆盖目标或返回成功。
失败时由调用方删除自己的临时文件；不会删除其他作者的目标文件。
原生 API 不可用或文件系统拒绝时传播错误，不降级为覆盖或直接写半成品。

第一轮复核否决直接 `xb` 复制：它会让最终路径暴露未完成的 ZIP。
第二轮复核否决 `exists` 加 `replace`：检查与替换不是原子不覆盖。
平台差异集中在一个函数；没有新增第三方依赖。

流式成员开启 `force_zip64=True`，不靠截断数据避免大文件失败。
`SourceDocument.edit` 统一保留编码、字节范围、expected text 和 revision 校验；
`propose` 调用它并生成完整 diff，`apply` 调用它但不再重复生成未使用的 diff。
完整预览能力没有删除，也没有引入另一套编辑算法。

## 复跑

在仓库根执行 `python -m unittest discover -s tests -v`。
新用例在 `tests/test_author_publication.py`：真实不覆盖重命名、并发竞争、
禁用硬链接后 apply/restore/export、写入或发布失败、ZIP64 边界以及无 diff 的保存。
普通测试明确跳过大磁盘测试；CI 另一个步骤设置环境变量
`ERATW_LARGE_EXPORT=1` 后执行：

```sh
python -m unittest discover -s tests -p test_large_export.py -v
```

该测试实际生成 4,295,032,832 字节的原创零数据文件，流式导出，再逐块读回，
核对长度、SHA256、manifest 与 ZIP64 header。小阈值单元测试不能替代这项实跑。
零数据可高度压缩；这证明格式与流式正确性，不证明真实游戏包吞吐。

## 尚未解决的边界

- no-clobber 保证的是“发布新备份/ZIP 名称不覆盖已有对象”，不是替换源文件的 CAS。
  非协作编辑器仍可能在最后一次 hash 检查与 `os.replace` 之间写入；
  本批保留该问题，不用私有锁或第二次 hash 检查声称解决。
- 不再生成被丢弃的 diff，只优化保存准备路径；完整预览 diff 的大文件成本仍待优化，
  不能放到逐键路径，不能将这项节省包装成游戏性能提升。
- 已刷文件内容不等于整个备份目录、元数据、源文件组成断电原子事务。
  进程崩溃可能留下临时文件；尚无跨平台断电恢复保证。
- Windows/Linux CI 是其 hosted 文件系统上的实跑；禁用硬链接是故障注入，
  不是实际 FAT/exFAT/网络共享或所有系统版本测试。其他平台未实跑。
- 作者目录仍是可信本机工作区，不是对抗恶意本地进程的沙盒。

参考：Python `os.rename` 文档、Linux `renameat2` 手册、Python `ZipFile.open` 文档。
PR 记录精确提交、实际 CI 与本地结果；模型自审不计独立人类审批。
