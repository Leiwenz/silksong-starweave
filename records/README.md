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
| 航海家 | 未完成 | 得到泅海号 |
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
