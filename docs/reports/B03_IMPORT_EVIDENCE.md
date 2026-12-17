# B03: 已下载的 Godot CI 日志诊断

> 候选记录，非主线实装。命令、相对路径与结果仅按原分支及文内指定的测试基线解读，不能替代[整体验收](../product/VERIFY.md)。 [#189 原稿 · a1b7845](https://github.com/EraTw-Next/EraTW-Next/blob/a1b7845f90a5b41fb0950eb83ac193636da61f62/docs/reports/B03_IMPORT_EVIDENCE.md)

关联 [#97](https://github.com/Derstedt/EraTW-Next/issues/97)。这是只读分诊工具，不改变超时、重试、发行门槛和角色原生运行。

下载 GitHub Actions 中**单个作业**的纯文本日志（不是工作流 ZIP），从仓库根运行：

```sh
python -m tools.ci.godot_import_evidence path/to/job.log
```

- `import_timeouts` 只报告由 Python 明确记录、且原进程参数同时含 `--headless --editor --import --quit` 的 Godot 超时。不把后续游戏进程超时当成导入失败。
- `reimport_completed` 和 `android_shutdown_warning` 表示日志里见到了对应行，不证明全部资源已导入、警告是根因，或是哪一个子进程没有退出。
- `other_timeouts` 计数格式可识别、但不符合原生导入命令的超时。空结果仅代表未识别到证据，不代表 job 成功。不要用该工具替代 GitHub 检查结论。
- 输出不包含日志原文、工作路径或命令行。只在本地解压读取；不要提交含密钥、存档或素材的 CI 日志。

验收场景：附时间戳和 ANSI 色码的 Windows 原生包装器；前后顺序分别为直接输出与 Python 包装器附带的输出；警告及运行期超时反例。

离线复核对照（仅在本地读取 GitHub 作业日志，不重跑作业）：

| 样本 | 诊断 |
| --- | --- |
| [#102 同 SHA 首跑 / 原生](https://github.com/Derstedt/EraTW-Next/actions/runs/49076398439/job/150961318337) | 标出一次 240 秒编辑器导入超时及两条旁证。 |
| [#102 同 SHA 重跑 / 原生](https://github.com/Derstedt/EraTW-Next/actions/runs/49076398439/job/150963338713) | 不标超时；日志另行显示实际 `ERATW_NATIVE_SMOKE:PASS`。 |
| [#186 / Windows Bootstrap](https://github.com/Derstedt/EraTW-Next/actions/runs/49230777360/job/151453957544) | 在打包试装的编辑器导入阶段标出一次 240 秒超时，不归咎于随后尚未进入的游戏运行。 |
