# 验证手册：分级验证、最短复现与发行证据

[测试规模与批处理治理](../TESTING_GOVERNANCE.md) · [总案](README.md) · [任务表](WORK.md) · [原质量规范](../QUALITY_GATES.md) · [发行门槛](RELEASE.md)

按[测试治理](../TESTING_GOVERNANCE.md)选择本次适用入口。S0 文档核对真实 diff，复用已有仓库快检；S1 定向、S2 按共因批验，均复用已有适用证据。S3 完整矩阵仅用于获批准的发布，不是 D01 定向开发试装或日常 PR 的前置。

## 在哪一棵树跑什么

从[继承清单](BASELINE.md)选择**包含该入口**的候选，记录精确 SHA、目标分支、是否组合树或有本地差异。路径均相对所选工程根；下列命令不是让人直接在文档主线执行未合入代码，也不自动授权下载或执行外部内容。

| 验证号 | 适用规模档位 | 选择原则 | 适用入口及操作 | 接收证据／不能证明什么 |
| --- | --- | --- | --- | --- |
| V0 管理与装配 | S0–S3 | S0 只跑文档快检；工具改动选定向测试 | 主线 Python 3.11+：`python tools/check_repo.py`；管理工具测试按改动选择。仓库已有 Bootstrap CI 不变 | 管理检查不证明游戏兼容 |
| V1 盘点与加载 | S1 / S2 / S3 | 复用盘点；仅缺相关证据才运行 | B01 冻结单；#24 在私有副本 `python -m tools.content build --source .local/game.zip --database .local/inventory.sqlite`，目标库全新；核对布局、方言、加载顺序、错误分桶 | 词法、解码、加载三份静态全量结果；S2 优先使用已有盘点和聚类清单 |
| V2 等待与输入 | S1 / S2(汇总) / S3 | 仅在相关输入行为缺证据时 | #11+ 的 `dotnet run --project tests/runtime/EraTW.Next.Runtime.Checks.csproj -c Release`；#24+ 另跑保序和两条原生入口（下方） | 合成与原生分列；计时刷新、旧会话、双击、竞争、超时和退出释放；MCP 通信不代表模型推理 |
| V3 规则与世界 | S1 / S2(抽样) / S3 | 先用现有证据；必要时选代表样本 | [W1、W2](GAMEPLAY.md) 以原生输入驱动两端，记录真实命令入口、候选、状态差、输出顺序、随机、分支和作者 | 每条抽样结果对应前置、来源与回执；同共因其余对象记 `inherited-from-cluster:<id>` |
| V4 存档 | S1(改存档时) / S3 | 仅改存档或发布时执行 | 独立副本跑同端重启和冷启动、旧→新、新→旧读写、出错中断和退回原组合 | 核对人物映射、时间、位置、目标、关系、资源、标志、日程与下一行动；不能只比文件存在 |
| V5 表现 | S1(改 UI 时) / S3 | 仅改 UI 或发布时执行 | dot 舞台按[界面矩阵](CLIENT.md)走键鼠、IME、窄窗、回看、计时、缺图、缺音频、转场；#32/41 可先用 `python -m tools.content.backdrops --help`、`python -m tools.content.sprites --help` 定位入口 | 像素、时序、原生/现代同一行为、错绑与资源释放；帮助文本或静态导出不算实机播放 |
| V6 内容与作者 | S1 / S2 / S3 | S2 按共因选有效证据 | 按 [T03](../reports/T03_KOJO_PROBE.md) 固定版本和 [W3](GAMEPLAY.md) 操作；#34 `python -m tools.content.upstream_diff .local/old.zip .local/new.zip`；#30+ `python -m tools.content refresh --database .local/inventory.sqlite --output .local/next.sqlite --source .local/new.zip` | 旧代读取拒绝，增量和全建以相同版本比较指纹、记录多重集和诊断；无改保存、局部改动、编码边界有反例 |
| V7 包和社区 | 定向功能验收 / S3 | 只选当前包契约或放行范围 | 非制作者按说明操作获准内容，按需要验证正反条件、冲突、升级、退版和撤回 | K08/Q04 首发前定向演练与 O01 发行后真实投稿分账；日常 PR 不展开完整矩阵 |
| V8 AI | S1(改 AI 时) / S3 | 仅改 AI 或发布时执行 | 按 [W4](GAMEPLAY.md) 先做断网、撤权、超时、坏输出、晚到和重复，再经批准做真实模型对照；#42 命令以其审定文档为准 | 分列游戏状态差异、知情范围、模型调用与账单；真实游戏不等于真实模型 |
| V9 发行与运维 | S3 完整放行 | D01 仅做该卡定向开发试装；Q03 性能按里程碑执行 | 按[放行单](RELEASE.md)复原候选，验证安装、容量、升级与退回 | 开发试装、源码验证和发行制品验收分别记证据 |

