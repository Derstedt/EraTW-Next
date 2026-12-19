# 离线优先的双层 AI 与口上协同

状态：#42 实验性后端。基准 #24 `2d2c5a6417a52478994c4bc7f17a776ca72b85e4`。
这是现有 native / content / authoring 的可选调用方，不是第二个世界、解释器或存档系统。
实际交付和未完成门禁见 [本轮复核](reports/AI_HYBRID_REVIEW.md)、
[迁移完成矩阵](MIGRATION_COMPLETION.md)。UI / 主题 / 字体继续由 dot #28 负责。

## 1. 三条运行路径与两个生产层

**原游戏层始终存在**：原 VM 先判断条件、随机、角色行为、时间消耗和数值，
原口上实际运行。不能因为文本被 AI 润色，就跳过包含赋值/调用/分支的原函数。
没有 API、关掉 AI 或删除整个 `tools/ai`，原玩家入口仍正常执行原内容。
这不是“先请求失败，再退回一款简化游戏”。

**创作层**：缺失/稀疏内容由作者确认；读取具体作者变体与角色资料 → AI 草稿 →
人工检查 → 原生语法/隔离流程验证 → 发布可复用的口上或演出包。
真正的长期成果是版本化内容，不是无限增长的聊天上下文。
本轮落地两条去向：
1. `bake` 草稿显式审核后进入纯文本/已注册 cue ID 的本地库，`offline` 零模型调用重用。
2. `propose-kojo` 把已审核草稿转换为现有作者服务的精确字节修改提案，
   仅替换所选完整 `PRINTL` 语句；复用 preview/apply/restore，不另写保存事务。
   导出后的 ERB 正常由原解释器运行，不需要 AI 服务在线。

**运行层**：只在明确事件边界请求可选叙述或决策。返回内容不能直接执行代码、改变量或重放动作。
先查本地已审内容，再按设置决定是否请求模型；不是逐帧、逐键、每次80ms菜单重绘都调用。

这里的 literal-only 转换是常见文本增强的快捷入口，不是取消复杂 ERB 创作。
新增条件、完整剧情、互动、效果、角色日程仍通过已有 `tools.authoring` 的完整源码范围编辑，
经原解释器校验/隔离预览/差异审查后作为 mod 安装。运行中模型无这些写权限。
本轮没有实现一个能自动验证任意新剧情程序的编译器。

## 2. 用户可选模式

| 模式 | 本地已审内容 | 默认模型请求 | 行动 |
|---|---|---|---|
| `classic`（默认） | 不读取 | 0；不打开 provider/profile/catalog | 全部原游戏 |
| `offline` | 精确命中后使用 | 0，即使配置了 key / `--network` | 全部原游戏 |
| `manual` | 优先复用 | 玩家明确请求才润色/创作 | 单独授权 |
| `gaps` | 优先复用 | 仅作者声明 empty/sparse 的槽位 | 单独授权 |

是否润色和是否接管角色决策是两个独立开关。
`--allow-npc-choices` 不授权代替玩家；玩家代理还须 `--allow-player-choices` 与当次 `manual:true`。
有 key 不会自动打开网络或接管角色。批量创作与游玩成本分开。
推荐用户体验：默认 classic；愿意采用内容包时 offline；在线默认手动，
再由玩家选择“只补空缺”或在明确授权的 NPC 模式运行。全局自动重写不应成为初始设置。

`authored`、`empty`、`sparse`、`silent`、`unknown` 是安装的作者/玩家策略，不接受模型更改。
短句、空白或无同名函数不能自动推断 empty；故意沉默、未命中的条件、
不同作者变体、隐藏事件和动态调用必须区分。没有此证据时维持 unknown。
自动覆盖率/任务发现还需实际分派追踪，不能拿静态函数计数假装判定了缺口。

## 3. 行为和数值怎样由 AI 参与

单次顺序是：
**原规则暴露当下可选动作 → AI 提议 choice → 原 mailbox 检查并消费 →
原规则再次检查并结算 → 新快照/回执证明结果 → 之后才可围绕结果叙事。**

