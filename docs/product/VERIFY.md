# 验证手册：最短复现与发行证据

[总案](README.md) · [任务表](WORK.md) · [原质量规范](../QUALITY_GATES.md) · [发行门槛](RELEASE.md)

**小改动做小检查。** 一个文档链接查路径；简单布局调整复用既有场景对比；同一失误复用一个最小反例。旧用例已能判别就不新设套件。涉及持久数据、权限、线程、数值或 API 费用的改动才扩展相应回归。CI 的既有门槛不删除、不伪造；完整矩阵用在集成和发布，而不是每段文案。

## 在哪一棵树跑什么

从[继承清单](BASELINE.md)选择**包含该入口**的候选，记录精确 SHA、目标分支、是否组合树或有本地差异。路径均相对所选工程根；下列命令不是让人直接在文档主线执行未合入代码，也不自动授权下载或执行外部内容。

| 验证号 | 适用入口及操作 | 接收证据／不能证明什么 |
| --- | --- | --- |
| V0 管理与装配 | 主线 Python 3.11+：`python tools/check_repo.py`；按 SOP 提交前 `python -m unittest discover -s tests -v`，记录 skip 原因和未跟踪文件。候选树另对照其工作流、上游组合重复执行和 tree 差异 | 文档/工具可重跑，所有修改在声明范围；不会自动证明游戏兼容 |
| V1 盘点与加载 | B01 冻结单；#24 在私有副本 `python -m tools.content build --source .local/game.zip --database .local/inventory.sqlite`，目标库必须全新；核对布局、方言、加载顺序、版本升级、错误分桶 | 词法、解码、加载三份结果；目录/ZIP 对比，损坏、混合大小写与历史目录各有处置 |
| V2 等待与输入 | #11+ 的 `dotnet run --project tests/runtime/EraTW.Next.Runtime.Checks.csproj -c Release`；#24+ 另跑保序和两条原生入口（下方） | 合成与原生分列；计时刷新、旧会话、双击、竞争、超时和退出释放；MCP 通信不代表模型推理 |
| V3 规则与世界 | [W1、W2](GAMEPLAY.md) 以原生输入驱动两端，记录真实命令入口、候选、状态差、输出顺序、随机、分支和作者 | 每一条结果对应前置、来源与回执；拒绝/可用性分列，未解释差异进缺陷单 |
| V4 存档 | 独立副本跑同端重启和冷启动、旧→新、新→旧分开的读写、出错中断和退回原组合；分叉存档带/不带增强资料 | 核对人物映射、时间、位置、目标、关系、资源、标志、日程、规则包与下一行动；不能只比文件存在或只读入成功 |
| V5 表现 | dot 舞台按[界面矩阵](CLIENT.md)走实际键鼠、IME、窄窗、回看、计时、缺图、缺音频、转场；#32/41 可先跑 `python -m tools.content.backdrops --help`、`python -m tools.content.sprites --help` 定位实际入口 | 像素、时序、原生/现代同一行为、错绑与资源释放；帮助文本或静态导出不算实机播放 |
| V6 内容与作者 | 按 [T03](../reports/T03_KOJO_PROBE.md) 的固定版本和 [W3](GAMEPLAY.md) 操作；#34 `python -m tools.content.upstream_diff .local/old.zip .local/new.zip`；#30+ `python -m tools.content refresh --database .local/inventory.sqlite --output .local/next.sqlite --source .local/new.zip` | 旧代读取拒绝，增量和全建以相同版本比较指纹、记录多重集和诊断；不比较瞬时行 ID。无改保存、局部改动、不能编码、残缺 CSV、读权限丢失与恢复有反例 |
| V7 包和社区 | 非制作者按公开说明安装一份获准的角色口上变体，走正反条件、切换作者、重叠修改、升级、故障中止、退版、卸载和撤回 | K08/Q04 首发前演练与 O01 发行后真实投稿分账；角色复核、授权与旧档可恢复，纯背景包不能替代 |
| V8 AI | 按 [W4](GAMEPLAY.md) 先做断网、撤权、超时、坏输出、晚到和重复，再经批准做真实模型对照；#42 的命令以其审定文档为准 | 分列游戏状态差异、知情范围、模型调用与账单；真实游戏不等于真实模型，模拟用量不代替发票 |
| V9 发行与运维 | 按[放行单](RELEASE.md)从空白设备复原候选并演练故障，逐卷测下载/暂存/备份峰值与单卷空间不足；新人与维护者分别照公开步骤复验 | 候选身份、平台、性能原始统计、已知限制、安装/退回及支持记录；不允许只交作者开发机录像 |

### B03 交付的 CI（不是本次文档修改）

沿用候选树已有工作流，列明触发路径、必需状态名、平台、构建时间和维护人。源码/装配改动必须触发实际原生构建及原创 ERB 冒烟；工具与演出分别使用已有最短回归。公共 runner 只用原创/可分发输入，私人 B 的人工签认单独保存。Fork 无发布密钥，权限变化走 R2。

在获准的临时验证分支用一条可控的失败断言，记录目标分支规则如何拦截；修正后同一入口放行。路径过滤、跳过或未上报的必需检查不得显示为通过。只要尚未验证真实阻断，就只记录“工作流能跑”，B03 的 CI 子项仍未完成。检查名称或保护策略变更需维护者另行批准。

