# 基于快照的逐段导航

`navigator.navigate` 只做本轮判断。调用方提供已解码的四份观测和一个局部字典，函数返回文本。模块不读取游戏目录或会话，不发送按键，不启动进程，不进行部署。

## 用一行状态快速规划

在 RunLab 目录运行 `Atlas/Pilot/reach.py`。以下命令只读指定的地图或观测副本，输出一段建议。也可把状态中的念珠数和纹章名省去，保留坐标、生命、丝量、控制权和站立标记。

~~~powershell
python -B Atlas/Pilot/reach.py --state 'Bay_Fort_12 PLAYING 22.87,54.57 hp10/10 silk11 ok g>' --to 44.04 54.57 --map proof/live/fort12-map.json
python -B Atlas/Pilot/reach.py --state 'Bay_Fort_12 PLAYING 44.04,54.57 hp10/10 silk11 geo0 Hunter_v3 ok g>' --to 61.2 82.57 --map proof/live/fort12-map.json --skills dash wall double --json
python -B Atlas/Pilot/reach.py --state 'Bay_Fort_02 PLAYING 30.45,83.09 hp10/10 silk11 ok g<' --to 20.92 104.92 --target wall --map proof/live/fort02-map.json --skills double wall
python -B Atlas/Pilot/reach.py --snapshot observation-copy.json --scene Bay_Fort_06 --to 396 159.55 --json
~~~

短串本身没有技能、速度、帧号或附近敌人的记录。只有已确认解锁时才传 `--skills`，未指定时按普通步行和单跳推演。短串里的 `air<` 或 `air>` 无法确认贴墙，另有确切证据时可传 `--flags WCF`。短串不能确认自动暂停，暂停状态只接受完整观测。目标坐标使用角色中心。命令行不含执行开关，找不到可靠路线时返回码为 2。

## 运行器的 reach 接口

`Auto/runner.py` 已预留模块名 `reach`。运行器按原有搜索路径加载同目录的 `reach.py`，根据 `OBSERVE` 刷新房间、附近状态、地图、原生升腾解锁情况和末帧状态。适配器只接收这些观测和局部参数，自己没有客户端读写逻辑。

例如首轮可传入以下参数，后续轮次沿用同一个字典。

~~~json
{"scene":"Bay_Fort_12","to":[61.2,82.57],"min_hp":5,"max_steps":12}
~~~

- `reach.plan(s, memory)` 返回 `DONE`、`STOP 原因` 或一段带房间和站位检查的动作文本。`reach.decide(s, memory)` 额外返回动作来源、预计段末位置和适用时的落点范围。两者每次都会消费一份新观测，同一帧只调用其中一个。
- `to` 是必填目标。建议附带 `scene`。未指定时绑定首份观测所在房间，跨房后停止。`target` 可取 `auto`、`platform` 或 `wall`。站台目标默认半径 0.6，贴墙目标按约一脚以内的实际墙面位置判断。每段最长 6 秒，`max_steps` 默认 40，运行器仍有独立预算。
- 运行器路径只使用已观测到的技能。`skills` 可以进一步缩小范围。`min_hp` 默认为 3，受伤、旧帧、输入未结束、检查失败、手动暂停和多次原地反复都会停止。默认不开启近身攻击。需要图搜索阶段的近敌应对时才将 `combat` 设为 true。
- 优先通过 [动作模型](MOTION.md) 验证直接转移。若直达困难，在本次地图上检查最多四处能缩短剩余路程的中间站台。需要全房路径时再调用 `navigator.navigate`。图搜索选出的空中横冲、墙跳及大跨度二段跳仍须通过动作模型的多组扰动检查。每次只输出当前一段，不能把模拟终点当成下一份实机观测。
- 长平地冲刺用 `~X,0,c`。Pad 的 `AimStart` 先把第二个字段解析为浮点数，`~` 模式随后只按横坐标控制方向。中间字段不能留空。接近目标后沿用原有松键、制动和危险检测。

## 导入

从 RunLab 目录可以这样调用。下例全部使用合成地图。

```python
from Atlas.Pilot.navigator import navigate
from Atlas.Pilot.samples import demo

world, start, target = demo("steps")
room = world["room"]
snapshot = {
    "state": {
        "scene": room, "xy": start, "velocity": "0,0", "flags": "G",
        "state": "PLAYING hp8/10 silk3 ok g>", "frame": 1, "id": "example",
        "connected": True, "current": "", "remaining": 0,
    },
    "room": {
        "scene": room, "player": {"hasDoubleJump": True, "hasDash": True},
        "foes": [], "enabledStates": ["onGround"],
    },
    "near": {"scene": room, "here": start, "samples": [], "prompt": False},
    "map": world,
}
memory = {}
decision = navigate(snapshot, memory, *target, expected_scene=room)
print(decision)
```

