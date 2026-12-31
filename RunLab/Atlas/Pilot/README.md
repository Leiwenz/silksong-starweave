# Pilot 离线跳台规划

只根据已保存的地图、站立坐标和已解锁能力，计算供人审查的分段按键文本。Python 3.11 标准库即可运行。不导入控制器，不访问游戏进程、会话、存档、账户或网络，不写命令文件。

已有房间状态短串和目标时，使用 [reach 单段建议](NAVIGATOR.md)。需要核对空中横冲、贴墙、反蹬和回身翻台的预测值时，参见 [动作模型](MOTION.md)。

## 先用合成图

在 Pilot 目录打开 PowerShell。以下命令只打印候选路线，不会执行输出里的动作。

```powershell
python -B .\pilot.py --demo flat --skills dash
python -B .\pilot.py --demo steps --first 2
python -B .\pilot.py --demo gap --skills double dash
python -B .\pilot.py --demo tower --skills wall
python -B .\pilot.py --demo soar --skills soar --silk 1
python -B .\samples.py steps | python -B .\pilot.py --map - --from 2 1.57 --to 65 13.57 --first 2
```

`--demo open` 是无挂顶反例。`--demo trap` 有一堵贯通的伤害墙。两种都应报告 partial。

## 使用已保存的副本

`--map` 接受 Pad 导出的 Geometry 格式。根对象为 room 和 rows，碰撞行含 layer、name、trigger、oneway、hazard、bounds、paths。坐标均是世界坐标。bounds 顺序为左、下、右、上。paths 为多条点列或 null。输入的起点和终点均使用角色站立时 Transform.x 和 Transform.y，脚底约低 1.553 个单位。

```powershell
python -B .\pilot.py --map .\room-copy.json --list
python -B .\pilot.py --map .\room-copy.json --from 12 5.55 --to 84.5 25.55 --skills double dash wall --first 2
python -B .\pilot.py --map .\room-copy.json --trace .\landed.csv --to 84.5 25.55 --abilities-json .\abilities-copy.json --json
```

上面的文件名是示例。只传入离线副本。`--trace` 读取 CSV 最后一行，要求角色在地面且无受击、游泳或危险复位标记。CSV 本身没有房间名，必须另行确认与输入地图一致。若上一段失败，使用新落地位置重新推算。不要在半空用旧站位继续。

| 选项 | 作用 |
|---|---|
| `--skills double dash wall soar` | 只列实际拥有的能力，依次为二段跳、冲刺、蹬墙、原生灵丝升腾。未指定时只用普通移动、跳跃、下落和原生自动翻台。 |
| `--abilities-json` | 从同场景详情副本的 player 对象读取 hasDoubleJump、hasDash、hasWalljump、hasSuperJump。旧详情可能缺少 hasSuperJump，已实际解锁才额外指定 soar。显式 false 与手工声明冲突时停止。 |
| `--silk 1` | 允许在几何候选中为一次原生升腾预留 1 丝。默认为 0。 |
| `--gate left3` | 以门内侧安全站台为目标，不穿门。需要对应门的触发框。 |
| `--first 2` | 仅展示前两段，便于逐段查看。 |
| `--list` | 打印过滤后各平台的 [可站最左 x, 可站最右 x, 站立 y]。 |
| `--json` | 输出 UTF-8 JSON，包含各段 start、end、keys、timeoutMs、support 和备注。 |
| `--limit 150` | 搜索状态上限，包含剩余丝量状态。默认 150。 |

## 本地 Atlas 作为输入

若上层目录已有 rooms.json 和 terrain，可直接查房间。clearance 中的派生数据会补充尖刺轮廓和不能蹬墙的区域。仅 Atlas 支持 `--normal-world`，用于纳入已确认由首幕场景条件加载的实体平台。

