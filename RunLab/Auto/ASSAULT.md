# 纺络湾袭击与回艇

适用游戏 1.1.33502。**只处理港口首战**。蓝血船长在孵育崖的终战、远航者升级和平台成就须另外核实。当前版本的港战动作来自场景资料、Pilot 几何推算、堡垒同类敌人记录及模拟快照，没有港口全程实机验收。

## 什么时候算打完

先确认 `UnlockedBaySubmersible` 和 `completedMemory_seafarer` 都为真。`Bay_01` 的 `invasion loader` 通过 `SceneAdditiveLoadConditional` 叠加 `Bay_01_boss`，`reposition=false`。活动房间名可以一直是 `Bay_01`。加载器坐标 (105.98,6.51) 只表示组件位置，没证据说明必须站在该点触发。

| 现场证据 | 判断与操作 |
|---|---|
| `defeatedBayTownAssault=false`，尚未发现正在攻击的单位 | 观察 `BayTownAssaultIsActive`、波次和战斗门，从艇首靠近广场。敌人暂时消失时等待下一波或战后对话。 |
| `Battle Scene/Wave N/...\|Control\|...` 与同名、相距不超过 1.25、仍存活的单位相符 | 只应对已入场的单位。炮手 `Bay Pirate Cannon`、钩索 `Bay Pirate Hookshot`、飞行型 `Bay Pirate Hook Fly Variant` 的静态生命分别为 60、85、50。第四波目标是 `Bay Pirate Boss`，静态生命 400。实际判断看当前状态，不按静态数量或生命预估倒计时。 |
| `Jump In Setup`、`Fly In Ready` 等待入场状态 | 保留在待入场名单。堡垒 08 的旧记录中，下一波炮手和钩索同时显示 `live=true`。同名钩索也会同时存在，必须复核位置和波次。 |
| 船长倒下，出现 `Bay Defeat NPC` | 取其当时的坐标并核对交互提示。这个对象关联 `BAY_ASSAULT_OUTRO_1`、`BAY_ASSAULT_OUTRO_2`、`defeatedBayTownAssault`。坐标、敌人列表变空或单次按确认都不足以证明剧情已推进。 |
| `defeatedBayTownAssault=true`，但仍有活跃袭击标志、叠加房间、关着的战斗门、波次、收尾 NPC 或待核对敌人 | `settling`。停止战斗输入，短暂等待后重新读状态。持续矛盾就停下来检查画面。 |
| `defeatedBayTownAssault=true`，`BayTownAssaultIsActive=false`，已回到 `Bay_01`，无上述冲突 | `clear` 是一次候选。恢复可控站立或确认已坐港口椅子，再用新帧复核一次才结束默认目标。 |

旧堡垒记录只用来检验同类单位的状态机匹配。港口实际前三波的组合仍需记录。未发现要求先做阿伯沙姆祈愿或额外捐款的加载条件。

## 靠岸与进场

1. 艇内继续用 [航行策略](VOYAGE.md)。驾驶台目的地为 `Bay`，实际房间 `Bay_01`。若已停靠，顶舱 `top1` 应连到 `Bay_01.bot_sub`。航图文字无法核对时先看截图。真实航行未必单独进入名为 `Bay_01_boss` 的活动房间。
2. 泅海号舱口锚点 (44.76,8.24)，艇首初始落点 (48.47,11.78)。归航前检查 `BaySubEnteredFromScene == "Bay_01"` 和唯一的 `bot_sub → Bay_Submersible.top1`。外舱盖在感应区外可能仍关闭。岸边船虫的 `door_arriveByBoat` 在 (161.72,8.39)，与潜艇口相距很远。
3. 港口水面 y5.1，流速约 −1.5。Pilot 的离线候选按下表分段，每次以新地图复核台面和起跳点。角色当前 y 不是地面高度。

| 路段 | 去程 | 回程 |
|---|---|---|
| 艇面与第一台 | 从 (49.42,11.61) 右跳至 (57.29,9.61)，静态落点贴近台边 | 从 (57.21,9.61) 左跳至 (50.44,11.56) 的艇首边，随后对准实际舱口 x |
| 第一台与中台 | 从 (66.51,9.61) 稍晚向右二段跳，落到 (74.89,13.57) | 从 (73.92,13.57) 左跳至 (65.54,9.61) |
| 中台与广场 | 从 (81.70,13.57) 向右二段跳，落到 (93.64,10.55) | 从 (92.67,10.55) 左二段跳至 (81.33,13.57) |