若 Pilot 本身在模块查找路径上，也可用 `from navigator import navigate`。输入数据是普通字典，输出只有以下三类。

| 返回值 | 含义 |
|---|---|
| `DONE` | 在确认落地、可控、血量合格的前提下，角色站立坐标距目标不超过 tolerance。 |
| `STOP 原因` | 当前没有安全的已建模动作、前一段未结束、快照不匹配、触发危险限制或达到重试上限。 |
| `here=... check=... 计时动作...` | 一段 Pad 可解析文本。声明时间合计 1000～6000 ms。到点、碰墙、落地或回控条件满足时，实际用时可更短。 |

每次以动作结束后的**新观测**再判断。不能把 `memory` 中预测的 end 当成实际位置。若中间的 check 未通过，Pad 会中止后续动作；调用方需要重新提供真实状态。房间切换由外层负责，本函数不穿门或操作菜单。

## 参数

```python
navigate(s, memory, x, y, *,
         skills=None, tolerance=1.0, min_hp=3, max_retries=4,
         silk_reserve=0, combat=True, max_steps=90,
         search_limit=120, expected_scene=None)
```

- x、y 是角色站立 Transform 的世界坐标。目标场景已知时建议填写 expected_scene，防止误用其他房间的同名坐标。
- 默认只使用 room.player 明确标记解锁的 hasDash、hasDoubleJump、hasWalljump 和 hasSuperJump。旧快照可能不含最后一个字段，不能从 hasHarpoonDash 推断升腾。skills 支持字符串、列表、集合和布尔字典，传入时为白名单。可用值为 dash、double、wall、soar。快照显式为 false 的能力始终禁用。手工补充的能力须已独立确认解锁。
- 原生升腾需要有顶、可用丝、已落地和合适的取消空间。silk_reserve 保留指定丝量。额外的空中 check 确认实际已达到所需高度才按跳取消，不会把长升腾强行截成两次地面蓄力。
- min_hp 为导航最低生命值。每段的 check 使用该次实际生命值作下限，接近时若受伤，后续高风险动作不再继续。连续两段受伤、低血近敌或多名近敌时中止。
- combat 默认允许近距离的短攻击。遇交互提示、钟、大型高生命目标或不能安全转向的台边，不盲击。设为 False 会在近敌前停止。远处敌人只影响接近距离，移动伤害物会触发退让或短暂观察。
- max_retries 限定连续无进展和同一跳台的失败次数。重试时缩短步幅、切换到点方式或在净空足够的同一台面内短跳。跳台失败后重新检查新轨迹，墙跳失败会改变贴墙起跳位。重复往返和总动作段数也有限制。
- search_limit 是本次路径搜索的状态上限。局部数据保存在 `memory["pilot_nav"]` 中，可直接进行 JSON 序列化。目标改变时自动切换记录。已判定停止的同一目标需要在确认风险已解除后使用新的局部字典。

## 核对边界

依据现有 Pad 的校验规则，check 依次包含 x 最小值、x 最大值、y 最小值、y 最大值、最低生命和是否要求站立。1 要求着地，0 仅表示不要求着地。这里没有把坐标检查当成动作已经完成的证据。

地面动作会在站立中心核对可承重顶面和身体净空。若有足下采样且观测横坐标一致，探测到空隙或高度冲突也会停止。用 `~X` 横向停车时，通常在可站范围内再留 0.18。接近困难的翻台会按实际位置和两侧偏移重新检验。起跳太靠近边缘时先尝试向内调整。少数远跳允许在同向奔跑途中进入起跳区间，检查血量和着地状态后起跳，首次接地就须有台面承托，继续向内走至足够制动的落点。超过起跳区间时中断剩余按键。若连一个物理步宽的起跳区间都无法确认，只在已学冲刺且更深的落点通过多轨迹复核时尝试替代。仍受阻时尽可能区分坐标高度、台沿、实体、伤害区和转场区。

新快照用于重新判断地图、附近地面采样、敌人移动趋势和已到达的平台。相同帧和相同标识的重复快照会拒绝继续。人工暂停不发操作。已由 Pad 自动暂停且处于支持的菜单位置时，沿用 Pad 既有恢复流程。

可支持普通移动、原生自动翻台、二段跳、冲刺、同墙蹬跳、有限的空中接墙及安全下落。水域、强制剧情、复杂首领、持续风柱、弹跳荚与飞针衔接仍需独立策略。碰撞快照缺少的动态机关和受击时序无法由离线模型保证。

在 Pilot 目录运行测试。

