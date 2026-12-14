# #42 离线优先 AI：设计与施工复核

日期：2026-12-13（UTC+10）。实施者自审及自动化验证；不是独立人工批准。
基准：#24 `2d2c5a6417a52478994c4bc7f17a776ca72b85e4`，tree
`5912ac5592516d10b6b1b9f2c9dc600914f65bb9`。本地原始快照 write-tree 相同。
独立分支 `feat/offline-first-ai`，不改 main、dot 或 Snow 分支、公共 Schema、T05、游戏规则或存档。
#42 登记施工前 Plan 与两轮设计复核；#28 已收到共享 CI 路径与消费边界说明。

## 设计复核 A：权限与事实

原 VM 保持唯一权威。模型只能返回 literal text/注册 cue 或已广告的 choice，
不能返回代码/变量 delta 并执行。NPC 与玩家授权分开，后端 source/revision/actor/guard 检查。
动作先 pending，再由原 VM 结算；不为迟到模型暂停时钟。源条件/随机/副作用不因为润色而被跳过。
原文与模型文字并存，模型文字不能直接变成持久事实。Schema 不能证明语义无幻觉，未声称能。

## 设计复核 B：双层与成本

classic 连 provider/profile/catalog 都不打开；offline 已审内容零请求。
人工启用网络/动作/作者发布是不同权限。缓存输出不是缓存动作。
已审内容优先；供应商 KV 缓存只是剩余请求的输入优化，不能假称省掉输出费用。
官方 OpenAI/Anthropic/Gemini 缓存接口分别核对，选择明确 wire/cache 能力，不猜代理能力或价格。

## 施工后复核一：发现并修复

1. 最初的 baked 复用只看显式 reuse_keys，若作者漏填角色键，会跨 NPC 复用。
   已强制追加 native actor_key，并保留回归。其他条件依赖仍需作者声明，不假装自动提取。
2. 最初以一个“上次 task”记录去重，穿插文本请求可能让同一未知送达的行动再发。
   已改为每类任务的最后 guard；发送/回应丢失不自动重试。只有未真正发出的预检失败不消耗动作。
3. 内存中 tuple 与 JSON 数组比较会让同一已审草稿重批误冲突；
   使用 canonical 内容比较，真正不同版本仍不覆盖。
4. 新 CLI 需要沿用既有 UTF-8 协议约定，不能让 Windows 继承码页毁掉中文；
   测试强制 cp1252 子进程，仍读回中文/emoji。
5. 非法 SQLite 文件原本可能终止可选 CLI；现返回脱敏错误，不影响原游戏，保留原源码。
   这不是吞掉程序 bug，捕获范围仅已知操作错误。

## 施工后复核二：真实来源与复杂度

初版把整个原函数放进固定前缀。真实包中首个 event=300 口上页共有415条定义，
其中39份请求超过默认32KiB（实际序列化还会转义字符），最大约417KB。
不能通过静默截断分支、调大阈值或宣布这些角色“不支持”来解决。

现在 runtime 只传原 VM 真正输出/必要观察；固定块保留来源、角色资料以及作者明确选中的
函数内 byte-range references。完整文件 hash/函数范围仍核验，原函数仍由 VM 执行，
没有删除任何原分支。原代码不是 LLM 的第二套规则执行器。
创作/补充需要更多参考时通过原内容工具精确选择，不把整个游戏源码常驻上下文。
对415条真实定义的准备测试属于**静态来源匹配**，不是415条实际口上已触发。
测量采用合成 native-shaped 观察；因此不能把其 request bytes 当作真实玩家 token。

追加 `propose-kojo` 复用原 Workspace：只生成修改提案，
严格限定完整 literal PRINTL，条件/赋值/控制流/PRINTFORM 均不替换；
复杂内容仍保留原作者完整编辑路径。每个生成物理行加 PRINTL，
形似赋值/标签也只能作为文字，真实解释器需再次验证。无自动写回/新保存事务/第二DSL。

生产模块约千行以内，职责明确；使用标准库和原服务，无新增依赖/数据库/后台任务/插件总线。
JSON 协议失败可见，不记录秘密/模型原始错误正文，不自动重试收费或有副作用操作。
输入上限是字节预算，不伪造精确 tokenizer；预算是当前持久进程，不冒充账户每日费用上限。

## 实际本地验证

命令：
```
/usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -p test_ai_hybrid.py -v
/usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -v
python tools/check_repo.py
git diff --check
python tools/ci/measure_hybrid_ai.py --bundle <私有ERA.zip> --report <私有汇总.json>
```

新增52项方法通过，包括四种本机真实HTTP wire、独立JSONL进程、批准/离线重用、
原生动作单次性（单元 double）、旧源/旧会话/取消/迟到/权限/预算、原作者写回恢复。
全套结果及最终性能/指纹记录在 `ai-hybrid-evidence.json`。
初次原生源码测试夹具只建了空CSV目录，被原Bundle正确拒绝；补上原创GameBase.csv，
没有放松Bundle规则。系统 `/opt/pyvenv` 旧崩溃子进程测试超时；
同一未改基准在干净 `/usr/bin/python3` 3.13.5 184项通过，后续用相同解释器跑新代码。
不更改旧测试或延长门禁来掩盖该环境差异。
最后给干净解释器仅挂载相同锁定 Pillow 12.3.0 及其本地库，不引入旧 venv 启动钩子；
全套236项：234通过、2跳过（Windows专项、独立大文件）。
#41 + #37（含#30）+本轮独立组合333项：331通过、同两项跳过；所有图片测试实际运行。
这是Linux Python组合，不是dot/Godot组合；没有复制或提交任何二进制依赖/字体。

真实原ZIP只读重新索引4337活动文件，22原诊断保留，SHA前后不变。
没有发送私人原文/素材到模型，也没有执行上传EXE。

## 原生验收与远端

新增独立 `tools/ci/hybrid_ai.py` 在固定 gEmuera/Godot 下：
无sidecar默认 → classic零请求 → 本机HTTP/独立AI进程选择工作 →
原ERB结算reward/stamina → 疲劳不可用拒绝 → 模型超过原3秒计时的迟到拒绝 →
创作/审核/关服务端后本地重用 → 原作者服务精确写入/真实原ERB无API执行/恢复原字节。
带“FLAG:0 = 9000”的输出必须显示为文字，不能产生数值效果。
保留整段日志错误检查与唯一完整关闭记录，不只看中间 PASS。
现有 native/作者/存档/重启/MCP 流程没有删除或弱化。

此报告写于提交前。新远端结果须绑定最终 head、CI merge tree 与完整日志；
不能借用 #24/#41 的旧绿灯。真实云模型/缓存命中/生成质量未测，不因为本机HTTP成功而声称完成。
原生夹具不是完整蛇版NPC调度，当前CLI overlay也不是dot界面已呈现。
结束快照由 PR 精确 SHA 评论补全，报告不提前宣称远端成功。

## 不移除的后续验收

同一整合树、真正段落来源/分支事件、真实NPC调度安全点、前端采纳guard与设置、
剧情记忆/存档分支对齐、真实云缓存和成本、全部地图/作者变体/图层音频、
Skia/存档对照、可用编辑器GUI及发布。详见 `../MIGRATION_COMPLETION.md`。
回滚：不启动sidecar/用classic，或撤出本独立分支；原源包、现有存档与其他分支不变。
批准库/作者编辑是显式选择，撤回内容用独立库或原作者恢复服务，不自动清理玩家材料。
