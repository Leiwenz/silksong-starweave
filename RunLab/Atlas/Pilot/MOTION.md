# 跨台与蹬墙动作建议

`motion.recommend` 根据一份离线快照，给出抵达指定平台或墙面的**单段按键建议**。规划普通地图路线仍可使用 [navigator.navigate 或 reach](NAVIGATOR.md)。这些接口使用同一套角色中心坐标、地图格式和能力标记。`reach` 会调用本模块复核长距离跨台。本模块自身不连接控制器。

## 在 RunLab 目录使用

以下示例只打印结果。命令中的 JSON 均为预先保存的本地副本，公开代码不附带游戏地图。

~~~powershell
python -B Atlas/Pilot/motion.py --map proof/live/fort02-map.json --from 30.45 83.09 --to 20.92 104.92 --target wall --skills wall double dash --hp 10 --json
python -B Atlas/Pilot/motion.py --map proof/live/fort02-map.json --from 20.92 104.12 --flags WCF --to 31.12 109.29 --skills wall double dash --hp 10
python -B Atlas/Pilot/motion.py --map proof/live/fort06-map.json --from 323.25 4.60 --to 325.32 21.57 --skills wall double dash --hp 10
python -B Atlas/Pilot/motion.py --snapshot observation-copy.json --scene Bay_Fort_02 --to 40.7 137.57 --json
~~~

仅有地图时，按 `--from` 和 `--hp` 构造静止起点。默认标记为 `G`，已确认贴墙滑行才使用 `--flags WCF`。这种方式缺少当前菜单、附近敌人、地面采样和速度等信息，只适用于几何推演。未指定 `--skills` 时只考虑普通步行和单跳。

完整快照使用已解码的 `state`、`near`、`room`、`map`。示例使用项目内合成图，可直接在 RunLab 目录用 Python 运行。

~~~python
from Atlas.Pilot.motion import recommend
from Atlas.Pilot.samples import demo

geometry, start, goal = demo('tower')
scene = geometry['room']
s = {
    'map': geometry,
    'state': dict(scene=scene, state='PLAYING', flags='G', xy=start, velocity='0,0',
                  hp=8, connected=True, current='', remaining=0),
    'room': dict(scene=scene, player={'hasWalljump': True}),
    'near': dict(scene=scene, here=start, samples=[]),
}
result = recommend(s, *goal, expected_scene=scene)
print(result)
~~~

## 返回值与复核

`recommend(snapshot, x, y, *, target='auto', skills=None, expected_scene=None, min_hp=3, max_kicks=5)` 返回可序列化的字典，不修改输入。

| 字段 | 用法 |
|---|---|
| `status` | `candidate` 有一段候选，`done` 已在目标附近，`stop` 拒绝并给出 `reason`。只有候选带非空 `keys`。 |
| `start`、`takeoff`、`end` | 初始位置、起跳横坐标、预计段末位置。接近起跳点和翻上台沿可能需要后续确认。 |
| `support` | 平台给出角色中心可站的左右界及站立高度。墙面给出方向和实际边界。 |
| `landingX` | 多组模拟里首次落地的横坐标范围。落地后可能继续走到 `end`。 |
| `attachY`、`contactY` | 预计首次贴墙高度、连续蹬跳结束时的高度范围。墙面目标取近似高度。 |
| `partial` | 为真时只走了一段平地或刚翻上目标平台。重新观测后再规划剩余距离。 |
| `timeoutMs`、`estimatedMs` | 按键时限合计与运动时间估计。到点、触墙、回控等条件可提前结束某一步。 |

- `target='auto'` 优先找站台，找不到时检查附近墙面。可用 `platform` 或 `wall` 限定。请指定同一房间内局部目标，远距离同平台移动每次最多 28 个单位。
- `skills=None` 读取 `room.player`。明确指定时只列已独立确认的 `double`、`dash`、`wall`。快照中显式未解锁的能力仍会禁用。连续同墙蹬跳默认最多 5 次，可用 `max_kicks` 降低上限。
- `here=` 核对房间，`check=` 核对位置区间、最低血量及是否要求着地。先接近再起跳时会再次检查起点。贴墙后续蹬跳也有中间检查。末位 0 仅表示不要求着地，无法代替墙面状态。若 `:wall` 超时，Pad 可能继续下一步。
- 每段执行后必须用新观测确认。受击、提前中止、落点不符、切房或用户接管时停止沿用旧计划。函数无历史状态，重复提交旧快照无法自行发现卡住。调用方应保留独立的帧号、重试和中止保护。
- 暂停时只接受已有自动暂停标记、位于继续按钮的快照。模块不输出暂停或恢复键。普通菜单、断连、排队动作、低血量、未稳定的空中状态以及近处危险会使建议停止或改道。