```powershell
python -B -m unittest -v test_navigator.py test_pilot.py test_motion.py test_reach.py test_region_check.py
```

测试用合成反馈检验流程和重试分支，并用既有 Atlas 碰撞数据检查教程区与蛤蜊岛顶部的决策。合成图中对预测终点的确认专用于单元测试，不是实机通过记录。

有本地地图时，额外测试堡垒 01 船侧到右岸、06 顶层到右门内侧、08 上层到神龛、12 中层至高台。测试使用四张保存地图，逐段把预测终点作为模拟反馈。允许刷新规划，不使用跨房、钩环或炮台指令。测试只验证离线衔接。运行器接口测试静态读取白名单，并检查纯按键校验模块，不导入运行客户端。

## 全区地形和连续落脚点

[region-sim.json](region-sim.json) 是单进程复查摘要，依赖已有 Atlas 静态调查、五钟线参考点、海渊策略和庄园地标。无需读取实际游戏。完整重算会占用一些时间。在 Pilot 目录运行以下命令时，只有第一条会覆盖同目录报告。

~~~powershell
python -B region_check.py --write --progress
python -B region_check.py --groups manor cave
~~~

第一层逐房检查每个台面的左端、中心和右端。两条带空格的 Demo 名不能表示为安全的房间标识，单独计数。相同地面上的薄碰撞重叠统一使用 0.006 的脚底容差。仅已有精细轮廓的房间可以按其形状检查，其他区域沿用 Atlas 的保守包围框和尖刺近似。

本轮 33502 静态调查共登记 662 个场景，660 个可用于几何检查，35 个没有候选台面，11 个有额外轮廓。12,489 个站台共 37,467 个站位通过中心支撑及碰撞复核。向外挪 0.18 后有 11,222 处端点会碰撞，说明不能直接把几何边界当作横向停车点。

| 分区 | 通过的相邻地标 | 所有地标连续通过的访问或支线 | 单次访问中最长连续动作 |
|---|---:|---:|---:|
| 五钟至大桥 | 140 / 250 | 40 / 108 | 31 |
| 圣堡后续 | 18 / 74 | 17 / 76 | 13 |
| 溺亡海渊 | 42 / 80 | 0 / 16 | 14 |
| 盐沫庄园 | 38 / 45 | 5 / 11 | 6 |

共 238 / 449 对在三轮模拟中都满足终点条件，其中 4 对起点已在容差内。海渊另有 4 对通过专用静态轨迹，9 对留给水域策略。216 处静态出口引用和对应入口名都匹配。表内各行使用通用导航器，不叠加专用战斗、机关或章节策略的通过记录。

第二层按 `records` 中的区域、访问序号或支线名、房间名和各段结果查看。`bells` 是五钟至大桥，`citadel` 是后续圣堡至结局前一线，`cave` 含海渊原路与返程，`manor` 含庄园外侧、上层、大厅和地下室。数值表示本段标称动作数，并且标称、持续偏左 0.14 和持续偏右 0.14 三轮均通过目的地复核。0 表示已在容差内。两端先核对站立高度和脚下支撑，初始坐标只在已确认的同一台面内侧设置，不能跨洞补地。每次决策后反馈预测站位，检查停车点左右各 0.18 的支撑。失败后下一段从它自己的已知起点独立复查。`complete` 只统计记录内所有相邻段连续通过的访问，`longestChain` 为同一次访问中最长连续标称动作数。

| 字符串 | 含义 |
|---|---|
| `start`、`goal`、`narrow` | 参考起点或目标支撑不符，或台面太窄。不能据此推断当前角色已到位。 |
| `edge`、`edge_stop`、`off`、`air`、`hit`、`change` | 停车余量、承重、净空或台面一致性未通过。其中 `edge_stop` 表示规划阶段已拒绝险停。 |
| `solid`、`gate`、`hazard` | 水平直线被相应碰撞阻断且未找到绕行，不代表机关在实机一定关闭。 |
| `water`、`special_clear`、`special_blocked` | 需要水域策略，或海渊专用轨迹独立通过或未通过。均不计入通用导航的连续通过段。 |
| `drift`、`flight`、`align`、`loop`、`limit`、`stop` | 站位偏移复查、跨台复核、微调、重复尝试、预算或其他路径条件未通过。 |

前期仅在路线标明获得能力后考虑疾跑和蹬墙，五钟及后续不自行添加二段跳或升腾。海渊和庄园按已学普通移动技能、每段连续模拟开始有 3 丝估算。门名、目标场景和入口名分开核对，不模拟实际转场、角色刷新、敌人、剧情、开门、钩爪和菜单。门表匹配与房内路径通过都不能证明实机已经连通。
