# 0.1.0-Alpha.1 内部试玩版 · Integration Implementation Plan

> [#158](https://github.com/Derstedt/EraTW-Next/issues/158) 是唯一进度源。Windows Snow 负责集成；子代理分工执行、只读复核，不能代替维护者确认或独立人审。按仓库 `eratw-plan`、`eratw-verify` 和 `eratw-handoff` 执行。日期：2026-12-14。风险 R2；先由子代理只读审查本计划、处理阻塞并复核，再取得维护者对该版本 Plan 的确认，之后才实施；禁止自动合并 main，合并必须另行授权。

**Goal:** 交付一个 main 派生、有来源清单、能复测和继续分工的候选 SHA；这不是发布授权。

**Architecture:** 保留 Godot 4.7 Mono + 固定 gEmuera 的原生权威；客户端只消费已观测事实，AI 预算不能传入单次离线阅读器。冻结已有交付，不把 100 多个 PR 当独立补丁重复应用。一个隔离候选保留输入祖先及署名，按一阶父提交分组审，不向贡献者分支写入。

**Tech Stack:** Windows、PowerShell 7、Python 3.13、.NET SDK 9 + .NET 8 Runtime、GitHub Actions；使用现有工具，不增加依赖、权限、网络提供商、存档字段或公共契约。

## 设计与边界

- 事实：主线仅有协作底座及文档；[上轮本机结果](https://github.com/Derstedt/EraTW-Next/issues/23#issuecomment-7675316916)的本地 tree `ecd7dd31565aa05f55356071190d4ffd4408e8e0` 是参考，不是可拉取 commit，未包含 #126 的两项 workflow 变更。上次基于客户端的补丁不能直接盖到主线。
- 方案：从 main 建 `integration/alpha1-candidate`，仅普通推自有分支，开一份面向 main 的 **Draft 集成对照**。不逐个改 base，不批量 squash，不让下游基于移动的 PR 头继续堆叠。只在候选经指定回归与审查后由 #158 公布完整 SHA 给团队；在此之前仅可按固定输入做独立研究。获准后每位下游由同一个公布 SHA 开独立兄弟分支，PR 明列 #158 依赖和写集，不以同伴分支为父。更新主线后重算基准和增量、重跑相关验证。候选变动重新记录 tree 和受影响门禁。
- 本轮写集：下表已有 Git 增量，另限本 Plan、`docs/reports/ALPHA1_INTEGRATION.md`、`tools/ci/ai_kojo.py`、`.github/workflows/bootstrap-checks.yml`、`.github/workflows/native-integration.yml`。禁止引入旧工作区未跟踪文件、私包、模型配置、截图、口上原件和存档。上游 `ff3ce7e090f33c8f935878765e345e9cf1b8904c` 只在 `.local/` 装配。Windows 与公开 CI 只共享脱敏数据与原创夹具。
- 未知：#1 目标 B、#2 正式契约、#7 权利、#97 导入退出超时、完整旧端对照均未解决。#20、#22、#110、#132 的历史失败记入报告，不借新绿灯抹掉。#149 Linux 专用弹窗驱动在 Windows 的失败仍是已知限制。候选不等于稳定主线。

## Chunk 1: 固定输入及可审查的整合

所有来源在 Derstedt/EraTW-Next。下表头提交由 Derstedt 账号提供；保留每条原历史中的作者，不将共享账号等同独立评审。每条来源在接入前实核 GitHub 原 base/head、作者、实际 merge-base、tree、差异、仓库许可与第三方边界、保留测试和排除项；未确认输入不得接入。逐项记录在验收报告；各层保存一阶父、二阶父、结果 tree、冲突决策、验证命令与失败证据。不得把源码授权扩大为上游再分发许可。

| 次序 | 来源与固定 head | 依据 / 范围 |
|---|---|---|
| 0 | main `4ef304323d2c0813922724ffce198066322830b1` | 保全 #12/#35/#77/#82/#148，含 PRO06 与许可记录 |
| 1 | #157 `e26020fc25679739a356ffac723e4669b872b908` | 共同祖先 `cbc77099260ea2ab1378420f7c94b659f1d8c26e`；已含 #11/#14/#16/#24/#28/#62/#78/#90/#137 的主干，禁止再叠 |
| 2 | #140 `a69578a679a0e67ecc37a41ec35f8d98e0bb369d` | 相对 #134 `ae9c34411dba15a514ef26efe4e8b45e3aa74478`，保留异步背景及测试 |
| 3 | #126 `e643c3cdf33a3dbd0dd32fca0091e8ef9728a312` | 相对 #90 `a7eb24f0dd4d197a60965382d49b483d5d5e98cd`，含 #120 共享账本与基准测量 |
| 4 | #156 `379012bcb1cc0ef6c1db08232b30f41947584849`、#153 `48c9e56747c3bc5425b2d2f7215271e25567d0f2` | W2 原创与 H06 比较器 |
| 5 | #149 `44599c99ad356003a2648570d47932c70a93bb28`、#147 `3d753b36ddd001b14abe5da80bc49c186048b75b` | 作者练习与隔离包管理 |
| 6 | #151 `5fc72e59e6d7c0e6e7286c886fcbd60307f07bee`、#152 `78ab14756f9abff3c859115a2722a2a7ba35b6d6` | 原创开发试装与契约样例；4–6 均相对 #137 `7d5ed067f6b590c5b9757f23d3bfe88395bb96f6` |

- [ ] 核验 `git status --porcelain`、`git merge-base HEAD <head>`、`git diff --name-status <base> <head>`。源 SHA 发生变化只标新版本待接收，不自动追入。登记开放 PR 的祖先覆盖、只含等价代码或未接入；#47/#50/#40 先查，不能因标题相似判已合。
- [ ] 单写者按表在自有工作树逐个 `git merge --no-ff --no-commit <head>`，审查 `git diff --cached --stat` 与 `git ls-files -u`，通过再 `git commit` 留来源与 Issue 引用。冲突仅准处理下述 CI 与一次性参数，其他冲突停在隔离区上报，不用整文件 ours/theirs、不强推或删除分支。每层验证父 SHA 和仅预期路径变化；每个工作包跑对应的下节最短回归。
- [ ] 完整候选相对 `ecd7dd3` 仅允许主线新增/修改的 7 个文件、计划、验收报告及两个 workflow；用 `git diff --name-status <参考tree> HEAD` 和具名 blob 对照。七项为 `THIRD_PARTY_NOTICES.md`、`docs/ONBOARDING.md`、`docs/reports/PRO06_B01.md`、`docs/reports/PRO06_B01_RECHECK.md`、`docs/reports/pro06-b01-evidence.json`、`docs/reports/T03_KOJO_PROBE.md`、`tests/fixtures/synthetic/t05-riverside-lantern.md`，逐项与 `4ef3043` 比较。异机不依赖本地树：按 #158 公布的分支 fetch，核对完整 commit 后独立检出，用 `git rev-parse HEAD^{tree}` 与 #158 结果对比；或按上表顺序从同一主线重建并使用候选中的已审计划、冲突解法及验收报告，逐层核对源码树。失败保留现场与上一通过层 SHA，停止下层接入。保留 #149 混合换行样本 `3fa4919c6bb2acfd0a57b2ff0351df83e01d7414`；普通 diff 的 CR 告警显式记录，其他文件不得出现新增空白错误。
- [ ] #34 差分、#37 含 #30 刷新、#41 含 #32 图集：不在本轮已测树，作为 B03 后续独立增量逐个适配、验证，不能报成已覆盖；#44 保留独立文档审查。旧 PR 暂不关闭、不改派；目标树最终确认后由维护者逐项裁决保留、替代或另送。祖先可达不是审查通过。

## Chunk 2: 两处集成风险与最小验证

- [ ] 复核已记录的失败：合并后 `python tools/ci/kojo_trace.py .local/gemuera --ai` 在 `_player_once` 拒收 `--budget-database/--budget-account`。该子进程明确只传 `--native-endpoint`、`--database`、`--profile`、`--library`；不更改生产 CLI、不删原断言，在线 sidecar 继续带预算。以真实七路、三次预览、四次本地模拟 HTTP、LOAD 迟到拒绝且不退款、迟到请求仍 settled、累计计费四次、unresolved=0 为门槛。只使用本机模拟提供者，cloudRequests 常量不单独证明零外联；无独立网络记录不作外联审计结论。
- [ ] CI 保留 #140 资源报告、#126 固定 #120 预算测量及 A03 报告、H04、H07、A01、W1 两轨和原失败策略。push 与 pull_request 的现有路径取并集并补 `tests/fixtures/w2_day/**`、`tools/ci/w2_day.py`，不扩权限或拉高时限；在原生已构建、导入后执行 `python tools/ci/w2_day.py .local/gemuera` 并要求退出 0。保留原 push 分支过滤，仅做 paths 并集静态核验；候选只凭实际 PR 运行验收，不能把 push 当已执行。保留 #140 `always()` 和资源缺件 `warn` 供失败诊断；成功路径另验资源证据齐全。A01/A03 分别检查输出文件存在且非空、任一缺件须失败，保留各制品白名单和留存天数。禁止把私人 A 交给 Actions。
- [ ] 基准/最终验收：`python tools/check_repo.py`、`python -m unittest discover -s tests -v`，记录 skips；`python -m unittest discover -s tests/fixtures/w2_day -p test_driver.py -v`；`python -B docs/reports/pro07-b06/verify.py` 与 `python -B docs/reports/pro07-b06/exercise.py`。重用原 H06 缺证据、作者冲突、包回退和试装损坏用例，不追加大量单测。
- [ ] 在隔离上游两次 `python tools/compose_gemuera.py .local/gemuera`，上游目录固定 SDK 9 构建 `dotnet build 'gemuera-c#.csproj' -c Debug`。设置临时 GODOT_BIN 后按原生 workflow 执行 `python tools/ci/native.py .local/gemuera`、`native_control.py`、`hybrid_ai.py`、`region_projection.py`、`world_movement.py` 完整演出参数、`w2_day.py`、`kojo_trace.py --ai`（均用同一项目路径，选项在后）；无设备时明确缺证。W2 需要无强停的两进程、购买拒绝和昨日改道，不能冒充真实 A。独立 `python -m tools.release.pro05.verify_native --prepare` 验两条路径和零随包 SDK。指定检查可由同树远端 job 补证，PR 需核对实际 checkout tree，不能用其他分支通过记录。任何失败留首个反例，停止晋级。
- [ ] 发布前检查：自审、子代理按规范与代码两轮只读复核，确认提交范围及隐私；只推候选分支并开 Draft，最终留完整 SHA/tree、命令/通过/跳过/未验、阻塞、更新日与下步。CI 未齐时仅称试验快照；独立人审、维护者放行前不合 main、不转正式版。回退：不采纳该候选、下游继续原固定 SHA，保留现场；不撤销用户工作、存档或费用账本。

## Chunk 3: Alpha.1 后续分工与放行

- [ ] dot 在 #49 接同名人物身份、窄屏裁切、兼容原菜单与阅读区重复、执行反馈；在 #133 接低配、首正确图时延。Web 接真实日常的库存、余额、日程投影，原生未结算不发最终状态。Pro01/02 分别实包日程和可信对拍；Pro03/04 分别 Windows 作者 UI 与隔离装包；Pro05 同一候选试装；Pro06/07 给 #1/#2 负责人提交裁决材料。协调与实现分开，未确认的负责人不代领。
- [ ] **内部试玩放行另验**：固定获准来源、缺件可定位、原创或用户自备授权内容不捆绑；普通用户无开发 SDK 的 Windows 干净环境可启动和退出，无 Key 默认零请求；真实授权副本从开局到一次消费/拒绝、次日、保存、关机重开读档及分叉，旧档不受损；双尺寸窗口、真人键鼠与中文输入、阻断缺陷、试装升级与卸载保档有证据。真实日程或干净机缺失时仅叫候选工程，不发 tag、Release 或可下载包。部署、依赖或权限变化需另行批准。
