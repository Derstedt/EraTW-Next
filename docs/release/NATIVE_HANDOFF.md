# 正式试玩：本地原生口上包挂载

预留的 Windows 根目录：`D:/AI_studio/EraTW-Next-Native-Trial/`。它和参考 ZIP 兼容试开的目录、普通原版存档目录相互独立，不从旧包自动回退。

| 挂载位置 | 放什么 |
| --- | --- |
| `mount/n01/native.json` | Astra 最终交接的原生可执行整包 |
| `mount/n01/receipt.json` | 与整包摘要一致的交接回执；试玩开放还需同候选宿主实机回执 |
| `mount/tables/CSV/` | 编包匹配的已移植 CSV，`tables` 下只允许此目录，不放 ERB |
| `host/`、`engine/`、`candidate.json` | 正式移植候选的已构建宿主、本地 Godot 4.7 Mono 及同一个候选的构建回执 |
| `n01-saves/` | 专用隔离存档，原生 N01 挂载器自行创建；不复制普通原版档 |

挂载前先校验：

```powershell
python tools/run_mounted_trial.py --bundle "D:/AI_studio/EraTW-Next-Native-Trial" --integration-root "<与已构建宿主完全相同的合流检出>" --check
```

校验通过后去掉 `--check` 即启动；不自动编译、不联网、不跳过宿主完整性或原生装载门禁，也不接参考 ZIP。代码只使用合流检出自带的 N01 挂载器。该预留不是合流或验收通过声明。不要把旧兼容试开版的 `candidate.json` 或宿主填进这个目录。
