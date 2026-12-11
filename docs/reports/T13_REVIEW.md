# T13 审查、退出修复与实测报告（更正版）

日期：2026-12-12（UTC+10）。关联 #13 / Draft #14；基准 #11@70ab8a8。
本报告验证的代码为 **b608c52f1237770fb69b08e70e073ffb1f7266e5**。
后续仅修改本报告/测量记录的提交必须单独报告 Checks，不借用代码提交状态。

## 必须先读的更正

上一版报告遗漏了真实退出异常：a15f66d 的原生 job 150116833399 在
SMOKE:PASS 后仍记录 `ObjectDisposedException`。旧 harness 只检查退出码和
SMOKE 标记，所以 GitHub 状态确实是绿灯，但不能据此声称退出完整无异常。
这是实现与验收门禁的共同缺陷，不是可以忽略的上游面板警告。

上一版性能表中的 0.4589 / 0.5013 ms 等数值也不匹配所标注的该 job 日志。
撤回该组读数及其来源归属，不用它作为性能结论。本报告与 JSON 改用下述
明确对应 b608c52 的已重新读取日志；旧报告仍可在 Git 历史追溯。

## SOP 与协作边界

重新读取 Lifecycle、Workbench、原生测试和 Python harness 后，先在 #14
评论 7629155597 写明修复 Plan，再进行两轮设计复核与实施。
第一轮否决吞掉 ObjectDisposedException 或把释放后读取改成空结果；
第二轮否决复杂日志框架，以简单纯函数核验整个运行输出和退出证据。

本轮和此前实现均是同一执行者的源码重读与反例测试，不冒充第二模型或
独立人类批准。PR 保留 Draft、base 为 `feat/foundation-integration`；
未修改 main、buyixian 的 T05/#12、公开 Schema 或分支保护，也未合并。

## 已实施的改动与回归

| 缺陷 | 修复 | 对应验证 |
|---|---|---|
| Latest 覆盖中间输出 | 本机会话/序号追加日志，快照仅用于当前输入/终态 | 真实 ERB 两行输出随后 CLEARLINE，历史仍保序 |
| 原生宿主不能同进程重启 | 复用上游隔离清理和启动 | 每次原生测试两次重启，初值恢复、旧输入拒绝、旧历史可读 |
| 首次 Publish 后清邮箱可能丢输入 | 先初始化邮箱再发布 | 首次输入与组装位置检查 |
| End 持生命周期锁 Join，worker 也需该锁 | 锁外等待、重新持锁确认 owner | 受控 End/Signal 并发及真实停止重启 |
| 文本预算错误限制菜单、名字、元数据 | 仅文本做 Unicode 分帧，菜单完整传递、界面分页 | 2,000 选项末项可选，长名字/元数据不丢失 |
| 主线程同步读盘、反序列化突破帧预算 | 单页异步预取、异步历史分页、复用按钮 | 游标线程/顺序/故障测试；等待实际 UI 消费后对照原生屏幕 |
| 损坏日志每帧重复失败 | 每流一次可见失败，不伪造空页成功 | 故障传播回归 |
| overlay 重复运行或覆盖本地手改 | 精确 hook/托管文件校验和幂等组装 | CI 连续组装两次后构建上游 |
| Quit 延迟到当前迭代结束，已释放游标仍可能被 _Process 读取 | 原生停止成功后 SetProcess(false)，再 Dispose 并清空引用 | 释放后跨过真实 ProcessFrame，再断言 worker/帧处理/引用均已退出 |
| PASS 后的运行异常仍被判成功 | 完整 stdout/stderr 错误检查，要求唯一 JOURNAL/SMOKE/SHUTDOWN JSON 标记 | 新增 8 项纯函数测试，覆盖迟到异常、非零退出、缺失/重复/损坏标记和未释放资源 |

保留编码/BOM、revision、备份、一次消费、旧会话拒绝和停止超时所有权。
没有新增第二套世界状态、计时器、数据库、通用总线或反射插件框架。
菜单限制修复纠正了错误需求，不是删掉失败用例来缩小功能。

## 精确代码版本的验证

以下为 b608c52 的实际工作流；已检查 completed/success：