模型不能输出 `{"affection_delta":999}` 并直接写入好感。
可以选择“谈话/工作/休息”等原命令，或选择经作者审核新增的领域命令；
命令有前置条件、成本、目标、效果、默认行为和确定性结算。这样 AI 能影响数值，
但改变数值的权威仍是游戏，不是自然语言。新效果不是永久禁止，而是先注册成真实规则扩展。

本轮只调用现有 `NativeClient.choose`，**不新增任意函数 CALL 或变量写接口**。
动作结果和文本严格分离：`queued / effects=pending` 不是已完成；
原生 `handled` 仅是输入已消费，还需新世界字段验证实际结果。
失联为 `delivery_unknown`，不自动重试；相同决策任务不会因穿插一次文本请求而再次投递。

真实蛇版 NPC 自主调度未必经过玩家 `INPUT` 菜单。
因此不能给玩家菜单贴上 npc 标签，就宣布全部人物已获得自主行为。
本轮新增原创 `AI_NPC_DECISION` 夹具验证完整协议/原生结算；真实蛇版需逐个角色行动调度安全点适配：
明确 actor、原候选行为/默认决策、状态版本、截止点、消费回执。
关闭 AI 时直接走原默认算法，不能为了等模型新增停顿。
开启时可提前准备提议，到原安全点仍无有效结果就走原默认算法；
不得暂停/重写原计时器以掩盖模型迟到。此实际迁移仍在完成矩阵。

## 4. 已有接口

模块分工：
- `context.py`：精确文件 revision、函数/发生序号与 native source 检查、固定前缀、采纳 guard。
- `runtime.py`：模式/权限/预算、先查本地、一次请求、过期丢弃、原生受约束选择。
- `providers.py`：四种显式 wire、小型标准库 HTTP 适配、usage，不重试、不记录 key/正文。
- `library.py`：纯文本草稿、精确审核 hash、不覆盖发布、离线读取。
- `authoring.py`：复用 Workspace 的 literal ERB 修改提案；没有第二份保存逻辑。
- `__main__.py`：UTF-8 JSONL 持久进程与独立人工审核命令。

安装 profile 示例（所有 revision/键必须从自己的真实内容和观察 profile 取得）：

```json
{
  "namespace": "my-save-branch-01",
  "slot": {
    "path": "ERB/MAIN.ERB",
    "function": "AI_SETTLED",
    "revision": "<64位实际文件SHA256>",
    "occurrence": 0,
    "coverage": "authored",
    "actor": "npc",
    "actor_key": "npc",
    "cues": ["smile"],
    "bake": true,
    "reuse_keys": ["branch"],
    "references": []
  },
  "character_notes": "作者核对的人物设定；不放 key。"
}
```

`references` 默认空，表示模型不收到整个函数源码；实时叙述依据原 VM 实际输出。
创作/润色需要引用某段原稿时，以既有内容服务取得真实字节范围，
在本地策略明确列出。范围必须位于该函数、字符边界正确，且原文件 revision 一致。
不要把未执行的所有分支当作本场景既成事实。

源位置来自 native，而非用屏幕文字猜函数。仅当实际 catalog 中 basename 唯一时，
才接受原生仅报告文件名的情况；同名不同路径拒绝猜测。
当前协议的 source 是等待点；若真实口上已返回另一个菜单函数，不能伪称该菜单就是原口上。
需要后续将原生有序日志的执行来源/分支身份传到段落完成事件；本轮不伪造该挂点。

`namespace` 隔离个人存档/分支材料。实时内容以全部观察状态、原文、记忆、来源等精确匹配，
不按近似好感或模糊语义复用。可移植创作必须显式 `bake`：
只给模型作者声明的复用绑定，不给临时记忆/屏幕/时间；
NPC 身份自动加入绑定，避免同一分支跨角色串线。
作者必须列全相关条件/变体字段；这份声明不是自动程序依赖分析。
不确定就只做精确 live 复用，不把剧情事实提升为通用口上。

