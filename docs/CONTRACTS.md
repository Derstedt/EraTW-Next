# 协作接口草案 v0

**草案，不是已实现 API。** 现有 [Issue #2](https://github.com/Derstedt/EraTW-Next/issues/2) 是跨端 Schema 的唯一冻结入口；本文件只提供语义与测试建议，不另起一套生产协议。 T06 需要通过真实运行时／编辑器探针复核后冻结首版。
这里规定语义与样例，不预先引入 OpenAPI、gRPC、MCP 等多套框架。

## 会话与消息

会话身份 `sessionId` 在每次启动／载入新上下文时更新；`seq` 在该会话单调递增。
只有运行时线程拥有游戏状态，前端持有可读快照，不暴露任意全局变量写入。

```json
{
  "protocol": 1,
  "sessionId": "demo-session",
  "seq": 12,
  "type": "input_requested",
  "payload": {
    "requestId": "choice-3",
    "kind": "choice",
    "options": [{"id": "rest", "label": "休息"}, {"id": "walk", "label": "散步"}]
  }
}
```

```json
{
  "protocol": 1,
  "sessionId": "demo-session",
  "type": "submit_input",
  "payload": {"requestId": "choice-3", "optionId": "walk"}
}
```

本样例的 optionId 是 UI 身份，不是原引擎按钮值；适配器维护映射，不让 UI 猜数字。
匹配当前 sessionId、requestId、输入类型和合法选项后才消费。
第一次有效输入接受后，同一请求的重复提交不再次推进；过期／不合法提交返回明确错误，不静默推进。
取消输入是否可用由原引擎等待点能力决定；不支持时 UI 不显示可用的取消操作。
`stop_session` 总能请求结束会话，但不得伪装为原脚本的“取消选择”。

初版必要事件：输出批次、输入请求、状态摘要、会话终止、错误。
必要操作：启动、提交输入、停止；存档操作待探针确定边界。
消息有序、未知必需类型报错；仅辅助性演出事件可选择忽略。
不追求网络级 exactly-once；本地会话用待消费请求身份与完成状态保证不重复生效。

## 展示不替代原输出

输出记录保留原始文本／控制信息；明确识别时才附 `speakerId`、`eventId`、资源与演出提示。
一条输出可包含多个文本片段；一个脚本调用也可能没有可显示台词。
文本显示结束不等于规则完成，规则完成也不等于动画播完。前端不得据此自行再调用脚本。

## 编辑服务：共用动作而非双套实现

先做本地 API／CLI，同一服务供人工 UI 与 Agent 使用。HTTP／MCP 只在真实需求出现后作为薄适配器。
建议动作：
`list_events`、`read_document`、`propose_patch`、`validate_patch`、`apply_patch`、`preview`、`export_package`。
读／校验与写入权限分开；默认只读游戏目录，写入显式选择的作者工作区。

```json
{
  "document": "workspace/dialogue.erb",
  "expectedRevision": "sha256-of-original-bytes",
  "operation": "replace_literal",
  "target": {"function": "HELLO", "match": "早上好。"},
  "replacement": "早上好，要散步吗？"
}
```

这只是提案：服务需先确认目标唯一且处于支持的字面量范围。
路径只能是工作区内的相对标识；拒绝绝对路径、越界路径、符号链接逃逸。
写前检查磁盘字节摘要和未保存缓冲；不一致时返回冲突，不自动覆盖，也不擅自“智能合并”。
结果应返回 changed／unchanged、前后摘要、修改范围、诊断与可审查 diff。
错误至少区分：解析不支持、匹配不唯一、编码不可表示、版本冲突、越界、验证失败、预览超时。

预览应运行隔离副本或纯显示样本，不执行任意来源代码于作者的常用游戏目录。
“静态条件分析”“合成场景预览”“真实引擎执行”必须以不同状态显示。

## 合作边界

先用本草案的序列样例对接 Mock 与测试。真实接口差异以 ADR 和契约测试驱动修订。
破坏性变化需改协议版本、更新消费者与样例；实验期可整体升级，不长期背负未发布版本兼容层。
源内容不识别时保留原文；禁止为满足接口简单性偷偷删除复杂 ERB。