中台 x75～81 上方约 y19 有低顶。`Boss Blocker` 标记在 (78.5,14.4)，x86～94 有条件升降台。实际碰撞优先。脚本根据当前地图调用 Pilot 短段重算，未在水中照搬堡垒的跳跃记录。广场主台约 x92～136、角色 y10.55，东侧约 x136～157、y9.56。追击只做短段，落水、受击、连续未造成伤害或台面不符时停止。

## 避免误触和误判

- **港战收尾**。船长与 `Bay Defeat NPC` 初始坐标是 (124.78,11.96)。`Final Intro NPC`、`Final Defeat NPC`、`Crest Get Shrine` 三个对象也在同一点。要看 `Battle Scene/Wave 4/Bay Pirate Boss/Bay Defeat NPC` 当前是否真的活动、附近检测和提示是否一致。只主动发起一次交互。若状态文本没有明确给出上述两句收尾标识，策略请主代理看截图，避免跳过未知选择。名称来自静态资料，这两个文本标识能否在实际状态名里读到尚未确认。
- **战后广场**。`Hermit Man` 在 (113.18,10.63)，有港战后的问候对白。心愿墙 `Quest_Board Bay Variant` 在 (122.36,12.63)。区分袭击层的 `Quest_Board Bay Broken Variant`。这两项目标只核对到位与提示，不替玩家接心愿。商店门约 (131.21,9.85)，船虫柜台 (149.72,11.88)，两处都不是港战结算 NPC。
- **两处长椅**。港口长椅 (103.22,9.80) 有战前、战后两个实例。袭击层同位置只有长椅外观的静态线索，不能默认可坐。坐稳后查 `respawnScene == "Bay_01"`、`respawnMarkerName == "RestBench"` 和满血。船虫的 `RestBench_Boat` 不算。若接着回艇，从右侧广场回到 x95.8 附近，反向走跳台，到泅海号感应区自然下舱。
- **换到艇内长椅**。登艇后查顶舱仍然连回纺络湾。到 x24.1 附近，看到提示再按上。座位记录为 (23.94,8.73)、`lock air`、`F`，同时要求满血及 `respawnScene == "Bay_Submersible"`、`respawnMarkerName == "RestBench"`。港口心愿未出现时可复核艇内休息和米戈对白。海渊开通以 `DiscoveredLocation_DeepCave` 为准。

## 离线接口和核验

`assault.assess(snapshot)` 返回当次状态、已入场与待入场的敌人、未匹配对象、收尾 NPC、战斗门和停靠证据。仅用于纺络湾本体和港战叠加层，资料不全时拒绝判断。`assault.plan(snapshot, memory)` 使用 `OBSERVE` 所列传感器和调用方的路线记录，返回一段有限按键建议、`DONE` 或 `STOP` 原因。规划器本身不访问运行中的游戏和会话。每段后用新帧、更换目标时用新字典。停止后先检查最新画面和标记。

| `memory["goal"]` | 验收条件 |
|---|---|
| `assault`（默认） | 两次稳定港战结算观测 |
| `greeter`、`wishwall` | 结算后，分别在迎宾 NPC 或正常心愿墙前确认提示 |
| `town_rest` | 结算后，坐稳港口长椅并核对重生点 |
| `sub`、`sub_rest` | 回到停靠纺络湾的泅海号，后者还要求艇内长椅确认 |

在 RunLab 目录运行测试。公开环境缺少本地资料时，跳过对应的 Atlas 和旧记录复核，模拟测试仍执行。

~~~powershell
python -B -X utf8 -m unittest discover -s Auto -p test_assault.py -v
~~~

离线依据包括 Atlas 的叠加层、地形、门点和 NPC，Bay 场景关键字与水面记录，堡垒 08 同类敌人的战斗记录，泅海号分段验证。首次实机经过这里应分别保存进场、船长在场、战后 NPC、结算和回艇时的同批观测，确认状态机实际名称及交互条件。
