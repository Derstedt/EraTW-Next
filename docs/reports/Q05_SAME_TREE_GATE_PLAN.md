# Q05：候选同树证据预检

> 候选记录，非主线实装。命令、相对路径与结果仅按原分支及文内指定的测试基线解读，不能替代[整体验收](../product/VERIFY.md)。 [#204 原稿 · 805433e](https://github.com/EraTw-Next/EraTW-Next/blob/805433eaf55d18fa3eab03637a43827997cba07a/docs/reports/Q05_SAME_TREE_GATE_PLAN.md)

#203，输入为 86d56d8 工程候选。按 #44 WORK/Q05、VERIFY V0–V8、RELEASE OFF/FULL。只开一份 Draft；不代替 #158/#159 或签认正式候选。

1. 操作者显式输入待复核提交和树；支持矩阵与依赖锁按本地实际字节绑定。每个 V0–V8 清单条目都核对该提交、树、矩阵和锁，另核对证据文件摘要。取消、失败、跳过、缺件、清单中的树不匹配或文件摘要不符均不能进入复核就绪。
2. OFF 的 V8 必须有经典/离线禁网零请求、撤权、读档对照；FULL 不能以 OFF 或本地假服务替代授权真实模型与目标 B。规则类型不互换。
3. 源码/模板和证据样例先验证反例：同任务绿灯但旧树、完整性不符、已取消、清单被换、OFF 请求非零。再跑同树正例、原仓库检查。正式 Q05 的 Q03/Q04/A08 等前置仍按已授权范围实测；物理 Windows 未验证时标未经验证。

设计复核：把技术证据预检和维护者签认分开。仅核对本地证据记录与实际文件一致，不自动解释日志/声明的真假；即使结构校验通过也不签发、不改 GitHub/CI。不接 V9 安装器测试替换 V0–V8，不从 PR 名称猜源树，不允许删未通过项换绿灯。

### 本地入口

```text
python -m tools.release.candidate_evidence PLAN.json MATRIX LOCK EVIDENCE_DIR --expected-commit SHA --expected-tree SHA
```

计划记录 v1、mode（OFF/FULL）、commit、tree、matrix_sha256、lock_sha256 和按 V0…V8 组织的 checks。每个 check 重复相同四项身份，并给出真实跑过的 conclusion 与 sha256；目录内该项文件名是 `V0.evidence` 至 `V8.evidence`。V8 的结构化 summary 放在被哈希的 `V8.evidence` 内，与 mode 一起复核，不能只更改计划给旧证据换模式。OFF 记录 classic_requests、offline_requests 均为整数 0，另记录 revocation、save_restore；FULL 记录真实 authorized_model_requests、target_b、revocation、save_restore。操作者对报告来源与语义负责，本地工具只检查绑定和一致性。

退出 0 仅代表可进入人工复核；3 是证据还缺或失败；2 是计划/身份非法。所有结果都不是发版授权，不能接受把模拟范例填成真实 Windows、模型或许可证据。

### 证据来源与字节一致性

所有报告固定输出 `producer_provenance: "unverified"`。如果只替换外层清单中的提交和树而保留原证据字节及摘要，文件仍可通过一致性检查，不能据此证明它在新候选上执行过。复核时逐项查看**实际产生该证据**的作业检出的 `HEAD` 和 `HEAD^{tree}`，本机验证也要从实际运行目录取证。PR 顶端提交并不一定是 CI 合并检出，另一个作业的检出记录也不能替用。缺少来源记录就记未验，不把预检退出 0 填成 V0–V8 通过。

本轮复核用原创 A→B 标签替换验证这个区别；未改变 v1 输入格式、共享 CI、放行权限或物理 Windows 验收状态。
