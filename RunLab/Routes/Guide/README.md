# 五钟钢魂首通离线指路

面向 1.1.33502，首个结局目标为 5 小时内织者女王。程序只处理手动指定的本地 JSON 副本或标准输入。不会查找游戏、会话、账号或存档，不发按键，不修改进度，也不持续后台运行。累计编号由调用方保留。示例和测试全部使用模拟数据。

## 一分钟试用

在本目录用 Python 3.11 或更高版本运行。无第三方依赖。Windows PowerShell 可先用下面的命令让中文以 UTF-8 输出。

```powershell
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
python -B .\guide.py --bundle .\example.json --hops 3
python -B .\guide.py --show 86
python -B .\guide.py --fields
```

示例是从 Tut_02 回到 Tut_01 的中层。给上一轮编号 2，程序应定位到第 **3** 步，走右中口 right2。门前站台约 (79.72, 35.55)，门心 (80.50, 38.00)，下一房 Tut_01b 入门中心 (58.00, 38.00)。最后一个坐标属于下一房，实际落地后必须重新读图。**公开版未分发逐房地形**，使用 `--hops` 时会提示跳过跳台推算，仍保留上述坐标和路线。附带完整对应地形时还会给出从约 x46.67 跳至 x53.33 的候选。

## 使用手动提供的快照

```powershell
python -B .\guide.py --room .\sample\room.json --progress .\sample\progress.json --bag .\sample\bag.json --step 2
python -B .\guide.py --room .\sample\room.json --progress .\sample\progress.json --bag .\sample\bag.json --through 2 --hops 3 --json
```

以上 sample 路径仅为示意，实际使用时替换成自己选定的三份副本。脚本不会自动创建或搜索该目录。公开版的模拟快照合并保存在 [example.json](example.json)，直接使用 `--bundle` 即可。

```powershell
Get-Content -Raw -Encoding UTF8 .\example.json | python -B .\guide.py --bundle - --json
```

- `--step N` 表示上一轮输出的 step 或当前正在处理的编号。开局给 1。**只有实际换房后才更新判断**。在同一房里补材料、打首领或开机关时，继续传同一编号。
- `--through N` 表示已完成且已经离开的最后一步。开局给 0。与 `--step` 二选一。两个参数都不传时，会尝试凭房名、已学能力、当前层或到入口的距离定位。证据不够返回候选号。
- 可给 `--previous Tut_02` 或 `--entry left2` 限制上一房和当前入口。入口使用上一步的 entry，勿填当前计划前往的出口。已绕路可提供新的实际入口。切房过快时先确认现场房间名。
- `--show 179` 查看静态指引。未传快照时列出需核对的能力，不当作缺失。退出码 0 表示成功产生判断，仍应检查 status 和 todo，退出码 2 为输入错误。
- `--json` 方便其他程序读取。关键字段为 step、status、action、todo、gate、layer、warnings、fields 和 remainingSeconds。step 是当前房的路线位置。plannedNext 只是路线表里的后继编号，不代表已出门。重点先看 action 与 todo。
- `--hops 1` 到 `--hops 8` 可选。仅在站稳、模型能找到附近支撑、没有未处理任务、没有近处威胁且门未明确关闭时尝试。读取同级工程的 Atlas 离线平台模块及地形副本，禁用刷新。不调用游戏资源提取。独立分发可只带 guide.py、rules.py、bells.json 和本说明，此时不提供跳台推算。
- `--spines 14` 代表人工核验的刺芯数。接单、捡满 25、略过免费磨针或拾取圣筒若无法从快照证明，可用 `--confirmed 40 42 89 149` 中相应的单个编号确认。只影响当次显示，不绕过确定为假的能力、战斗或旋律。数量已确认只有 14 枚时，传 42 仍会提示继续收集。

## 需要的只读字段

来源为 Pad 的 SilkPad.cs 中 Details、Progress 和 Observe.cs 中 Inventory。由原有采集方在同一阶段取得三份快照，再手动交给本工具。下面仅是采集词条。本工具不发送这些词条。每次 `read=` 都生成一份新的 progress，所需关键词合并为一次，逗号之间不要有空格。

```text
room bag read=defeatedMossMother,churchKeeperIntro,hasSilkSpecial,defeatedBellBeast,silkRegenMax,bellShrine,hasDash,defeatedLace1,hasBrolly,CollectedCommonSpine,defeatedSongGolem,hitCrowCourtSwitch,defeatedCrowCourt,greymoor_04_battleCompleted,CaravanTroupeLocation,defeatedVampireGnatBoss,defeatedSplinterQueen,hasWalljump,spinnerDefeated,hasNeedolin,nailUpgrades,defeatedLastJudge,SeenLastJudgeGateOpen,song_27_opened,collectedWardKey,defeatedCogworkDancers,opened_cog_06_door,completedLibraryEntryBattle,libraryRoofShortcut,defeatedTrobbio,hasHarpoonDash,GivenLibrarianRelic,HasMelody,hang04Battle,UnlockedMelodyLift,defeatedLaceTower,soulSnareReady,blackThreadWorld,hasDoubleJump
```