```powershell
python -B .\pilot.py --atlas Tut_01 --from 48 4.55 --gate left3 --normal-world
python -B .\pilot.py --atlas Tut_02 --from 149 11.55 --gate right1 --normal-world --first 4
python -B .\pilot.py --atlas Tut_01b --from 59 35.55 --gate left1 --normal-world
python -B .\pilot.py --atlas Bay_Island_Clam --from 281.52 147.84 --to 275.58 177.36 --skills double dash wall soar --silk 1
```

Atlas 的物件初始状态可能与当前剧情不同，已有实时游玩时保存的碰撞副本优先。无对应派生数据时，尖刺按位置附近一格估算。怪物和机关无法从 Atlas 判断当前活动情况。

## 如何审查

**每行是单独一段。** 开始前核实房间、当前站位、可见平台、资源和敌人。先完成接近段，再根据实际坐标复核起跳段。到达目标横坐标不表示落地成功。受击、超时、方向相反、门已关闭、地图变化或落台不符时，停止使用后续计划。

- `here=房间` 检查所在场景。控制端超时会切换到下一步，不能把一步的超时当作整个计划自动停止。
- `~X` 在横向距离不足 0.18 或越过目标时结束。`~X,0,c` 允许在距离大于 8 时按冲刺。SilkPad 会先解析两个数字，横向模式忽略第二个数，因此这里填 0，不能留空。长平台会提前留出一段制动区。长距离接近段使用 `:danger`，可能在终点前停下。此时先复核当前位置。
- `:x>目标` 和 `:x<目标` 是短程方向松开条件。`:land` 和 `:control` 用于落地或着地并可输入后的停顿。在同一份静态地图上，工具还会把完整轨迹左右平移 0.05、0.10、0.18、0.25、0.35 个单位，分别报告连续通过的偏差。offsetTolerance 不代表成功概率。蹬墙与自动翻台依赖真实墙体接触，未做这一平移测试。
- `%Y` 只调用 Pad 已有的原生下加蓄力组合。按目标高度结束该输入段后，需要显式按跳取消。工具要求预算足够、角色站稳、可挂顶、上方无检测到的障碍。取消后的额外上升和侧移依赖回控帧。没有挂顶或无法验证净空时，不会给出该候选。
- candidate 代表几何搜索找到候选，返回码 0。partial 表示只找到部分路径或无可达下一步。unresolved 表示起点或目标中心没有可靠支撑。这两种均返回码 2。格式错误返回 1。

离线全区复查见 [区域模拟报告](region-sim.json) 和 [复测说明](NAVIGATOR.md#全区地形和连续落脚点)。`Field.snap` 可用于索引附近台面，行动前还应通过 `Field.stance` 确认脚下中心、站立高度和身体净空。将 Atlas 切片投影成矩形时使用 `region_check.geometry`，保留不承重的斜顶、禁攀区和伤害区。

## 校准与验证

```powershell
python -B -m unittest -v test_pilot.py
python -B .\calibrate.py '..\..\proof\live\*.csv'
```

测试包含合成图、可选 Atlas 房间和可选已保存的 CSV 样本。没有本地调查数据的环境会跳过对应检查。校准只读显式指定的已保存 CSV，计算观测分布，不自动更新参数。

本机 33502 的旧记录中，常规水平速度中位 8.25，升腾速度中位 33。6 次高速横冲的峰值均为 44，按键到首次高速采样的中位间隔约 264 ms，480 ms 横移中位 9.337，其中一次仅 4.30。两次升腾按跳取消后 200 ms 仍上升约 5.77 和 5.82。对应上层测试的实录取消高度约 175.27，候选为 174.94。该记录参与了参数估算，只能用于一致性核对，未做新的游戏实测。

模型按约 20 ms 物理步长检查角色实体扫过的空间。考虑头顶、台沿、单向平台和碰撞多边形。长障碍、静态伤害区、墙面属性不完整、斜面、动态物、招式差异、键位切换及帧延迟都可能造成误差。工具没有推断战斗、弹跳荚、风柱、剧情开关和飞针接续的时序。实际地图里某些单向门或禁止攀附的组件也未必出现在快照中。