```sh
# 既有命令创建只读目录；配置原 native 玩家并生成本机 endpoint。
python -m tools.content build --source /private/game --database /private/catalog.sqlite

# 不访问任何可选 AI 配置；也可以完全不启动此 sidecar。
python -m tools.ai serve --native-endpoint /private/native.json

# 持久进程：预算跨下面的多次 JSONL 请求累计，而非每条命令重置。
python -m tools.ai serve --native-endpoint /private/native.json \
  --database /private/catalog.sqlite --profile /private/profile.json \
  --library /private/approved --mode manual \
  --provider /private/provider.json --network
```

stdin 每行一个请求，stdout 每行一个结果：
```json
{"operation":"narrate","manual":true}
{"operation":"bake","manual":true}
{"operation":"status"}
```

`bake` 的结果中取 `draft` 独立保存后审查；不是把外层结果整体当草稿。
审批不在服务请求/model tool 中开放：
```sh
python -m tools.ai approve --draft /private/reviewed.json \
  --reviewed-id <实际draft_id> --library /private/approved
```
同绑定已有不同批准版本时明确冲突；撤下旧文件/另建库是人工操作，不自动覆盖。
hash 证明字节未变，不证明内容质量、真实审查或作者签名。

继续转为原生口上：
```sh
python -m tools.ai propose-kojo --workspace /private/author-copy \
  --draft /private/reviewed.json --reviewed-id <实际draft_id> \
  --start <完整PRINTL行的起始字节> --end <含换行的结束字节>
```
阅读完整 `diff`，用真实解释器在隔离副本校验；返回的 `apply_request` 才能显式交给
`python -m tools.authoring --workspace ... --allow-write`。
错误编码、旧 revision、非整行、条件/赋值/格式化 PRINTFORM 等均不替换。
每个生成物理行加 literal `PRINTL`，形似赋值/标签的文字也只是文本。
cue ID 留在可选表现包，不伪称原 ERB 已有新图层系统。

## 5. 省 token 的优先级

1. **避免不必要调用**：原作完整就优先原作；已审核库命中时不联系供应商；
   同一段落当前结果复用；状态刷新不等于新叙事任务。取消/错误没有自动“再润色一次”。
2. **创作沉淀**：生成一次、复核、打包，再让原游戏执行。不要永久在线重写已经稳定的口上。
   可在以后用适合的低价模型/批处理做脱离游玩的创作，需另测具体端点能力。
3. **小上下文**：规则 + 当前角色/作者变体 + 已实际输出的口上 + 必要状态/近期事件/检索记忆；
   不发全体角色、全部口上、每张图或完整无限聊天。默认不发送整个 ERB 函数的未执行分支；
   仍核验完整文件版本和函数位置。创作资料通过 `references:[[start,end],...]` 明确选取
   函数内原始字节范围，不擅自猜条件；作者说明在 `character_notes`。
   必要事实/已发生输出不能为了压缩被偷偷截断，超预算应调整事件粒度/明确预算。
4. **缓存前缀**：固定规则和资料在前，易变状态/记忆/任务在后；排序稳定；
   时间戳、请求编号不混进固定前缀。不要为了缓存门槛塞无用填充。
5. **观察真实账单**：读取 usage、cached/write/output、次数、延迟；
   由实际模型费率计算成本，不把字节估算称 tokenizer 结果，不承诺缓存命中率。

本地内容库 != 模型输出临时缓存 != 供应商 KV 缓存。
KV 命中仍要生成输出；不会记住已审核台词，也不会把一次提议变成游戏事实。
客户端连接复用/previous response/session id 也不能替代真实 cache usage 证据。

供应商能力按 2026-12-13 实际官方文档核对，**模型、端点、代理能力须显式选择**：
- OpenAI Responses 新式显式断点：`prompt_cache_options` + 稳定内容块的
  `prompt_cache_breakpoint`，本适配提供 explicit-30m / explicit-12h。
  不是所有 OpenAI-compatible 端点都接受；default 不发送扩展，chat 的 key 也需明确开启。
- Anthropic Messages：固定块 `cache_control` 5m/1h。其 `input_tokens` 不含读/写缓存，
  本工具按已报告字段单独规范化。