|来源|读取内容|用途|
|---|---|---|
|room|scene、state、timer、enabledStates|解析站位、生命、丝量、念珠、纹章、暂停和转场。完整运行计时取 timer，player.playTime 仅作存档时刻参考|
|room.player|mode、hasDash、hasBrolly、hasWalljump、hasHarpoonDash、hasDoubleJump、hasNeedolin|原生移动和演奏条件。即使有战斗或空中机动增强，也不凭模组推断已获能力|
|room.gates|name、to、gate、xy、door、closed|核对出口、下一房入口和关闭状态。closed=false 仅表明未被标成 inactive，仍可能有墙、拉杆或战斗挡路|
|room.foes|name、hp、xy、live|活跃首领及八单位内的敌人。敌方坐标不当作落点。当前没有敌人也不自动宣判胜利|
|progress|上面 39 个查询词|大小写不敏感的字段名子串。bellShrine 展开为五钟和盟地钟，HasMelody 对应三曲。未知和 false 分开处理|
|bag|CurrentCrestID、nailUpgrades、items[].name 与 n、tools[].name 与 owned|核对丝之矛、Cogfly、磨针和材料。只匹配可识别的内部名。CollectedCommonSpine 只是布尔值，不说明有 25 枚。圣筒属于遗物，不保证出现在 items 中|

能力、磨针或当前纹章的重复字段冲突时，会提示重读。progress 与 bag 没有可靠的统一采集批次号，无法发现每一份过期快照。低血、死亡、转场、剧情锁定时不输出直接移动目标。暂停时仍允许看路线。未知房间只列快照上未标关闭的相邻主房供人工核对。

## 五钟线速查

|累计编号|主要目标和关键分层|
|---|---|
|1–18|苔穴三次回到 Tut_01，依次走 left3、right2、left1。第 15 步取丝之矛，第 17 步钟兽和丝心，第 18 步首钟|
|19–34|Bone_09 走右下 y8。第 30 步先拿疾风步并开捷径，再回深坞打蕾丝，第 34 步第二钟|
|35–49|第 40 步接裁缝任务，42 采集，44 交 25 刺芯，46 第四圣咏团，47 进右上绕开风井锁杆，49 开上下两杆|
|50–67|第 54 步鸦巢战后开气球杆，第 58 步灰沼钟。第 66 步通常为荒沼翼主，旅团已迁入时以现场为准|
|68–90|先在壳木林反开返程门，再打修女。第 82 步取蛛攀术，86 黑寡妇、织忆弦针和钟心镇钟，89 免费磨针|
|91–107|第 99 步壳木林钟，第 106、107 步复核前五钟。末代裁决者倒地后避开爆炸|
|108–124|第 109 步上斩调整天平走 y68 暗道，省去初访故障升降机。121 盟地钟不占五钟名额。124 打机枢舞者并下到下半区|
|125–144|第 125 步开上下捷径。第 130 步预开斜梯。136 特罗比奥，137 电梯底开左闸，143 取飞针索后清熔炉连战|
|145–161|149 取圣筒，151 交管理员，152 经顶部斜梯回盟地。第 160 步拼柱并演奏，初始未敲时各排从左至右为 1333、2003、0111、1102|
|162–178|从餐厅绕进高庭西口。173 开下方回程杆，174 连战，175 学指挥家旋律，从地板口回舞者房|
|179–184|核三曲再乘剧情升降机，蕾丝二战后取丝心，Tube_Hub 初见走中层左门。第 184 步选缚丝，正常继续到结算|

路线主动省略无关购物与收集，保留常规能力取得和已知反向锁。已获丝之矛、已学冲刺、已敲指定钟、已完成对应旋律等情况下，允许在**同一房间**选择后面某次经过的出口，减少重走。没有使用瞬移、退出回椅、钟道网络或额外交通。升降机和结局由剧情触发，没有普通门的段落不伪造入口坐标。计时预算只是提醒，不能代替原生结算或平台回执。

## 坐标和验证

- 向右、向上为正。gate.xy 是当前出口中心，gate.approach 是靠近该出口的静态站位，gate.arrival 是下一房门心。room 的运行坐标优先于离线门心。变化超过 1.25 个单位时舍弃旧平台。入口、相对方向和坐标差不代表能穿越墙面。
- 首次进入的 184 步共 131 个主房和 42 个会重复经过的房间。182 次普通转移已核对目标和入口名，2 个剧情过渡。142 步有静态门前站位候选。动态气流、怪物下劈、藤墙、移动平台、连续蹬墙及模组动作时序都需现场核对。
- [build_guide.py](build_guide.py) 从上级 route-bells.tsv 与相邻 Atlas 的完整导出表生成 [bells.json](bells.json)。只在需要更新离线索引时执行。公开版缺少地形时，重建命令只核对已有路线的房间和门名，保留原索引。输入表、模型、路线变更后应一并核对 rules.py 内的编号和标志。
- [test_guide.py](test_guide.py) 用模拟快照覆盖所有行，分别用当前编号、上一轮编号、上次已离开的编号判断，另测重复房、交互门替换、过期快照、能力、采集、三旋律、结算与低血。没有真实游戏通行或成就验证。
- 开局第 1 至 5 步分别用 (48,4.55)、(149,11.55)、(1,32.55)、(59,35.55)、(79,88.55) 模拟站位，Atlas 在五段均找到了普通跳台的几何候选。结果不包含敌人、实时状态机或纹章模组影响。

```powershell
python -B -m unittest discover -s . -p 'test*.py'
```