## 动作和误差

| 动作 | 处理方式 |
|---|---|
| `jump`、`double` | 搜索起跳位置、跳键时长和开始转向的时刻。可以先竖直起跳，脚底越过台沿后再偏移。 |
| `dash`、`double-dash` | 只估计已经同向移动的空中横冲。考虑前摇、加速和松键后的惯性，给窄台和近端目标保留制动余量。 |
| `attach`、`climb`、`vault` | 跳到半空墙面、同墙连续蹬跳、翻上顶端平台。检查墙面连续性、禁止攀附区和每一脚向外弹出的空间。 |
| `kick-double`、`kick-turn-double` | 从已确认的贴墙状态向外起跳。后者等待身体绕开屋檐，再回身上台。 |
| `turn-vault` | 先向外跳，再折返贴住悬空墙，确认位置后反蹬并二段回台。对每一种预测贴墙高度重新检查回程。 |

按约 20 ms 间隔检查角色扫过的空间，包括头顶、实体、单向平台、伤害区和转场门。空中动作使用标称轨迹和八组扰动，起点偏差取左右 0.18、转向误差取早晚 20 ms、最高点偏差取上下 0.28，横冲位移另随时机变化约 0.60。贴墙时横坐标受墙体约束。九组结果是离散压力测试，不能换算成通关概率。未覆盖的动态机关、钩爪环、炮台、风力、游泳、攻击、冲刺冷却和自动翻台时机仍需单独判断。

较高的台沿还会尝试持续更久的二段跳。堡垒 12 两段实录测得约 9.23 的相对高度，长按候选按 9.24 建模。长下落会比较 30 和 39.2 两种终端速度。上下相接的墙面横向误差不超过 0.004 时，取突出一侧计算贴墙位置，仍检查断墙和禁止攀附区域。以上只影响离线估算。

低顶下另有 80 ms 和 230 ms 的短跳接横冲，校准依据分别为 `clam-third-landing`、`fort08-shrine` 两个已保存区间，实测最高相对高度约 1.80、4.62。短跳起手时机对高度影响更大，最高点扰动增加到上下 0.448。只在地面起跳、沿同一方向横冲并能落上实台时考虑，不用来预测空中接墙。这两种时长各只有一条高度样本。

## 离线证据与复测

在 Pilot 目录执行以下命令。

~~~powershell
python -B -m unittest -v test_motion.py test_navigator.py test_pilot.py test_reach.py
~~~

合成测试覆盖双向跨台、反蹬回台、低顶、侧向绕行、单向台、不可攀附区、断墙、尖刺、转场、来袭物和暂停保护。本地有对应副本时额外核对以下记录。缺少副本时相应测试会跳过。

| 已保存记录 | 离线对照 |
|---|---|
| `fort02-small/left/middle/right/top` | 五个起点均能生成建议。前四段二段跳的实际最高相对高度为 8.70～8.89，标称模型为 8.91。左墙三蹬终点实测 y104.92，预测 y105.02。 |
| `fort01-up` | 在模型写成后以另一房间的记录复核。同墙 y41.91 起两蹬，实测 y52.47，预测 y52.46。再以 y57.76 为贴墙目标会触及转场区，规划停止。未建模前面的炮台发射。 |
| `reef-wall`、`reef-wall2`、`reef-b1`、`gamorga-wall`、`gamorga-return` | 五次无遮挡、已有水平速度的空中横冲，480 ms 时横移约 9.31～10.15。标称曲线为 9.70。另一次 `fort01-cannon2` 从静止水平速度起冲，只有 8.55。 |
| `fort06-cliff` | 记录用于设计折返动作。由 (323.25, 4.60) 规划至 (325.32, 21.57)，首跳检查 9 组，回程检查 27 组。实际贴墙约 (320.97, 13.62)，落地位置在预测范围内。 |
| `fort06-cross1/platform/east` | 仅比较已有横向速度的冲刺区间。前两段 480 ms 横移 9.26 和 9.31。第三段受墙面阻挡，按碰撞地图估计先移动 5.835 后触墙，实测横移 5.83。 |
| `fort12-wall1/wall2`、`fort08` | 前两份记录用于检查墙体接缝和向上翻台。最后一份只取转场前在堡垒 12 的首个跳跃，和第一份记录共同校准较高的二段跳。 |

这些结果说明模型与指定记录的吻合程度。部分记录参与了参数选择。新生成的按键和原始操作时序存在差异，未在游戏中按新建议连续复跑。
