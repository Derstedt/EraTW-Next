# H04/W1-A1 原生区域观察

关联 #52；基于 #51 的输入归属与一次性邮箱。遵照
[#44 产品计划](https://github.com/Derstedt/EraTW-Next/pull/44)。
这是 `NativeFrame.Region` 的**可选、实验性内部投影**，不是 #2 公共 Schema、
另一份存档、世界模型或规则引擎。客户端布局仍由 NOVA/dot 负责。

## 启动和接收

继续使用 `tools/run_player.py`，新增 `--region .local/region.json`。
直接运行已构建宿主则传 `--next-region=<绝对路径>`。默认不传时不读取可选配置、
不采集这组语义；不需要 API、云模型或第二个进程。既有 `native_observe` 和
`native_history` 返回同一 VM 的帧与保序日志，输入仍走 #51 的原邮箱。

```json
{
  "Adapter": "tw-a-4910",
  "Id": "my-reviewed-local-combination",
  "Files": {
    "ERB/MAIN.ERB": "<该原始文件的64位SHA256>"
  }
}
```

上例对应原创夹具，不能直接用于整部游戏。真实 A 的局部绑定来自
`TITLE.ERB`、`SYSTEM.ERB`、`MOVEMENTS/DRAW_MAP.ERB`、
`COLOREDMAPS/DRAW_COLOREDMAP.ERB`、`MOVEMENTS/物件関連/PLACE_拠点別分岐.ERB`、
`コマンド関連/COMF/日常系/COMF300 会話.ERB`、`COMF400 移動.ERB`、
`コマンド関連/USERCOM.ERB`、`USERCOM_コマンド表示処理.ERB`、
`ステータス表示関連/INFO.ERB`、`Look.ERB`（均相对 `ERB/`，后两处同目录）。
使用者必须审核**实际版本**再填完整路径和原字节指纹，不能仅凭函数同名启用。
启动/重启核对文件、唯一基础文件名及哈希；文件改变或无法读取时，
`Region.Status=unavailable` 附诊断，原游戏继续。运行中不支持替换已载脚本，
改变组合须停止并重新装载；这个启动绑定不是外部编辑器的文件系统事务。

本片只验证历史样本 A（4.910 / CH2024.01）的首区域和原创对照，
不声称覆盖目标 B、全角色或出游/全局地图的规则。特殊地图保留 `MapMode`，
不把其编号误当本地移动出口。

端点使用每次运行独立的本机私有目录。已有端点不覆盖、不按文件年龄删除；
先联系原持有者或正常关闭它。本片没有放宽旧端点的所有权检查。

## 给地图、人物、行动面板的接点

| 字段 | 实际来源及解释 | 消费规则 |
| --- | --- | --- |
| `Current` | 原 VM `MAIN_MAP[0]`、`CFLAG[MASTER,300]`、`STR[8000+位置]`、`DAY[0]`、`TIME[0]` | `Area` 是此适配器的 MAIN_MAP 命名空间，`Room` 是原地点值；原始单位，未知为 null。预览地图不等于玩家移动 |
| `MapPage/MapTitle/MapMode` | 已执行绘图调用的模式，原 `TFLAG[232]`、`MAPNAME[页]` | 页与区域分开；缺少变量保持 null，不从文字猜世界身份 |
| `Layout/Tiles` | 实际 DRAW_MAP / DRAW_COLOREDMAP 的已分配行缓冲；GETMAP 已算出的 P_ID、原输入 ARG、行列 | 不再运行绘图/名称/门禁函数。行列沿原脚本字符坐标；彩色源可能有零宽字，不能把字符索引当像素 |
| `Gates` | 自然执行 CAN_MOVE / MAP_CAN_MOVE 的原参数与返回值 | 只对当前玩家来源、已显示地点或本次目的地输出。CAN_MOVE 是本方言的原位标志，不把非零一律解释为完整通行许可 |
| `Candidates` | 当前原生按钮、序号、值、实际打印来源，附经版本绑定识别的类型 | 是当前菜单中的候选，不是未来保证。`not-evaluated` 不等于 false，也不是“可以走” |
| `People` | 玩家、当前菜单实际显示的可选人物、实际展示的同场目标 | ID 包含会话/角色槽/NO；显示名不当身份，NO 不是唯一实体。未显示的远处人物不会通过全表扫描加入 |
| `Fields` | 已执行 INFO_BASE 的 BASE[角色,0/1]、INFO_TARGET_SITUATION 的 CFLAG[目标,2/4]；实际目标列表中的好感 | 标出变量、索引、原单位和来源。并非所有属性/隐私；没有显示证据就不补零。关系是该变体的原 CFLAG，不发明对称关系 |
| `Presentation` | 实际输出的 INFO_GPS / LOOK_AT / SHOW_EQUIP_2 文本片段 | PersonId 是原目标上下文，不是经证明的发言者。给衣装/姿态的观察依据，不自动推断表情资源或说话人；作者/分支归 H07 |
| `Movement/Action` | 已执行 SKIP_MOVE / COM 的进入、返回和后续原生等待 | 见下节。不是读取数据库得到的“预计结果” |

只有明确识别、确实出现在本次原生菜单里的候选才进入 `Candidates`。
未知来源和其他命令仍在原 `Choices` 中可用，不会从原游戏删去。
`Source` 为绑定的原文件/行/函数/SHA256；这是执行出处，不是稳定的跨版本作品 ID。

### 目的地不是输入凭据

NOVA 提出的同目的地多候选反例已保留：本片真实 A 的彩色地图就存在重复值，
原创夹具也有两个 `99`。`choice:序号` 只在对应帧内定位，两个按钮不会按地点去重。
`Unambiguous=false` 时不把它们包装成两个能独立下发的语义行动；显示可保留，
执行退回原菜单。原引擎确实只接收一个相同值，不能靠改 ID 伪造其区分能力。

保存展示时的 SessionId / RequestId / Revision / DecisionId 和 ChoiceIndex/Value。
主动确认才提交，查看/选择焦点不移动。普通原始输入严格匹配身份；守卫选择只用
既有 `native_choose` / `NextBridge.Choose` 绑定一次当前请求，不用 Area/Room 做提交。
动态 ASCII 地图的可见文字真的改变时 DecisionId 会变；不要为了接受旧输入忽略全部文字。
明确未入队可重新观察并由用户另选；queued 后以原收据对账，未知送达不重试。

## 原生因果与结算

`MAP_CAN_MOVE` 会写 TFLAG；观察层绝不为了灰色按钮再调用它。
函数参数来自原线程已完成求值/赋参的 transporter，返回值在原作用域退出前采集；
局部数组只读已经存在的当前私有变量，不创建 LOCAL、不执行表达式或消耗随机。

`Movement.Progress=in-progress` 时位置仍可能是原地点；遇到子选择不能显示已到达。
SKIP_MOVE 返回后，实际终点等于它的原目的地才标 `arrived`，否则
`interrupted-or-diverted`。它是该函数观察，不代表外层日终/所有副作用完成。

COM 返回只标 `function-returned`，`After` 是**返回瞬间**。真实 A 的会话在
COM300 返回后才经 SOURCE_CHECK / EVENTCOMEND 扣精神值。
`FollowingTrainWait` 因此单独记录引擎回到 `Train_WaitInput` 后的首个快照，
并以 `FollowingRequestId` 关联；中间 WAIT 不算。Before→After 与
Before→FollowingTrainWait 是不同区间，缺少后者时保留未证实，不伪造最终消耗。
原样 `ReturnValue` 也不被统一成成功/失败（真实移动返回 0 仍可能已经到达）。

LOAD/新局/会话重启清除这组临时事实，避免旧档出现未来移动或对话。
原生存档、条件、调用顺序与变量赋值均未修改。没有反向补偿或重复结算。

## 验收与交接

```text
python tools/compose_gemuera.py .local/gemuera
python tools/compose_gemuera.py .local/gemuera
dotnet build .local/gemuera/gemuera-c#.csproj -c Debug
python tools/ci/region_projection.py .local/gemuera
```

工具链沿既有 Native 工作流，`GODOT_BIN` 指向固定 Godot Mono。
该命令使用仓库原创中性 ERB/CSV，真实初始化三人、地图→途中停止/到达→目标→会话
→保存/载入→真实训练循环延后扣费→版本失配仍可玩。原脚本带自然计数器验证观察不会
再求值，80ms 定时器保持。测试在权威重绘后发**一次**请求，不重发已排队操作。

真实 A 的新开、默认作者、首区域路径、角色状态与冷启动载入另列在
[复核与证据](reports/H04_NATIVE_REGION_REVIEW.md)，不与原创、显示或云模型混账。
公共 CI 不携带私有包。[原创生产者样本](reports/h04-original-samples.json)包含 map/journey/settled/restored，
仅供接入和对照，不可把其过期身份作为实际输入。客户端使用相同字段先接地图/人物组件；公共协议仍送 #2 协调。
共享修改仅组合器、按钮来源、帧可选属性与两行启动接点，无主题、布局或字体改动。

回退：不传 `--region`，或撤回本分片；保持 #51 的输入守卫和既有原生游戏。
旧消费者忽略新增可选属性；日志沿已有 append/state，不增加它不认识的事件类型。