### 现有原生入口（#24 及包含该能力的树）

按[原生运行指南](https://github.com/Derstedt/EraTW-Next/blob/2d2c5a6417a52478994c4bc7f17a776ca72b85e4/docs/NATIVE_PLAYABLE.md)和所选树的 `.github/workflows/native-integration.yml` 准备独立可写的 gEmuera 工作副本，固定 `ff3ce7e090f33c8f935878765e345e9cf1b8904c`。明确设定 `GODOT_BIN` 为官方 Godot 4.7 Mono 的可执行路径。根运行时检查按根 `global.json`（.NET 10），演出项目目标 net8.0，原生上游按工作流单独选择 SDK 9 及所需 .NET 8 运行时/引用包。不要为过门槛修改目标框架。以下各步在 PowerShell 7.4+ 的独立脚本中运行，外部命令失败即停：

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
python tools/compose_gemuera.py .local/gemuera
python tools/compose_gemuera.py .local/gemuera
Push-Location .local/gemuera
try { dotnet build 'gemuera-c#.csproj' -c Debug } finally { Pop-Location }
Push-Location tests/presentation
try { dotnet run --project EraTW.Next.Presentation.Checks.csproj -c Release } finally { Pop-Location }
python tools/ci/native.py .local/gemuera
python tools/ci/native_control.py .local/gemuera
```

旧版 PowerShell 请逐条检查 `$LASTEXITCODE`。上游装配会改**专用检出**，原始游戏和作者目录不得当这个参数。不要并发给同一工作副本打 overlay 或争用同一测试档。复验既有作者恢复链、原生成功和关闭标记、过期选择拒绝及进程退出；另看导入阶段 stderr，分辨已知环境问题。交互样板入口 `python tools/run_player.py --upstream .local/gemuera`，未传 `--game` 使用仓库原创夹具，不是 T05 纸面稿或整包。

### 从最小轨迹到完整支持矩阵

每份证据绑定 `[基准组合，目标树，系统及硬件，配置，样本，操作序列，时间/随机策略]`。一张差异表至少含：

```text
样例：W1/COM400/阻断（仅演示记录格式，未运行）
前置：指定地点、选定作者、已绑定目标、AI关；原引擎处于同一等待种类
动作：选择原菜单中的该路径；若根本不展示，记录不可见，不伪造按钮
比较：原生拒绝/打断/到达，代价、时间、目标变化，下一等待和输出相对顺序
结果：旧端 not-run；新端 not-run；差异 unknown；需要兼容负责人提供相同起点
```

按 C0–C5 管理兼容范围。每个目标对象保存 `inventory → decoded → linked → executed → presented → differential → upgrade-tested` 七列；每列独立 `passed / failed / not-run / blocked`，附证据等级 D 文档、S 静态、T 可复现测试或 I 真实集成、SHA 和去标识附件位置。只有通过项进分子；不适用须在冻结前列原因和批准人，保留原始总量及调整后分母。新增版本/作者产生新行，旧证据不覆盖。不可判定路径保留待验，不用“未崩溃”代替。

**发行取样**：固定对象清单必须全部登记。每个承诺支持的角色变体、地图组、命令族、系统和升级方向指定代表流程；每个对象逐项做存在/归属/依赖检查，动态分支按风险选正常、拒绝和历史故障轨迹。高风险路径全验。只对明确集合报告覆盖，不把代表样例宣称为穷举。全量动态覆盖缺口作为持续维护清单；影响承诺核心行为的未验项阻断放行。

### 性能指标及建议起始预算（待实机校准，不是当前成绩）

| 关注点 | 测量 | 起始目标／超限动作 |
| --- | --- | --- |
| 常用探索与阅读 | 固定最低和推荐机，1080p，冷、热各 ≥3 轮；主线程、GPU、帧时间 P50/P95/P99/最大值 | 推荐机 60 Hz 目标帧 P95 ≤16.7 ms，最低机 30 Hz ≤33.3 ms；单帧 >100 ms 单列原因和录像，不能只报平均 |
| 输入响应 | 从本地按下到首个可见反馈；普通/长菜单与定时重绘分开 | P95 ≤100 ms；提交到原生结果另记，不提前伪造。限时输入比对基准的截止与消费 |
| 内容与更新 | 首启、首次索引、热查、重扫、导入、切图、读档、完整日模拟、磁盘和峰值内存 | 在版本相同、数据相同的对照上回退 >10% 需定位并批准；无基线先记录。热查询不能将全库或图片解码放入 UI 线程 |
| 长玩与失败 | 连续多日、重复切图和重启至少 20 次，记录句柄、显存、托管堆、日志占用与退出情况 | 无持续线性泄漏，无残留会话或旧输入；保留实际曲线和已知缓存上限 |
| AI | 断网及预算不足、真实请求首字/总时长、缓存读写、取消后账单 | 经典零外发、等待不延长原计时、费用可核对；超预算走本地。禁止将模型延迟算到原解释器耗时 |

Q03 必须在 Beta 前用具体 CPU/GPU/RAM、屏幕、驱动、电源模式、构建方式、预热、采样时长及同一条输入录像确定正式预算；不足以估尾分位时直接列样本。预算变更走 Issue，不能测完后静默调低标准。
