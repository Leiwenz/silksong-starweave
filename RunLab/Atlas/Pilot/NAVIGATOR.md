# 基于快照的逐段导航

`navigator.navigate` 只做本轮判断。调用方提供已解码的四份观测和一个局部字典，函数返回文本。模块不读取游戏目录或会话，不发送按键，不启动进程，不进行部署。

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

新快照用于重新判断地图、附近地面采样、敌人移动趋势和已到达的平台。相同帧和相同标识的重复快照会拒绝继续。人工暂停不发操作。已由 Pad 自动暂停且处于支持的菜单位置时，沿用 Pad 既有恢复流程。

可支持普通移动、原生自动翻台、二段跳、冲刺、同墙蹬跳、有限的空中接墙及安全下落。水域、强制剧情、复杂首领、持续风柱、弹跳荚与飞针衔接仍需独立策略。碰撞快照缺少的动态机关和受击时序无法由离线模型保证。

在 Pilot 目录运行测试。

```powershell
python -B -m unittest -v test_navigator.py test_pilot.py
```

测试用合成反馈检验流程和重试分支，并用既有 Atlas 碰撞数据检查教程区与蛤蜊岛顶部的决策。合成图中对预测终点的确认专用于单元测试，不是实机通过记录。
