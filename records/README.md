# 挑战记录

起点取自本地 Steam 统计的只读快照，已完成 47/56。主档与钢魂新档分开。游戏内观察到的进展、结局结算和 Steam 已确认的结果分别记录。

| 成就 | 正式挑战起点 | 目标 |
|---|---|---|
| 众灵汇集 | 主档日志 160/258 | 交齐猎人日志并取得猎人忆痕 |
| 疾丝跑者 | 未完成 | 5 小时内完成游戏 |
| 极速圆满 | 未完成 | 30 小时内达到 100% 并完成游戏 |
| 钢铁之魂 | 未完成 | 钢魂模式完成游戏 |
| 钢铁之心 | 未完成 | 钢魂模式达到 100% 并完成游戏 |
| 掠夺者 | 未完成 | 击败蓝血船长 |
| 海渊的女儿 | 未完成 | 击败生质迪娅 |
| 航海家 | 未完成 | [已确认得到泅海号](voyager.txt) |
| 捕捞者 | 未完成 | 取得捕捞者忆痕 |

测试副本与 Steam 断开，使用本机存档的隔离副本。测试中的胜负不计入正式进度。
## 正式档 · 蛤咬湾

- [第一次出航](inputs/2026-12-31-232141-live.txt)用的是 0.3.0 试验版，已停用。试飞那一段没有解锁新成就。掉水后用正常跳跃、冲刺和挥针取回丝茧里的念珠，[拾回时的画面](first-recovery.jpg)显示余额正在回补。
- [第二次实战](inputs/2026-12-31-233245-live.txt)开始使用纯攻防 0.3.1。尝试原生灵丝升腾时无法抓住合适的顶面，随后沿岛内原生鼓风蚌逐层上行。
- [开伞借风](bay/clam-updraft.jpg)的状态机为 Umbrella Float / Updraft Rise。[第一段](bay/clam-first-landing.csv)和[第三段](bay/clam-third-landing.csv)均记录了真实动作轨迹。风柱的激活和取消取决于演奏与攻击的时机。

- 通过[第四至第五段](bay/clam-to-109.csv)和[下一段](bay/clam-to-133.csv)的腾跃到达[上层](bay/clam-ledge.jpg)，从[原生蓄力升腾轨迹](bay/soar-upper.csv)可复核 d、ds 按键、耗丝和标记 V。使用[望远镜](bay/clam-telescope.jpg)后，发现[加莫加](bay/gamorga-unlocked.jpg)，[地点标记](bay/gamorga-unlocked.json)为真。

## 2027-01-01　船虫的避雷球与三处转轮

- 在酒馆和[皮普交谈](bay/peep.jpg)接到[漂流之虫](bay/raft-quest.jpg)，乘船到捕捞者木筏。通过[遭遇战](bay/raft-fight-screen.jpg)后再次调查，出现[祈愿完成](bay/raft-solved.jpg)，再获得[避雷球](bay/raft-bulb.jpg)。此时[猎人日志](bay/raft-solved-journal.json)为 161/258，鼓风蚌已完成。祈愿结算时物品标记尚未变动，后续对话结束才记录[拾取](bay/raft-bulb.json)。
- 选择加莫加航线，支付 70 念珠并在[抵达](bay/gamorga-boat.jpg)后确认[船虫已收到避雷球](bay/gamorga-boat.json)。左侧受雷击，改走中间的[竖井](bay/gamorga-first-shaft.csv)，接着点亮[第一条线路](bay/gamorga-power-1.jpg)。原生钩爪接二段跳时机过晚会落到下方地刺。[调整后的输入](bay/gamorga-cross.csv)成功落在上层，从这里向左找到[第二个转轮](bay/gamorga-power-2.jpg)。两个转轮均进入 Open Mechanism。
- 早期逐步测试每段自动暂停。更改后使用 normal，并在发键前确认当前菜单。00:06:44 有一段操作与选项页重叠，该次未发生位移，无法仅靠日志确认菜单项有无改变。跨日记录沿用[同一次会话](inputs/2026-12-31-233245-live.txt)的原文件名。

- 从水面附近的平台冲刺、二段跳和钩爪仍然够不到外海转轮所在的小岛。回头走[高台路线](bay/gamorga-east.csv)，在高约 85 的平台右端起跳，使用原生二段跳、冲刺、钩爪和长按跳开伞。实录中一段稳定的水平速度约 8.5，下降速度约 6，在 [x483 落地](bay/gamorga-glide.csv)后挥针转动[第三处机关](bay/gamorga-power-3.jpg)。[三处转轮的现场状态](bay/gamorga-power.txt)均为 Open Mechanism。
- 返回中央竖井，从约 (310,88) 起跳，横冲过尖刺并[沿右壁蹬墙](bay/gamorga-wall.csv)，再蹬左跳切入[上半段窄道](bay/gamorga-squeeze.csv)。在[塔顶](bay/gamorga-lab-door.jpg)互动，确认[门开](bay/gamorga-open.jpg)。进入实验室分别拿到[研究者钥匙](bay/researcher-key.jpg)和[加莫加地图](bay/gamorga-map.jpg)。随后从高台[向西滑翔](bay/gamorga-return.csv)回船休息。
- 正常返回标题并关闭游戏，更新本地控制器。重启重新选择一号存档后核对到 Bay Island Lab Key × 1、Simple Key × 1，塔顶已开启。首次复测能读到加莫加西侧鱼池的三个候选种，投线器未装备。