| 检查 | 工作流 | 范围 |
|---|---|---|
| Bootstrap | [48838761962](https://github.com/Derstedt/EraTW-Next/actions/runs/48838761962) | Windows / Ubuntu 管理工具和新增 harness 回归 |
| Foundation | [48838762097](https://github.com/Derstedt/EraTW-Next/actions/runs/48838762097) | 两平台通用运行时与合成 Godot 场景树 |
| Native / presentation | [48838761921](https://github.com/Derstedt/EraTW-Next/actions/runs/48838761921) | 两平台纯日志/游标；Windows 完整原生宿主 |
| kojo | [48838761883](https://github.com/Derstedt/EraTW-Next/actions/runs/48838761883) | 真实解析器互操作，不是完整编辑器 GUI |

原生日志为 job **150172632992**。原始场景与作者修改后的场景各运行一次，
每次均输出 JOURNAL、SMOKE、SHUTDOWN 三个 PASS。SHUTDOWN 三项布尔值全部为 true。
保留 1,024 条突发、删除/清空后历史、两次重启、中文/emoji、错误输入、动态调用、
原生计时器与 SAVEDATA/LOADDATA。作者服务 read→propose→apply→真 VM→逐字节 restore 通过。

原生上游加 overlay 构建为 0 warnings / 0 errors。**没有宣称整个日志无诊断**：
独立 editor/import 进程仍有 EditorSettings 错误和缺失 godot_mcp 提示；
实际游戏运行进程仍有原生面板 anchor 警告，但本次不再有游标退出异常。
新的严格检查针对完整游戏运行 stdout/stderr；import 输出原样保留，未用运行错误白名单掩盖。

历史 Windows Bootstrap 的只读句柄 fsync、路径故障注入问题已在 #11 修复。
本分支早期 SDK/global.json 冲突和启动时 Process.State 尚未建立的问题也保留失败历史，
没有关闭测试、跳过启动事件或吞掉异常。

## 性能记录

[机器可读数据](t13-native-measurements.json) 来自上述 job 的两个 SMOKE JSON。
它们是两个 headless 原生场景运行，不是统计充分的硬件性能保证或 GPU 帧率。

| 指标 | 原始场景 | 作者修改后的预览 |
|---|---:|---:|
| 主线程演出处理最大值 | 1.7384 ms | 1.6188 ms |
| 活跃消费帧 P50 | 0.7585 ms | 0.6894 ms |
| 活跃消费帧 P95 | 1.2264 ms | 1.3840 ms |
| 活跃消费帧样本数 | 58 | 58 |
| 工作线程读取最大值 | 9.2047 ms | 8.2462 ms |
| 单事件应用最大值 | 0.8706 ms | 0.8305 ms |
| 屏幕文本更新最大值 | 1.6955 ms | 1.5879 ms |

不同 hosted runs 不构成受控倍率对比。2 ms 是协作式预算，不能中断已开始的单个昂贵操作。
至多预取一页不等于总内存常数：大记录、完整菜单和随事件数量增长的稀疏索引仍占内存，
磁盘增长、保留策略与大资源场景仍需测量。

## 未解决项仍保留

1. 作者服务 #15：硬链接/ZIP64/重复 diff 的第一组修复在平行 Draft #16，尚未整合进本分支。
   非协作编辑器最后一次 hash 与 replace 间的竞争、完整预览 diff 成本仍未解决。
2. 完整游戏兼容：目标版本/Skia 对拍、全流程行为及跨引擎原版存档互通。
3. 完整表现：样式、图片、音频、动画、特殊输入矩阵和完整 AVG 时间轴；行号不是稳定事件 ID。
4. 演出时序：日志保序不等于每个动作逐个可见；动画完成、用户推进与原生计时输入须正确协调。
5. 生产契约：原生宿主为真实入口，apps/player 是合成诊断；公开 SDK/#2、完整编辑器 GUI 尚未统一。
6. 日志生命周期：本机明文可能含玩家文本，尚无完整保留/清理界面、断电保证及损坏尾部恢复流程。
   日志不是新存档，可信本机脚本运行也不是浏览器沙盒。
7. 平台/视觉：完整原生宿主 Linux、真实 GPU、字体和多分辨率验收尚未完成。

## 接手与回滚

先读 [Plan](../plans/T13_NATIVE_PRESENTATION.md)，沿 Journal→Cursor→Workbench 检查，
再看 CloseAsync 和 `tools/ci/native.py` 的完整退出门禁。
入口见 [运行指南](../T13_NATIVE_HOST.md)。#11/#14/#16 整合后要保留双方 CI 路径过滤器并重跑。
回滚本 PR 不影响 T05；以上证据不等于稳定发行批准。