- Gemini Interactions：本适配采用其 implicit 路径，读取 `total_cached_tokens`；
  不把旧 generateContent 的 explicit cachedContent 参数错发到这个端点。

参考原文：
https://developers.openai.com/api/docs/guides/prompt-caching
https://platform.claude.com/docs/en/build-with-claude/prompt-caching
https://aistudio.google.com/docs/caching
https://aistudio.google.com/docs/interactions-overview

本轮没有密钥/真实云模型请求，因此只有 wire conformance 和本机 HTTP 实测。
没有把模型质量、真实缓存命中、转发平台保留参数、供应商账单或隐私条款声称已验证。
模型/缓存价格不硬编码；遇不支持参数直接显式回退原游戏，不偷偷换模型或重试付费请求。
理想条件下同一前缀重复 n 次的输入成本可比较：
`S*P_write + (n-1)*S*P_cached + n*D*P_input`，
再加每次输出 `O_i*P_output`、适用存储费。S/D/O 是实际 token，不是中文字数。
n、有效期和命中率不够时，长 TTL 未必省钱；本地内容命中则连输出费用都没有。

provider.json 示例（仅示意，endpoint/model 必须填实际已支持组合）：
```json
{
  "endpoint": "https://your-provider.example/v1/chat/completions",
  "model": "your-model",
  "wire": "chat",
  "key_env": "ERATW_AI_KEY",
  "cache": "default",
  "timeout": 15,
  "max_output_tokens": 512,
  "max_input_bytes": 32768,
  "max_response_bytes": 1048576
}
```
`--network` 才允许发送选定内容。key 只从命名环境变量读取；不接受模型传入 endpoint/key。
远端需 HTTPS，本机 HTTP 可用；禁止跟随重定向泄露认证。网络错误正文不入输出。
输出 token 以 provider 的上限参数约束，输入以明确可配置 UTF-8 字节上限约束；
它不是精确 token 或金额预算。会话次数/输出额度仅对这个持久 sidecar 生效，
重启会重置；不是账户级/每日金额上限。超时费用不明时保留预留额度。
取消阻止采纳，不保证中止服务端推理/计费；socket 到配置超时才结束。

## 6. 前端采纳与记忆边界

返回 `original` 完整保留，`overlay` 只是一项可选 literal 文本/注册 cue 提议。
前端应在段落/决策事件的工作线程请求，**在实际显示时再次核对最新 live_guard**，
不能用“服务返回时有效”代替“后来显示时仍有效”。以纯文本显示，不执行 BBCode/HTML/代码；
cue 映射只驱动表现，不提交游戏操作；失败时保留原文、完整选择、焦点及原计时器。
本轮没有修改 dot 场景，因此此 UI 消费端仍待其分支接入和实际呈现验收。

机械 Schema 校验只约束可执行权限，不能证明生成文句完全符合人设/事实。
原文可查看、人工编辑可撤回；重要原作节点可锁为 authored/silent，不自动改写。
生成文字不能自动写入权威记忆。后续记忆系统应记录 native 已完成事件/来源/存档分支，
区分已发生事实、角色信念和未实现提议；读档后不串到另一路线，
不能自动把一次润色中的“承诺/关系变化”算作真发生。

运行时当前是显式 single-flight 的同步工作线程 API / JSONL 服务，
不引入隐藏 watcher、轮询任务、自动调用、第二定时器、数据库或服务集群。

## 7. 复跑

```sh
python -W error::ResourceWarning -m unittest discover -s tests -p test_ai_hybrid.py -v
python -m unittest discover -s tests -v
python tools/check_repo.py
python tools/ci/measure_hybrid_ai.py --report /private/measurements.json
# 固定源码 compose/build 后，GODOT_BIN 指向核验的 Godot Mono：
python tools/ci/hybrid_ai.py /private/compiled-gemuera
```

真实素材静态检查可加 `--bundle /private/eratw.zip`，只输出汇总。
绝不把该静态 source preparation 说成真实口上分支执行。
公开 CI 只运行原创场景、本机 HTTP。基准、通过/跳过/失败和最终 SHA 在审查记录及 PR。
