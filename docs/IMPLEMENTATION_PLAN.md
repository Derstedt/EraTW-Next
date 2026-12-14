# 实施计划：从现有成果拆出一个 PR

[初始 Plan（步骤 0–7 固定快照）](https://github.com/EraTw-Next/EraTW-Next/blob/b6f81ce40287bba61743fee164d67978807b4765/docs/IMPLEMENTATION_PLAN.md)记录建组时的假设，不再作为施工顺序。产品提案的排期见[路线图](ROADMAP.md)；具体施工以已批准的 Issue 计划为准。

## 拆任务前先核对

- **在哪棵树复现？** 按[继承清单与 B03 组合方法](product/BASELINE.md)核对主线、候选及后继修订。主线缺目录不等于没有实现。已有能力先复验，缺证据先补证据，不从空工程重做探针、Mock 或移植。
- **谁负责边界？** [#1](https://github.com/EraTw-Next/EraTW-Next/issues/1) 协调基准与热修，历史样本 A 不能代替待确认的目标 B；跨端契约只在 [#2](https://github.com/EraTw-Next/EraTW-Next/issues/2) 冻结，[接口草案](CONTRACTS.md)仅供对照。按[旧任务号](TASK_CATALOG.md)和[工作卡](product/WORK.md)找到原负责人，不另开平行实现。
- **怎样交给下游？** 用[小 Plan](templates/PLAN.md)写明基线、允许修改的范围、正常路径、失败反例和回退。按[验证手册](product/VERIFY.md)给出相应证据，区分合成、真实和未验证项。R2 先由维护者确认计划，见[协作 SOP](COLLABORATION_SOP.md)。

## 何时停止该项施工

身份无法复现、授权不明或缺关键资源时，只报告受影响范围，不补造结果。未知 EXE 不在普通开发机或公共 CI 盲跑，真实内容和私人存档不提交。

若方案需要第二套状态权威、原地改写玩家档案或绕过既有公共契约，先回 Issue 提交最小反例和可撤回替代方案。阻塞项单独记录，不阻断无依赖的调查与原创样例。
