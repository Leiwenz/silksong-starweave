# 海湾双首领、钓获与猎人日志的下一站

[priority.py](priority.py) 每次读取调用方给的一份 1.1.33502 离线快照，返回**当前优先地点、待办、验证条件和剩余数量**。没有固定存档、路线游标、控制器接入或发键入口。到站、击败、拾取、交售与领取后，都应以新的实际观测重新判断。

## 快速使用

在 `RunLab` 目录使用 Python 3.11。第一条示例只用公开表和合成快照，第二条读取已准备好的同批观测文件。省略文件名时读取标准输入。默认输出 JSON，`--brief` 返回精简 JSON，`--text` 返回简体中文摘要。

~~~powershell
$env:PYTHONUTF8 = 1
python -B -c "from Journal.test_priority import *; print(json.dumps(snapshot(P.C6,last=P.DEPTHS,given=[15],targets={'Jelly Tiny':12,'Jelly Giant':3})))" | python -B Journal/priority.py --text
python -B Journal/priority.py snapshot.json --brief
python -B -m unittest discover -s Journal -p 'test_priority.py' -v
~~~

首条示例所在场景为海渊 06，15 号已交，普通饵能补 16–18。劳拉还差 12，劳穆差 3。空的敌人列表不会触发清场建议。若同房观察到了仍缺的劳拉，先提示清一次，再复查日志。劳穆需要单独攻击手段，保留在沿途提示里。

Python 接口如下。`blocked` 可按场景或“场景、鱼群”二元组排除临时不可达地点，也可在命令行重复使用 `--block Bay_Mansion` 或 `--block "Bay_Island_Test/Bay Reef Left"`。必要任务点被排除时会要求复核。`defer_hunts=True` 对应 `--defer-hunts`，本次略过沿途清场，保留剩余列表。`deadline` 与 `room.timer` 同为游戏内绝对秒数，可省略。到时停止建议，少于 43 秒时不安排新投竿。此预算不监控系统时间。

~~~python
from Journal import priority

decision = priority.plan(snapshot, blocked=[("Bay_Island_Test", "Bay Reef Left")],
                         defer_hunts=False)
print(priority.describe(decision))
~~~

## 读取哪些数据

`priority.OBSERVE` 是所需观测项的说明。导出的复合 JSON 与现有分段规划器使用相同字典。下列字段应来自同一角色、同一批次。提供的模块无法从孤立明细中证明时点或存档槽位。

| 输入 | 判定依据 |
|---|---|
| `state`、`room`、可选 `near`、`map` | 至少提供场景名，多个场景名必须一致。实际敌人看 `room.foes`，门若有明细就要与地图相符。提供了输入占用、手动暂停、血量归零、设置界面或丝茧风险时先暂停建议。 |
| `journal` | 完整的 `all=258`、`complete`、`entries` 缺项快照。只适用 [当前路线表](journal-route.json) 的 98 个初始缺项及其后续子集。若目标键、目标数、完成数不符，或当前数量低于初始快照，要求重新核对。 |
| `progress` | 需提供 [船长路线](../Auto/PIRATES.md) 和 [钓获路线](../Bay/FISHROUTE.md) 对应阶段的布尔标记。特别留意 `completedMemory_seafarer` 与 `bayFort08_battleCompleted`，磁石击败与拾取，船长日志与 `upgradedSeafarerCrest`，`defeatedBlueAngel` 与生质迪娅日志。 |
| `fish` | 需要 `count` 及全部 60 行 `fish`。用 `name` 对应物种，`given=true` 或 `bag>0` 表示已收录。真正交售只看 `given`。重复品占 99 件网容量，已交物种再入网不增加种类。缺数据时显示待核对，不假定从零开始。 |
| `bag`、`waters`、`switches`、`last` | 核实 `bag.tools` 中唯一的 `Linecaster`、磁石等 `bag.items`。到钓点后以同房未筛饵 `waters.lure=-1`、实际 `Species`、余量、槽位和丝量交叉核对。尖滩礁清场需风铃完成证据。`boss-hooked` 只在当前深池指向战斗。 |

