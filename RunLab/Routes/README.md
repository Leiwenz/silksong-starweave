# 丝之歌 1.1.33502 钢魂与计时路线

本目录只含路线研究和数据表。未启动游戏或 Steam，未读写存档、成就数据文件，未运行游戏内测试。表里的坐标是房间坐标系内的场景对象中心，用于辨认出口和地标。地形碰撞、可抓边位置、当局拉杆、钥匙、激活时机、首领封门和进度分支仍须现场确认。

## 跑法选择

若钢魂尚未解锁，先用普通模式完成一次原生结局。若已解锁，建议同一新钢魂档先在 5 小时内拿普通结局，正常继续该档，随后补齐 100% 并于 30 小时内完成第三幕真结局。只想拿钢魂通关和 5 小时时，可以在第一次结算后停。

- **合并四项优先五钟。** 直接按 [route-bells.tsv](route-bells.tsv) 顺序走。184 行包含剧情升降机与结局。五处为髓骨洞窟、深坞、灰沼、钟心镇、壳木林。固定出口便于执行。打末代裁决者还能满足跳蚤旅团的后续迁移条件。圣歌盟地钟不计入这五处。到大门天平厅，向上打秤盘调整高度，爬上方右墙找暗道，可绕开西工场初访。
- **只求首通可走迷瘴。** 用 [route-mist.tsv](route-mist.tsv) 的 166 行，另计动态迷瘴房。可省鸦巢连战、五钟凑齐和末代裁决者，额外得到幽影的十字绣。到 Dust_05 从左上破墙入迷瘴，逐房在金蛾旁演奏，跟随金蛾指向出口。直至 Dust_09 地面 door2 才接后段。不要按 Dust_Maze 编号顺走。迷瘴耗时看熟练度与布局，表行少不能证明更快。后续要进第三幕，仍需补齐大门及旅团进度。
- **两线共用后半段。** 圣歌盟地敲钟 → 机枢舞者 → 机枢下半区开右侧和右上捷径 → 低语书库走上下回环 → 特罗比奥 → 电梯底先开左闸 → 第十二建筑师左侧升风道 → 熔炉飞针索及连战 → 回电梯下方右去拿圣筒 → 交管理员 → 机枢核心 → 高庭 → 回舞者房奏三重旋律 → 摇篮蕾丝二战 → 苍白之母。无诅咒状态，末尾选缚丝 Bind 进入织者女王结局。看完原生结算，再检查游戏内和平台状态。
- **可省项。** 首通无需二段跳、跳蚤全收集、食材线、地图全购、巫师诅咒、白愈厅、海上 DLC、全纹章或全工具。优先用黑寡妇后免费磨针，工艺金属留给高庭 Hang_09 的 Cogfly。若带苍白油回钟心镇方便，可在 [steps.tsv](steps.tsv) 第 08 段第二次经过 Library_04、进舞台前插入 O.oil。返镇需走回头路，取油本身不会自动加攻击力。100% 线则尽早把油和沿途跳蚤收下。
- **计时自检。** 建议预算为深坞蕾丝前 0:45、过黑寡妇 1:40、进圣堡 2:15、飞针索 3:10、三曲 4:10、结算 4:45。这些是规划预算，尚无本机实跑成绩。钢魂看生存，触发低血时先脱离危险并回血。先暂停或打开完整背包再查表。游戏中的动画、过门、对话尽量按计时处理。

### 几个易走错处

1. 开局从 Tut_01 左下 left3 出，Tut_02 右上 right1 返，再向右中进 Tut_01b，从左上回 Tut_01 进教堂。Bone_03 的左中门先去制图师，钟门要从钟兽侧开启。Bone_09 右下 y8 免走上方试炼。Dock_01 初访进下路，不能直接走上方冲刺房捷径。
2. 远野先接任务，Bone_East_14 打落发射的刺，凑 25 枚刺芯再交。风井上到 Bone_East_07 右上，若顶部栅栏锁住，走 Bone_East_10 左上返 Bone_East_11 开双杆。跳蚤商队未迁入时荒沼翼主在 Greymoor_08，提前迁入则第二幕可改在 Greymoor_05 见到。
3. 壳木林上段电梯首次在对面启动。常规环路过修女，打完往左经过上层花台取蛛攀术。能稳定引 Phacia 到 Shellwood_10 的可借下劈上像旁平台省一圈，失败就走表中常规路线，钢魂不以险跳为前提。
4. 低语书库第一次到 Library_04 可先开顶部斜梯。管理员要的是 Library_10 里的 Sacred Cylinder，位置约 (14.18, 3.87)。普通音筒无效。Cog_09 未动过时，从上至下的四排按从左到右分别敲 **1333 / 2003 / 0111 / 1102** 次。动过后看白色乐谱线对齐。初始值在 [cog09.tsv](cog09.tsv)。
5. 高庭楼板从上方解锁。首次由 Hang_07 下绕餐厅，经 Song_11 顶层左行到高庭西入口。Hang_06 开地板捷径，通关后可直返舞者房。摇篮 Tube_Hub 从左侧 y86 入 Cradle_01，先开 Cradle_03 右侧捷径，返程才可从 y129 直接进。