## 生质拉克斯与坍塌通道

- [新会话](inputs/2027-01-01-002047-live.txt)前往中央地板锁，确认[使用研究者钥匙](bay/researcher-use.jpg)。进[地下实验室](bay/gamorga-basement.jpg)后简易钥匙仍为 1。沿途击破啄虫后，坐[地下长椅](bay/basement-bench.jpg)。
- 下层检查后[坠入水中](bay/laks-fall.csv)。本场对手为[生质拉克斯](bay/laks-name.jpg)。初始头部 950 血，角色一度只剩 1 血，在[空中缚丝](bay/laks-bind.csv)后回到 8 血。再次交换伤害并治疗，接下来一次观测的[头部血量为 370](bay/laks-roar-room.json)。按键持续以出水跳、二段跳、挥针为主，随后[打入死亡演出](bay/laks-finish.jpg)。
- [战后日志](bay/laks-dead-journal.json)完成 162/258，生质拉克斯已从缺口中移除。[潜艇仍未解锁](bay/laks-dead.json)。逃生途中在上升弯道被落石和地刺打至 1 血，5 丝无法缚丝，主动从游戏菜单保存退出。

## 航海家 · Steam 已确认 48/56

- 上次保存退出后的[实际出生点](bay/escape-restart.json)在逃生通道内，角色满血，念珠仍是 41,133。[向上过弯](bay/escape-rise.csv)时先按下与钩爪开始原生蓄力，再从右壁蹬跳，向左穿过狭缝。另一侧[下行](bay/escape-zigzag.csv)时先往左发钩爪，下落后往右冲刺。
- 挥针打下[绞盘](bay/sub-switch.jpg)，游戏首先记录[潜艇解锁](bay/sub-switch.json)。跳进[舱口](bay/sub-hatch.jpg)，在[舱内](bay/sub-inside.jpg)休息，再用[航行装置](bay/sub-map.jpg)从加莫加去尖滩礁。首航前读取的 Steam 统计仍是 47/56。
- 在[首航画面](bay/sub-travel.jpg)读取到[首次航行标记](bay/sub-travel.json)变为真。[到达尖滩礁](bay/sub-arrived.jpg)后，游戏报告上传完成，Steam 缓存由 47 变为 48，待提交数为 0。详见[前后核对与原始回执](voyager.txt)。游戏原生过场隐藏场景内角色，过场里的位置数据不代表可操作角色的位移。

## 尖滩礁 · 先确认游戏是否接受敲击

- 第一次在岛中部[落水](bay/reef-water.jpg)，复活后读到[丝茧里的 20,501 枚念珠](bay/reef-left.json)。重新登岛，经第一处高台到 (408,14) 附近，挥针[取回](bay/reef-recovered.jpg)。[遗失金额归零](bay/reef-recovered.json)，当时余额为 41,020。
- 高处 B 从右侧靠近。下水游到竖井，沿墙交替跳上[右平台](bay/reef-wall.csv)，朝左分[第一段](bay/reef-b1.csv)、[第二段](bay/reef-b2.csv)过刺。折返时，从右边平台[用钩爪勾中网兜](bay/reef-claw-c.csv)，再于约 x402 上挑。
- 虽有 [A](bay/chime-aa1.jpg)、[B](bay/chime-b2.jpg)、[C](bay/chime-c.jpg)、[D](bay/chime-d.jpg) 各自被击动的画面，最后等候未出现望远镜。这次不算解谜完成。之后加入只读观察，逐次记录原生 HitSequence 的计数。

## 尖滩礁通过与堡垒交接

- [机关读数](bay/reef-counter-aa-switches.json)显示近战和附赠剑气可在一次挥针内各触发一次。随后按 A 两次、B 三次、C 一次、D 一次复核计数，[机关完成](bay/fort-reached-switches.json)，从[望远镜](bay/fort-telescope.jpg)发现堡垒并[乘艇抵达](bay/fort-arrival.jpg)。
- [堡垒第二间](bay/handoff-fort02.jpg)已手动暂停，猎人日志 163/258，Steam 48/56。见[交接、四段自动运行和接手记录](../docs/handoff.md)。本轮游戏使用 0.3.1，近战单击触发两次的问题已有离线修复，尚待新版本实机复核。