## 如何选择这一段

1. 先查数据矛盾、丝茧、菜单和时限。堡垒封门战、港口袭击、恐怖之爪所在房、已登舰的无畏号、孵育崖终战和战后缚丝优先。已拉起的生质迪娅转战斗，不能重复抛竿。已记首次遭遇但未胜时先查返场首领。
2. 从 [pirates.next_step](../Auto/pirates.py) 取具体阶段。艇内的下一站依据目标航点和 `top1` 判断。已在港口击退船长只推进米戈前置。恐怖之爪战后另查磁石，交付后看舰队航点。无畏号毁引擎前优先核实地图与长椅。主线表以外的海湾侧房可查至多四次互指换房，先给出一扇候选门。
3. 已达 22、36、60 种的交售节点、背包满、应领熔岩饵、卧房钥匙、蓝血饵或捕捞者忆痕时，分别给出相应目标。正在沿线追查磁石时，保留交售提示，优先完成该段，避免中途折返。到站领取后用真实字段更新。
4. 途中只建议清当前已识别、仍缺的普通活体，`autoRefresh=false`。不为六种劫掠者或三种陪审员专门绕路。消失却没增加日志时用 `--defer-hunts` 暂缓，另用 [farm](FARM.md) 复查。特殊机制见 [首领和特殊猎物清单](SPECIAL_HUNTS.md)。
5. 优先复用当前已观测且能用当前饵的鱼群。只选择还未持有、也未交售的编号。余量为零、仅有回退候选或已排除的鱼群会跳过。相同新增数量优先包含 18 号的海渊右池，尖滩礁优先左池。36 种前优先使用十组池的候选，已入网目标直接略过。后续交给 [fishroute](../Bay/fishroute.py) 继续补齐。到场后缺有效水域或槽位时要求复核。
6. 深池 21、22 优先用普通饵补。长椅换蓝血饵，重新进 `Bay_Cave_10`，核对唯一活动首领池。返回战斗、计入日志、珍珠拾取与平台回执分开判断。战斗结束后按实得继续补 60 种和领奖。
7. 两场首领和捕捞者完成后先复核异常联动，再补巨鸟、船虫、海湾其他缺项、鸦虫审判庭与大陆。`complete` 需要日志已满、两条海湾首领路线游戏内证据齐备、交满 60 种，并确认捕捞者与 Nuu 赠礼。Steam 解锁仍需独立核对。

## 怎么读结果

- `status` 取 `guide`、`review` 或 `complete`。`phase` 是当前阶段。`scene` 为下一地点，`destination` 若存在表示本段最终目标。`landmark` 只列下一个地标。`hint`、`verify`、`limits` 分别说明行动、完成证据和当前限制。
- `fish.known` 是持有与已交的并集。`pending` 为网中未交种类，`toCatch` 为仍需钓获的不同种，`toSell` 为仍未交售的不同种，`toLava`、`toKey` 只表示距交售门槛的差值。`targets` 在钓鱼阶段是缺少的鱼号，猎物阶段是日志键。
- `journal.groups` 各值为“条目数、计数差额”。`bayEntries` 和 `bayCounts` 依据首选房前缀。`bosses` 与 `linked` 保留日志、游戏开关、待联动和需要复核的差异。
- `along` 给出所在房、下一房及本段目的地的机会。`ordinary.live` 为当前已见数量，空值表示只有静态信息。`special` 和 `deferred` 分别是特殊目标与等待联动项。`byLure` 是同房不同饵型可覆盖的缺种，可能相互重叠。`actualPools=false` 时尚无现场水域。`parallel` 保留未被选作优先项的任务或钓获建议，不能当成同时执行的命令。

## 离线验收

[测试](test_priority.py) 只依赖公开索引和合成快照。包含逐个只缺一种的 60 种情况、45 组随机部分进度连续模拟、从零到 36 种的十池路线、满网与重复品、手动暂停、无效门、海渊拾取、重战、海湾联动和领奖。模拟只更新测试字典。真实掉率、岸位可达、剧情交互和连续通关均没有经过这套模块的实机验证。