## 续档至 100% 与真结局

以 [completion.tsv](completion.tsv) 核算 131 个独立收集或升级条目。面具碎片每 4 个算 1 点、丝轴碎片每 2 个算 1 点，均只计成组后的整数。其余每行 1 点。表中的场景是获取、领奖或制作点，商人可能迁移，部分条件在其他区域完成。工具是否装备与该点无关。钢魂在 Crawl_01 取得 Shell Satchel，同位置普通档为 Dead Bug's Purse。不要把两种都算入。Curveclaw 交出后记得取升级版补回原点，Silkshot 任一版本合计 1 点。

|路线|计入与取舍|
|---|---|
|原版含真结局|第二幕 93 点，第三幕补 7 点。缺任何原版点要靠 DLC 补位|
|推荐混合线|取 routeMix 为 1 的行，原版拿 98 点，略过全 30 跳蚤的 Egg of Flealia 和跳蚤节苍白油对应的最后一次磨针。另拿海湾 Trextant、Salt Satchel，合计 100 点。保留三幕真结局|
|第二幕直接 100|93 点加海湾全部 7 点可结算钢魂 100% 和 30 小时 100%。要钓鱼、打海湾隐藏首领及完成船长线，未完成三幕真结局，不建议与真结局目标捆绑时走|
|纯原版全收集|用表中 game 不等于 DLC 的所有行。第三幕前集齐 30 只跳蚤、旅团在苍白湖、拿蛋，再于三幕完成跳蚤节拿油。避免海上航线|

收集按区域成批进行，以下为建议预算。不要把心愿墙的任务分数和完成度百分比相加。

