# 磁石、蓝血船长与进化远航者

2027-01-01，游戏 1.1.33502，正式战斗插件 0.3.1 和 1.1.1。主档从 102% 到 **103%**，猎人日志从 165/258 到 **174/258**。Steam 新增「掠夺者」，共 **49/56**，待上传 0。[上传回执节选](../records/bay/blueblood-upload.txt)只保留该项的两行。进化远航者和祈愿有各自的游戏内结算。

## 事件顺序

1. 从溺亡海渊入口经 09、06、沉船、04、05、02 到 11，击败 1100 血的恐怖之爪并拿磁石。02 和 09 途中死亡后都回收了丝茧，另有一次从游戏菜单保存退出，再从第一槽进入。原生灵丝升腾接飞针的时序见 [02 水泡柱](../records/bay/cave02-flight-2.csv)和 [11 水泡柱](../records/bay/cave11-flight-3.csv)。[脚本](../RunLab/bubble_flight.py)会先量气泡位置，只接受这两段的固定按键和对应起点。未锁定刷新率时有误差。
2. 回米戈处交付，处理堡垒内厅袭击，登舰。三门炮之间靠刺球下劈反弹、吊环和船首蹬墙走通。船首舱盖打掉后很快关上，需立即跟进。[双刺](../records/bay/armada-pairE.csv) · [第三炮](../records/bay/armada-shotC.csv) · [船首](../records/bay/armada-bowJump.csv) · [舰队分段规划](../RunLab/Auto/ARMADA_LIVE.md)
3. 无畏号 01 休息并取得地图，经 02、04、05 到 09 休息，再从 05 进 06，走 02、07、08 到引擎。07 的[炉火](../RunLab/vent_pulse.py)与 08 的[蒸汽喷口](../RunLab/steam_escape.py)都要观察伤害区消失才冲。08 的引擎对象实测名为 `Base/Bay_break_engine`。打破后重生点变成逃生标记。
4. 逃生回 02 后，中井有 `Escape/Roof Collider_Basic (33)` 船壳封顶，直接往上走失败。[规划器](../RunLab/Auto/ship.py)探到遮挡时会停，下面的绕行按现场分段完成。两次死在 02 盐水，均成功取回丝茧。第二次在约 (216.63,52.6) 向左下劈反弹回台，再从 y≈43.37 用飞针和横冲去右四门。[丝茧回收](../records/bay/ship-2-corpse3.csv) · [右四门](../records/bay/ship-2-saltDash1.csv)
5. 04 向右逆流，用低跳、空冲接飞针，靠 x≈307 左蹬墙转右上。05 从东井上顶，破墙到 01，走左口回 02 顶层，再向左到 03 破窗。见 [04 前半](../records/bay/ship-4-stream2.csv)、[后半](../records/bay/ship-4-stream3.csv)、[05 下段](../records/bay/ship-5-flight4.csv)、[中段](../records/bay/ship-5-flight5.csv)、[上段](../records/bay/ship-5-flight6.csv)、[03 破窗](../records/bay/ship-3-shatter.csv)。
6. 孵育崖在 x≈314.63 原生升腾脱檐。到 x≈308.52 后海面上涨，从 x≈304.2 [向左抢时间](../records/bay/island-tide3.csv)。到 x≈282.79 后[连续借两个荚弹起](../records/bay/island-pod3.csv)。飞针借力后向右二段跳和空冲。第二个荚从 x≈278.68、y≈42 的左壁起跳。
7. 用进化猎人登顶，终战首次击败 1600 血的蓝血船长。[战后对话](../records/bay/island-blueepilogue.jpg)后出现获取提示，按上再分次缚丝，04:38 出现[已进化纹章 · 远航者](../records/bay/island-crestproof2.jpg)，原生标记 `upgradedSeafarerCrest=true`，自动装备 `Seafarer_v2`。04:39 确认[悲恸之海](../records/bay/island-wish.jpg)后日志由 171 变成 174。之后在艇内长椅换回 `Hunter_v3`，丝茧遗失池为 0。

## 捕捞者仪式

盐沫庄园西侧借荚登高，东侧从水下回屋。开启西侧单向墙和通往上层长椅的活板门。斯克拉奇交给主角[投线器和钓具](../records/bay/manor-sk-kit.jpg)、[网具](../records/bay/manor-sk-net.jpg)。在上层长椅把投线器装入猎人的上方红槽，保留蚤酿。见[西侧前段](../records/bay/manor-wall4b.csv)、[后段](../records/bay/manor-wall4c.csv)和[东侧回屋](../records/bay/manor-east4.csv)。

[艇顶试钓](../RunLab/deck_fish.py)只在指定港口原地投普通饵。它检查当前房间、抛投方向、艇顶范围、投线器槽位、附近威胁、鱼群、背包与交付差值，每批上限 12 竿。钓物会在后方跳动，可能掉进舱口或落海。上钩回执不能证明收获。首两站实际收到 5 种共 8 只。收竿后从艇首小跳回舱，见[双子岛返艇](../records/bay/fish-twins-injump.csv)。后续依照[鱼种表](../RunLab/Bay/水生虫.md)核对。领取忆痕需要实际交付。

## 验证范围

以上是按房间复核的实机片段，中间有人为选路、重新观测和重试。输入只走游戏按键，不修改存档和进度。暂停与标题的单键操作需[最近截图回执](../RunLab/checkpoint_key.py)，并由[保护模块](../RunLab/Auto/guard.py)检查准确页面。公开工作树首轮回归共 1,032 项 Python 测试，892 项通过，140 项按条件跳过，战斗模拟 62 项断言通过。未在正式游戏部署 0.3.2 或 1.1.2。
