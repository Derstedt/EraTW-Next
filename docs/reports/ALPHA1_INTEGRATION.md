# 0.1.0-Alpha.1 集成验收与重建记录

2026-12-14 · Windows Snow · `integration/alpha1-candidate` · [#158](https://github.com/Derstedt/EraTW-Next/issues/158 "维护者批准了 R2 计划，候选基线与放行分开处理。") / [已审计划](../plans/ALPHA1_INTEGRATION.md) `93293c8`。**仅限候选工程，未放行。** 规范与质量的模型复核不计独立人审。以下本轮实测绑定报告前代码，不沿用 #23 绿灯：

- main `4ef304323d2c0813922724ffce198066322830b1`，保留 #12、#35、#77、#82、#148。
- 代码 `09f23ebe2e655ff12fb5261caeefc4e5d88aa242`，tree `26f4eccf8ec5fdee5aa85f358eae25e08761e61a`。含本报告的提交与 tree、实际 PR 检出树、远端作业及未完项统一由 #158 追补。

## 九个输入与重建顺序

按本轮 `inputs.json` 与 `pulls.json` 静态快照核对：九项均为 Derstedt/EraTW-Next 开放 PR，作者账号 Derstedt、头提交作者 Elian Derstedt，原 base 均是各自 head 的祖先。保留原历史署名。九个 head 与代码树的 [MIT 许可](../../LICENSE) 同一 blob `bce5dc23f6`；只按本仓原创贡献范围使用，不涵盖引擎、外部编辑器、字体或游戏内容，另见[第三方边界](../../THIRD_PARTY_NOTICES.md)。

P1 为接入前候选，P2 为冻结的 PR head；交点是 `git merge-base P1 P2`，不拿 PR 原 base 代替。单亲行是计划及两次必需适配，不能跳过。结果列均为 tree 前缀。

| 层 | 原 base | P1 | P2 / head | 实际交点 | 提交 | 结果 tree |
|---|---|---|---|---|---|---|
| 计划 | — | `4ef304323d` | — | — | `93293c8248` | `a46c7b69b1` |
| #157 | `17aa76fd12` | `93293c8248` | `e26020fc25` | `cbc7709926` | `12bf0a1fa8` | `b0b079abd9` |
| #140 | `ae9c34411d` | `12bf0a1fa8` | `a69578a679` | `ae9c34411d` | `010327a3df` | `47040504ba` |
| #126 | `8bef013457` | `010327a3df` | `e643c3cdf3` | `a7eb24f0dd` | `eebfb98112` | `b68554fee4` |
| 离线参数 | — | `eebfb98112` | — | — | `38cd79cdab` | `fa2dae64d6` |
| #156 | `7d5ed067f6` | `38cd79cdab` | `379012bcb1` | `7d5ed067f6` | `1396cfddba` | `16d138ac80` |
| W2 CI | — | `1396cfddba` | — | — | `cfdc874b67` | `17ef3138c0` |
| #153 | `7d5ed067f6` | `cfdc874b67` | `48c9e56747` | `7d5ed067f6` | `1cb9ee57f6` | `53992da327` |
| #149 | `7d5ed067f6` | `1cb9ee57f6` | `44599c99ad` | `7d5ed067f6` | `047befe862` | `393597f212` |
| #147 | `7d5ed067f6` | `047befe862` | `3d753b36dd` | `7d5ed067f6` | `749c149be7` | `c6394f499b` |
| #151 | `7d5ed067f6` | `749c149be7` | `5fc72e59e6` | `7d5ed067f6` | `bffd8719be` | `8007ae565d` |
| #152 | `7d5ed067f6` | `bffd8719be` | `78ab14756f` | `7d5ed067f6` | `09f23ebe2e` | `26f4eccf8e` |

**异机复核。** 等 #158 公布后在独立副本 `git fetch origin integration/alpha1-candidate`，核对公布的完整 SHA（不跟随移动头），用 `git show -s --format='%H %P %T'` 查看检出结果。以下命令展开表中提交、双亲、结果树及每个输入的源树和作者：

```powershell
$code = '09f23ebe2e655ff12fb5261caeefc4e5d88aa242'
git log --first-parent --reverse --format='%H %P %T %s' 4ef3043..$code
foreach ($m in (git rev-list --first-parent --merges --reverse 4ef3043..$code)) {
  git show -s --format='%H %T %an' "$m^2"
  git merge-base "$m^1" "$m^2"
  git diff --name-status "$m^1" $m
}
```

**逐层重建。** 在干净隔离副本 `git switch -c rebuild-alpha1 4ef304323d2c0813922724ffce198066322830b1`。自上而下，单亲行 `git cherry-pick <提交>`；双亲行先核 `git diff --name-status <原base> <P2>`，再 `git merge --no-ff --no-commit <P2>`。仅 #126 有双侧整合，按下节和 `git show --cc eebfb98` 逐段核对，暂存解冲突路径；其余八层无额外冲突解法。核 `git ls-files -u` 为空、`git diff --cached --stat` 符合范围后 `git commit -C <提交>`。每层以 `git rev-parse 'HEAD^{tree}'` 比原结果，提交时间可使 SHA 不同。最后单独重放 #158 登记的报告提交。交点、树或回归不符即停，保留首例与上次通过层。

## 接入范围与验收

下表是同一代码树上的证据，不表示每个旧 PR 或中间层单独跑过。原生判定归固定 gEmuera，客户端只展示观察值。

| 来源 | 保留与实测 | 排除或缺证 |
|---|---|---|
| #157 | W1 图集、同名人物、只读查看与目标分离，基础及完整演出两轨退出 0 | #11/#14/#16/#24/#28/#62/#78/#90/#137 已是其祖先，不重复叠加；非实包或真人验收 |
| #140 | #134 上的异步背景、渲染测试；原生与工作集记录各 5 条 | 不带私有图像；无物理 GPU 或低配性能结论 |
| #126 | 原 base #120，实际从 #90 接入共享预算与查询测量；A03、A01 通过，见下 | 不改生产 CLI 或线上策略，不证明真实账单、云模型或远端性能 |
| #156 | #137 上原创 W2：余额 10→3、再购拒绝，昨日存档冷读改赠另一人，两进程均退出 0、无强停，源未改 | 非真实 A 的日程、旧档或 UI 对照 |
| #153 | H06 离线比较器 6 项通过，含双方缺证不得通过 | 无可信旧端实录，不据此宣称对拍一致 |
| #149 | 原创作者面板 16 项通过，含保存冲突、恢复与只读重开 | 不带外部编辑器或口上；Linux 专用弹窗驱动在 Windows 的既有失败未消除 |
| #147 | 原创包隔离预演 14 项通过，含升级、回退及篡改拒绝 | 不装入真实目录；Linux 链接用例跳过，Windows 重解析点与 ACL 待验 |
| #151 | D01 原创试装，含损坏防护；独立原生两路径均 PASS，`stagedSdkCount=0` | 开发机仍用 SDK 构建，不是无 SDK 干净机或可分发安装包 |
| #152 | 三份契约的正反样例及生产消费脚本入树 | 不批准 #2；本轮脚本结果未见于状态表，待 #158 补证 |

**#126 冲突与参数。** `native-integration.yml` 合并两侧触发与证据要求，`tools/ci/ai_kojo.py` 同时保留客户端断言与 `sharedBudget`。原反例为 `kojo_trace.py --ai` 的 `_player_once` 被离线入口拒收 `--budget-database`、`--budget-account`。`38cd79c` 仅向该子进程传 `--native-endpoint`、`--database`、`--profile`、`--library`，在线 sidecar 仍带预算。本轮真实 VM 七路、客户端离线预览 3 次、本机模拟 HTTP 4 次；重启/LOAD 后拒绝迟到回复但不退款，含迟到请求共 4 条 `settled`、计次 4、`unresolved=0`。A03 最后额度只发 1 次模拟请求，作者获草稿、玩家被共享预算阻止。`cloudRequests` 常量不是独立外联审计。

**CI 仅静态核对。** `.github/workflows/native-integration.yml` 的 push / pull_request 各 27 个路径模式，等于 #140 接入层与 #126 并集（含 `tests/test_ai_budget.py`）再加 `tests/fixtures/w2_day/**`、`tools/ci/w2_day.py`。保留 push 分支 `feat/foundation-integration`、`feat/T13-native-presentation`，不扩大只读权限或超时。构建、导入后 W2 必须退出 0；保留原生控制、H04、W1 双轨、H07、A01/A03。候选 push 不算 PR 实跑。

- 资源 `.local/resource-working-set.jsonl` 仍 `always()` 上传、缺件 `warn`；成功路径另要求 `ERATW_RESOURCE_NATIVE` 与 `ERATW_RESOURCE_WORKING_SET` 齐全。
- `.local/h07-original.json` 单独上传；`.local/a01-original.json` 与 `.local/a03-shared-budget.json` 同组上传前逐个检查存在且非空。`bootstrap-checks.yml` 保留 `artifacts/author-preview.json` 及对固定 #120 `8bef013457048cc4d0d201f0dab5c7c686ba1d36` 的 `measure_budget.py` 测量 `artifacts/budget-query.json`。除资源诊断外上述工件缺件失败，均留 7 天，只传白名单，不传私人样本。

## 本机复测与缺口

按本轮 `status.txt` 与对应日志，以下已完成命令退出 0，首次 SDK 选择失败另列。Windows、Godot 4.7 Mono、.NET Runtime 8.0.31；使用原创夹具，不上传原始日志。

1. `python tools/check_repo.py` 357 文件；`python -m unittest discover -s tests -v` 共 331 项，325 通过、6 跳过：POSIX 旧句柄、两项符号链接权限、超 4 GiB 导出、Linux 链接、CI 专用原生试装（另跑 D01）。
2. `.local/gemuera` 单独检出 `wwwXiaoHan17/gEmuera` 的 `ff3ce7e090f33c8f935878765e345e9cf1b8904c`，根目录两次 `python tools/compose_gemuera.py .local/gemuera`。首次用 SDK 9 创建版本文件受仓根 `global.json` 要求 10.0.100 影响，退出 2147516561。改用系统 SDK 10 在上游目录执行 `dotnet new globaljson --sdk-version 9.0.100 --roll-forward latestFeature`，仅在该目录切到 9.0.321，`dotnet build 'gemuera-c#.csproj' -c Debug` 0 错、3 警告（CS8602 两处、CS8604 一处）。
3. 回仓根临时设置 `GODOT_BIN` 和 `ERATW_RESOURCE_REPORT`，按原生 workflow 运行 `python tools/ci/<脚本>.py .local/gemuera`：`native`、`w2_day`、`native_control`、`hybrid_ai`、`region_projection`、`world_movement`、`kojo_trace`；后两者各再跑一次，分别追加 `--kojo-history-preview --kojo-live-preview --observed-backdrops --original-portrait --buffered-person-output --speaker-portrait --dense-atlas --author-title`、`--ai`。独立执行 `python -m tools.release.pro05.verify_native --prepare` 验 D01。
4. 状态表未列 `python -m unittest discover -s tests/fixtures/w2_day -p test_driver.py -v`、`python -B docs/reports/pro07-b06/verify.py`、`python -B docs/reports/pro07-b06/exercise.py`。不能从原生 W2 或总测试数推断，交 #158 追补。

## 覆盖、失败与回退

将 `pulls.json` 的 106 个开放头逐项与 `git rev-list 09f23ebe` 对照：**97 个祖先可达，不等于已审、已验收或已合 main**。以下 9 个不可达，不自动关闭、改派或再叠：

- #50 `040cea2` 人物、#47 `6c43707` 地图均从 `22f988b` 分出。`ee247eb` 明记两者，分别比较各自新增的四个路径，在该起源层逐字节相同；到本候选人物面板、地图研究与区域图已演化。#40 `b1bdd62` 与候选的 `672b734` 都在 Windows 直接探测字体，但提交不同，排版文件的注释、样文和阅读栏刷新有差异。
- #44 `2fd7c48` 独立文档审查；B03 后续分开适配和复测 #30 `cf80c71` → #37 `ee10100`（索引刷新与 Windows ZIP）、#34 `240cf5f`（差分）、#32 `58a43ac` → #41 `c89356f`（背景与立绘图集）。箭头为直接父子，均未覆盖。

历史失败保留：#20 Windows [工具测试](https://github.com/Derstedt/EraTW-Next/actions/runs/48878389113/job/150313096660 "旧头的仓库和作者工具测试失败。")、[图像与动画帧](https://github.com/Derstedt/EraTW-Next/actions/runs/48878389096/job/150313096520 "旧头的中性资源读取失败。")，#22 Windows [工具测试](https://github.com/Derstedt/EraTW-Next/actions/runs/48895334909/job/150372249390 "旧头的仓库和作者工具测试失败。")，#110 [原生存读与预览](https://github.com/Derstedt/EraTW-Next/actions/runs/49083379458/job/150985265953 "旧头的原生集成步骤失败。")、#132 [完整演出](https://github.com/Derstedt/EraTW-Next/actions/runs/49100798797/job/151038221273 "旧头的立绘、背景及历史演出验证失败。")。按相应候选 PR 作业逐项复核，不用本机通过推断旧因已修。

**字节边界。** `git diff --name-status ecd7dd31565aa05f55356071190d4ffd4408e8e0 09f23ebe` 仅两个 workflow、计划及下列七项；该 #23 本地 tree 不是可拉取提交。七项已与 `4ef3043` 比较，无差异：`THIRD_PARTY_NOTICES.md`、`docs/ONBOARDING.md`、`docs/reports/PRO06_B01.md`、`docs/reports/PRO06_B01_RECHECK.md`、`docs/reports/pro06-b01-evidence.json`、`docs/reports/T03_KOJO_PROBE.md`、`tests/fixtures/synthetic/t05-riverside-lantern.md`。#149 的 `integrations/kojo/pro03/sample/ERB/LANTERN.ERB` 保留混合换行 blob `3fa4919c6bb2acfd0a57b2ff0351df83e01d7414`；相对主线 `git diff --check` 仅此文件 7 处 CR 告警，排除此路径后通过，不格式化样本。

**回退与放行。** 不采纳候选即可，下游继续原固定 SHA；保留现场，不回写用户文件、存档或费用账本。仅在 #158 公布后从同一获准 SHA 各开兄弟分支，主线变化重算差异并复测。#1 目标 B、#2 契约、#7 权利、#97 导入退出超时、完整旧端对照仍未决。真实授权日程与跨日读档分叉、无 SDK 干净机启退及无 Key 默认零请求、双尺寸真人键鼠与中文输入、升级卸载保档另验。CI、独立人审及维护者另行放行前不合 main，不发 tag、Release 或下载包。