1. **第一次结算后到约 9 小时。** 从摇篮返回。去罪石牢狱、费耶山拿二段跳 Peak_08b，补沿途面具、丝轴、首位罪人。回圣堡交商人、白愈厅、机心、细针、斗篷、盟地捐赠和 Sherma 线，带走丝心。大门、圣堡工场及书库缺口一起补。提前接受狩猎、采集和图鉴任务。每区买沙克拉所售地图，优先解救遇到的跳蚤。
2. **约 9–15 小时。** 回钟心镇做重建、满屋对话、磨针。绕骸底镇、猎者小径、深坞、远野、灰沼、壳木林、沙噬虫道、织巢、火灵竹，拿旧区域工具、技能、纹章和碎片。用记忆盒开放 32 个原生纹章槽位后到 Weave_10 绑定 Eva。真实槽位计数含自带技能和开放的工具槽，不能按已捡盒子数推断。进第三幕前买齐骸底镇、远野商人所需物品，完成诅咒治疗，恢复正常装备。
3. **约 15–20 小时。** 罪途、迷瘴、腐汁泽、忆廊、腐殖渠、蚀阶和卡拉卡沙丘补漏。完成沙克拉任务，访问苍白湖，旅团迁至乐园。混合线可从 Aqueduct_05 右端破墙 → Bay_05 → Bay_02 → Bay_01 海湾，买 Trextant，接 Retrieve Squib Jigs，按 [海湾四钓具位置](https://hollowknight.wiki/w/Retrieve_Squib_Jigs) 取回四个，交回心愿墙领 Salt Satchel。这里用原生航海交通。如果连航船也不走，选纯原版。优先确保进入三幕前有 94 点左右，普通原版计划为 93 点，混合线为 94 点。
4. **约 20–26 小时。** 完成丝与魂并正常进入第三幕。拿纵丝飞升、制作 Farsight，补 Dark Hearts、萨满纹章、Pale Nails、Pin Badge。原版线另补最后一次强化针。完成三心与赤红记忆领 Everbloom。混合线的 6 个三幕点和二幕 94 点合计 100 点。
5. **保留最后约 4 小时。** 以实际完成度为准。确认至少 100%，时间留余量，再用修复后潜钟下潜。持 Everbloom 在 Abyss_05 虚空湖进入 Last_Dive，到 Abyss_Cocoon 击败失心蕾丝并完成收尾交互，看到结算。第一次只达普通结局的旧结算不会自动追认后来补齐的百分比。

### 丝与魂门槛

[本机任务表](soul-snare.tsv) 包含全部 47 个候选项，required=1 的 10 项必须完成，全部为 0 分。其余任务中单独凑足 **17 分**。suggested17 列 1–17 是建议的一组，接单顺序可调。其他可选 1 分任务可等值替换，快递首次每单 0.5 分。钢魂没有 Queen's Egg 快递。静态原始点数池 33.5，含条件互斥或模式限定项目，不能理解成每档都能拿满。

|所在区域|实际要求|
|---|---|
|骸底镇|修镇 200、修桥 300|
|远野、灰沼|裁缝任务与黑寡妇后的 Crawbug Clearing。到中途之家与 Creige 当面交谈再刷材料|
|钟心镇|恢复 250、荣光 400。再做 Silver Bells、My Missing Courier、My Missing Brother、Savage Beastfly 中的两项，找 Pavo 领钥匙并完成满屋对话|
|圣歌盟地|首捐 300。另完成当地至少 3 愿后续捐 500。早见 Sherma、访问白愈厅，再接 Balm for the Wounded，去 Ward_09 清连战|
|腐汁泽|买齐沙克拉售图、拿二段跳，再满足至少两曲或打败 Groal。钟心镇接 Trail's End，到 Shadow_24 合奏|
|附加条件|实际迁到跳蚤乐园、二段跳、已击败摇篮蕾丝、Pavo 满屋对话。六笔必做捐款合计 1950 念珠，未包含商店、地图、磨针和其他支出|

[30 个跳蚤点](fleas.tsv) 的编号只用于查找。实际救援顺序可调。5 只在 Bone_10 推进到灰沼，累计 12 只且已击败末代裁决者后在 Greymoor_08 推进至蚀阶，累计 22 只并访问苍白湖后在 Coral_Judge_Arena 推进至 Aqueduct_05。每阶段找团长领齐奖励，核对实际迁移。旅团可以自己移动，不要求角色搭车。全 30 只包含 Kratt、Vog 和 Huge Flea。钢魂不必为了真结局单独追到 30。

### 进入第三幕与真结局

[act3.tsv](act3.tsv) 为 19 组局部路线，各段内部连续，段间跨区按已开门行走。各段起点必须先自行抵达，不能把整表当作一条连续通道。

- **T1–T4** 接丝与魂，骸底镇 Chapel Maid、钟心镇地下 Bell Hermit、腐汁泽 Groal 后遗体、阿特拉织巢 Weave_14 隐藏工坊合计四物，交给圣歌盟地看护者。目标切换后重打苍白之母，末尾选弹琴，进入缚魂结局。正常继续同档进第三幕。先确保要补的二幕事项处理完。
- **T5–T10** 三幕开始强制切猎人系并卸工具。先安全通过残破机枢连战，再到盟地椅子重装。T6 是恢复钟道的可选首领。去旧教堂内殿找蜗牛萨满接深渊目标，深坞找 Ballow 两次拿钥匙后坐潜钟。首次穿越虚空湖进织巢，拿纵丝飞升和 Farsight，在逃脱段后回内殿学深渊挽歌。
- **T11–T15** 回摇篮废墟吸收断臂补丝技。四颗古心任选三颗。速度优先可选花粉、壳王、猎人。钢魂若不熟悉赛斯，改选绿王子、壳王、猎人。绿王子须在 Dust_02 以简易钥匙救出，第三幕在机枢舞者房西侧谈过，再从灰沼鸦湖向东进翠庭，在他身旁演奏。记忆中点亮至少 12 个球才进宫。深渊挽歌记忆内战败通常保档，记忆外的赶路、赛斯和失心蕾丝按致命处理。三颗古心交回内殿，完成赤红记忆。
- **T16、T9、T17** 原生界面复核 100% 后，乘修复潜钟，重复 T9 到虚空湖，触发最后下潜。

## 本机核验与边界

- 本机安装基线为 Steam 版 1.1.33502，StreamingAssets/BuildMetadata.json 的 revision 为 33502。Assembly-CSharp.dll 的 SHA256 为 38B721584AC2B205BF0771A55DEF07F93C1E6270E1CC2927EAB078DE803A2139。
- GameManager.CheckCompletionAchievements 的条件为钢魂模式大于 Off 发 STEEL_SOUL，叠加 completionPercentage >= 100 发 STEEL_SOUL_FULL，playTime <= 18000 发 SPEEDRUN_1，完成度 >= 100 且 playTime <= 108000 发 SPEED_COMPLETION。没有指定必须哪一个结局。end_game_completion.bundle 的 Award Achievements / Award 两份状态机对象 706 和 710 均经过 Pause → Done 调用该检查。普通结局 A 与三幕结局 E 最适合作为两次明确结算，勿假设进入三幕本身等同结算。
- GameManager.IncreaseGameTimer 在 PLAYING、ENTERING_LEVEL、EXITING_LEVEL 且未开背包时，累加小于 1 秒的 Time.unscaledDeltaTime。暂停和完整背包可查路线，不能以修改时间流速替代计时。当前运行进度看 GameManager.PlayTime，结算条件读 playerData.playTime。有存档同步时差，不要踩秒。
- PlayerData.CountGameCompletion 与 ToolItemManager.GetCount 以已解锁、非隐藏、计入统计的原生工具按 CountKey 去重，另计非隐藏的基础纹章已解锁数减 1、海员纹章升级、针与工具升级、丝心、六项能力和绑定 Eva、完整面具和丝轴、Everbloom。漂浮及二段跳本身不直接加点。自定义纹章若进原生计数列表可能影响显示，仍按 100 个原生点验收。
- QuestCompleteTotalGroup.IsFulfilled 先检查附加条件，再查每个必需项，再看 CurrentValueCount >= target。本机 questsystem/completetotalgroups.bundle 的 Soul Snare 对象 -4721241204123855531 被 Soul Snare Pre 引用。额外四项是 CaravanTroupeLocation=3、hasDoubleJump、defeatedLaceTower、BelltownGreeterHouseFullDlg。本版 10 项必需、30 项 1 分、7 项 0.5 分，按本机结果处理与社区页面总分的差异。
- [gates.tsv](gates.tsv) 来自 662 个本机场景的 TransitionPoint。1609 条能匹配目标和入口名，45 条为动态目标，108 条仅用于进入，另有 3 条目标名、3 条入口名没有直接匹配。静态匹配不能证明门在初访开启，不能直接按最少边数导航。x、y 为基于父级链变换的近似对象中心，非落脚点。initial 或 activeSelfAndParents 仅反映序列化预设，运行时常由状态机切换。variable 表原生剧情、记忆或演奏触发。
- [markers.tsv](markers.tsv) 为精选地标，[pickups.tsv](pickups.tsv) 是拾取组件的道具指针，[actors.tsv](actors.tsv) 只代表对象引用某资源，不能据此认定每个被引用道具都能在该处获得。front、rest 是场景分片原始索引。ap 系列为社区地图的本地研究索引（[MIT 授权](AP-LICENSE.md)），含旧版本名称和技术跳法，不作为当前解锁状态依据。
- [steps.tsv](steps.tsv) 含两条首通分支及选拿苍白油的插段，不连续照抄整张表。与 act3.tsv 合计 288 行，其中 272 行经过出口目标与目标房入口名称核验，14 行剧情触发，2 行动态路段。选定首通路线请用上面的两份 route 文件。没有做实时按键、通行时间、平台成就回执或 Mod 运行验证。

## 资料

首通流程及机关可交叉查看 [中文迷瘴线实跑](https://www.gamersky.com/handbook/202509/2013642.shtml)、[详细分段与四柱击打数](https://steamcommunity.com/sharedfiles/filedetails/?id=3577460696)、[五钟速通分段](https://www.youtube.com/watch?v=7YhUO7e4xRo)、[大门天平说明](https://hollowknight.wiki/w/Grand_Gate)、[迷瘴金蛾机制](https://www.pcgamer.com/games/action/silksong-mist-map/) 和 [壳木林爬墙技能](https://hollowknight.wiki/w/Cling_Grip)。仅采用正常可操作路线，未使用练习存档、回档、强退或外部传送。

完成度及三幕前置参考 [完成度明细](https://hollowknight.wiki/w/Completion_%28Silksong%29)、[钢魂机制](https://hollowknight.wiki/w/Steel_Soul_Mode_%28Silksong%29)、[丝与魂](https://hollowknight.wiki/w/Silk_and_Soul)、[跳蚤](https://hollowknight.wiki/w/Fleas)、[Eva 与槽位](https://hollowknight.wiki/w/Sylphsong)、[钟屋钥匙](https://hollowknight.wiki/w/Bellhome_Key)、[沙克拉前置](https://hollowknight.wiki/w/Trail%27s_End)、[盟地捐赠](https://hollowknight.wiki/w/Strengthening_Songclave) 和 [白愈厅救援](https://hollowknight.wiki/w/Balm_for_the_Wounded)。

真结局及海湾参考 [Ballow 与潜钟](https://hollowknight.wiki/w/Ballow)、[赤红记忆](https://hollowknight.wiki/w/Red_Memory)、[绿王子](https://hollowknight.wiki/w/Green_Prince)、[Everbloom](https://hollowknight.wiki/w/Everbloom)、[海湾七点](https://games.gg/hollow-knight-silksong/guides/silksong-sea-of-sorrow-100-completion-checklist-and-achievements/) 和 [公开区域依赖数据](https://github.com/Batatvideogames/silksong-archipelago-randomizer/blob/main/APWorld/silksong/map_logic.json)。后者仅交叉核对地图区域及拾取关联，未安装或执行随机化模组。