**V0 取证示例：** 在实际产出证据的检出目录运行 `git --no-replace-objects show -s --format="%H %T %P" HEAD`，依次读提交、源码树和可见的父提交。PR 的合成提交不等于提案分支顶端；本地未提交的改动也不在该树中。

在[浅检出](https://git-scm.com/docs/shallow)的历史边界，`%P` 可能为空，不能据此认定是根提交。`git rev-parse --is-shallow-repository` 只说明仓库是否为浅仓库。需要核对时，在本地查看 `git --no-replace-objects cat-file commit HEAD`，只摘录首个空行前的 `tree` 和按原序排列的 `parent` 行。父提交 ID 不代表本地已有对应对象，也不能单凭它确认合并组成员。

### 渲染适配反例（仅在改动渲染适配时按 S1/S3 执行）

未来 [AI 渲染适配](AI.md#受限-ai-渲染适配) 的验收复用 V2/V5/V8 原创轨迹，分为通过的演出变体与必须拒绝的提案。对照原版的原生输入/收据、等待与计时，而不只比较截图。

- 正例：长短台词、暖纸/夜景及减少动态可以变化；相同键鼠输入、Tab、Enter/继续、Esc/返回和 IME 组合不变。定时等待照常前进；装饰层不抢焦点，原生兼容入口始终可达。
- 反例：要求改核心 .cs/键位、抢焦点、增加隐形热点、过期基线/错场景、未知资源、超预算、编译或渲染失败。记录未激活或明确退回；同一等待的选择、已消费请求、历史和玩家档不被重放、覆盖或重复提交。
- 证据：绑定基线、提案范围、验证结果、所启用版本与退回版本。仅用模型生成 diff、静态编译或截图均不能替代原生交互；发布版须有稳定的内置/原生退回路径。

### B03 交付的 CI（不是本次文档修改）

沿用候选树已有工作流，列明触发路径、必需状态名、平台、构建时间和维护人。源码/装配改动必须触发实际原生构建及原创 ERB 冒烟；工具与演出分别使用已有最短回归。公共 runner 只用原创/可分发输入，私人 B 的人工签认单独保存。Fork 无发布密钥，权限变化走 R2。

在获准的临时验证分支用一条可控的失败断言，记录目标分支规则如何拦截；修正后同一入口放行。路径过滤、跳过或未上报的必需检查不得显示为通过。只要尚未验证真实阻断，就只记录“工作流能跑”，B03 的 CI 子项仍未完成。检查名称或保护策略变更需维护者另行批准。

### 现有原生入口（仅在相关行为缺证据时选用）

按[原生运行指南](https://github.com/Derstedt/EraTW-Next/blob/2d2c5a6417a52478994c4bc7f17a776ca72b85e4/docs/NATIVE_PLAYABLE.md)和所选树的 `.github/workflows/native-integration.yml` 准备独立可写的 gEmuera 工作副本，固定 `ff3ce7e090f33c8f935878765e345e9cf1b8904c`。明确设定 `GODOT_BIN` 为官方 Godot 4.7 Mono 的可执行路径。根运行时检查按根 `global.json`（.NET 10），演出项目目标 net8.0，原生上游按工作流单独选择 SDK 9 及所需 .NET 8 运行时/引用包。不要为过门槛修改目标框架。

> 下列是可选入口，不是一组必跑命令。仅在装配或原生行为受影响且尚无适用证据时，选能回答问题的那条；若交给验证方，使用独立副本。

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
python tools/compose_gemuera.py .local/gemuera
Push-Location .local/gemuera
try { dotnet build 'gemuera-c#.csproj' -c Debug } finally { Pop-Location }
Push-Location tests/presentation
try { dotnet run --project EraTW.Next.Presentation.Checks.csproj -c Release } finally { Pop-Location }
python tools/ci/native.py .local/gemuera
python tools/ci/native_control.py .local/gemuera
```

旧版 PowerShell 请逐条检查 `$LASTEXITCODE`。上游装配会改**专用检出**，原始游戏和作者目录不得当这个参数。**严禁多个并发子代理同时对同一 `.local/gemuera` 打 overlay 或争用同一测试档。** 交互样板入口 `python tools/run_player.py --upstream .local/gemuera`，未传 `--game` 使用仓库原创夹具。

### 证据记录与共因聚类支持矩阵（精简版，禁止逐条实机穷举）

证据沿用现有回执，能查到实际验证树、环境、输入、样本和结果即可。

```text
样例：CLU-004 / W1-COM400（演示格式，未运行）
档位：S2（影响 142 个口上；本例选 2 个代表样本）
动作：复用已有静态证据；按需选代表样本对照
结果：代表样本 passed (T-cluster-sample)；其余 140 项 inherited-from-cluster:CLU-004
```

- **S2 批量任务**：复用已有清单；缺哪项证据就补哪项。按同一输入记录新增、退化、净增和耗时。聚类继承不算逐条实机；不为填七列表逐个跑。
- **S3 发布里程碑**：才允许由自动化工具汇总 C0–C5 的完整七列支持矩阵（`inventory → decoded → linked → executed → presented → differential → upgrade-tested`），每列独立标 `passed / inherited-from-cluster:<id> / failed / not-run / blocked`，附证据等级 `D / S / T / T-batch / I` 与 SHA。新增版本/作者产生新行，旧证据不覆盖。
- **发行取样原则（S3）**：固定对象清单全部由脚本登记；每个承诺支持的角色变体、地图组、命令族和升级方向只测**代表流程与高风险路径**，不要求也不允许人工对数千个口上做逐条实机穷举。只对明确集合报告覆盖，不把代表样例虚报为逐条穷举。

### 性能指标及建议起始预算（仅 S3 发布前校准，日常/批处理禁止执行）

| 关注点 | 测量 | 起始目标／超限动作 |
| --- | --- | --- |
| 常用探索与阅读 | 固定最低和推荐机，1080p，冷、热各 ≥3 轮；主线程、GPU、帧时间 P50/P95/P99/最大值 | 推荐机 60 Hz 目标帧 P95 ≤16.7 ms，最低机 30 Hz ≤33.3 ms；单帧 >100 ms 单列原因 |
| 输入响应 | 从本地按下到首个可见反馈；普通/长菜单与定时重绘分开 | P95 ≤100 ms；提交到原生结果另记，不提前伪造 |
| 内容与更新 | 首启、首次索引、热查、重扫、导入、切图、读档、峰值内存 | 同版本同数据回退 >10% 需定位并批准；热查询不阻塞 UI 线程 |
| 长玩与失败 | 连续多日、重复切图和重启至少 20 次，记录句柄、显存、托管堆与退出情况 | 无持续线性泄漏，无残留会话或旧输入 |
| AI | 断网及预算不足、真实请求首字/总时长、缓存读写、取消后账单 | 经典零外发、等待不延长原计时、费用可核对；超预算走本地 |

Q03 仅在 Beta/RC 阶段（S3）用实机确定正式预算；日常 PR 与 S2 批量修复严禁触发本节压测。
