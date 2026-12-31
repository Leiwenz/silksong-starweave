"""Manually reviewed Act 3 routes by ordinal in journal-before.json."""
# Format: Snapshot number, display name, recommended rooms in order, action, reference page(s) on hollowknight.wiki.
raw="""1|大型苔藓蠕虫|Arborium_09|从 Arborium_01 左下口进，沿底层走，先打靠右的那只。|
2|硬骨跳跃者|Bone_East_24 Bone_East_18 Bone_East_03|和硬骨长者同刷，先打 x≈86、96 的小只。|
3|硬骨长者|Bone_East_24 Bone_East_18|东北高地，灵丝升腾可达。分别找 x≈90、172 两只，出房再进即可重置。|Hardbone_Elder
4|卷球幼兽|Weave_03 Arborium_03 Tut_01b|Weave_03 三只沿平台绕圈。回来路上补 Arborium_03 底部两只。第三幕 Tut_01b 仅保留一处黑丝世界预设。|Mawling
5|角枪朝圣者|Bone_East_14b Crawl_06 Bonegrave|和壮硕朝圣者同去 Bone_East_14b 右下角。另可在 Bonegrave 反复换图找随机组。|
6|壮硕朝圣者|Bone_East_14b Bone_East_14|取右下 x≈252 一只，旁边就是角枪。|
7|残翼朝圣者|Crawl_02 Shellwood_04c Bone_East_14|先走 Crawl_02 竖井，和有翼朝圣钟卫同刷。|
8|年迈朝圣者|Bonegrave Coral_33|第三幕教堂左侧两组可能刷出，每次只会选中一组。离开再进，未刷时坐椅再试。失心加蒙德事件前也可去 Coral_33。|Elder_Pilgrim
9|有翼朝圣钟卫|Crawl_02 Coral_12 Shellwood_04c|Crawl_02 竖井上段 y≈91、113，或在 Coral_12 与攀山朝圣者一起打。|
10|攀山朝圣者|Coral_12 Coral_03 Coral_02|先清 Coral_12 的中部平台，再去 Coral_03 高处。第三幕 Coral_02 取黑丝世界那只。|
11|引路朝圣者|Greymoor_12 Greymoor_13 Bonegrave|Greymoor_12 右端固定一只，附近 Greymoor_13 取黑丝世界那只。|
12|念珠朝圣者|Shadow_23 Bonegrave|三处都只出现一次。击败伟大的格洛 后从 Shadow_02 右侧 (70.5,73) 进旧营地，若从海湾破墙进，先休息再回。另一处在第三幕 Bonegrave 教堂右。Shellgrave 仅前两幕。|Covetous_Pilgrim
13|成年熔岩蛞蝓|Dock_11|找 x≈90 的熔岩竖井，y≈14、30、50 有非任务个体。|
14|燧焰飞工|Dock_03 Dock_03c Dock_02|Dock_03 上层 y≈86 有两只，顺路杀筛工和深潜者。|
15|烟岩筛工|Dock_03 Dock_02|先杀 Dock_03 上层的一只，再去 Dock_02 中层 x≈87 处。|
16|深潜者|Dock_03 Dock_02b|Dock_03 的 y≈100 处，或 Dock_02b 的 y≈80 处，各一只。|
17|螨母|Greymoor_16|从 Bellway_04 到西南房，低、中、高三处各一只，先折返换房试刷新。|Mitemother
18|裁丝疯匠|Greymoor_06 Greymoor_07 Greymoor_04|先清 Greymoor_06 左侧 y≈50、71 两只。第三幕 Greymoor_07 常规点在 y≈93。|
19|残丝耙工|Greymoor_10 Greymoor_05|先取 Greymoor_10 的常规个体。Greymoor_05 有两只受剧情状态影响。|
20|高鸦虫|Greymoor_15b Greymoor_02|鸦虫湖沿 x≈163 的竖线和右侧平台找三只。普通高鸦虫要单独击杀。|
21|矮鸦虫|Greymoor_15b Greymoor_02|西北和东南各一只，与普通高鸦虫同房。|
22|鸦虫陪审员|Room_CrowCourt_02 Greymoor_15 Greymoor_15b|击败鸦虫教父联动补全，不用重复刷小陪审员。|Crawfather
23|高鸦虫陪审员|Room_CrowCourt_02|随鸦虫教父前置波次出现，击败教父补全。|Crawfather
24|矮鸦虫陪审员|Room_CrowCourt_02|随鸦虫教父前置波次出现，击败教父补全。|Crawfather
25|鸦虫教父|Room_CrowCourt_02|先扳鸦虫湖屋内机关，完成第三幕初始目标。拿到鸦虫传唤令后在 Room_CrowCourt 右下交令，下去清五波和教父。|Craw_Summons Crawfather
26|淤秽蛆|Bay_04 Shadow_13 Dust_05|优先 Bay_04 左半两片强制带蛆的水。站岸上向翻腾绿水投爆燃囊，命中配置为每次 15～25，核对日志至 80。电枢球也有效，清水无效。|Muckmaggot
27|沼蛆|Shadow_13|由 Shadow_11 右门进，在水边引出跃水的沼蛆，用蓄力针或丝技迎击。记录的是生成器，击杀后仍要避开掉落的嘴。|Slubberlug
28|蟑螂监管者|Dust_05 Dust_06|Dust_05 左侧 x≈49、中右 x≈226 各一只，路过选近处。|
29|碎裂者|Shellwood_15 Shellwood_02|Shellwood_15 横向清两只，Shellwood_02 顺便清尖角。|
30|尖角碎裂者|Shellwood_02 Shellwood_20|Shellwood_02 中低层一只，Shellwood_20 还有一只，避开已结束的战斗波次。|
31|幻形花虻|Shellwood_03 Shellwood_14 Arborium_03|Shellwood_03 中高层沿路打六只，同时补爆粉葵。|
32|爆粉葵|Shellwood_03 Arborium_03|Shellwood_03 右侧 y≈49、59、81、95 四处，打三只即可。|
33|假面丽花|Shellwood_11 Shellwood_10 Shellwood_01b|Shellwood_11 沿底层往返，中央两只在上方平台。|
34|有翼绒甲虫|Belltown_04 Belltown_basement_03|沿 Belltown_04 的 x≈46 竖向找三只。|
35|碎甲突袭者|Coral_38 Greymoor_17 Bone_06 Bone_14 Bone_East_03|看起来像甲壳碎片矿。敲醒后再击杀，普通矿不会增加日志。|Shardillard
36|沙噬虫|Coral_35 Coral_02 Coral_23|对会钻出虫的流沙用爆燃囊或机轮刃。针击和丝技无效，原地再生，同一处能重复刷。|Sandcarver
37|蠕行幼虫|Coral_36|Coral_35 右上暗道进房，底层 x≈26～43。弹织忆弦针约一格丝，等数只露头立刻放丝之矛。也可从上层洞口投爆燃囊。|Squirrm
38|裁决者|Coral_12 Coral_32 Coral_02|优先固定个体。第三幕别按旧图数，把普通世界的三个预设排除。|
39|珊瑚绒甲虫|Coral_41 Coral_24 Coral_23|Coral_41 同房有四处，缺三只。|
40|掷面虫|Coral_03 Coral_12 Coral_11 Coral_32|从 Coral_03 的 y≈51、68 向上，到黑丝世界 y≈106 处，顺路补攀山朝圣者。|
41|刺螺虫|Coral_35b Coral_26 Coral_44|从 Coral_35 正上方去 Coral_35b，沿左侧竖向打三只。|
42|边陲守望者|Coral_39|第三幕用灵丝升腾到 Coral_23 左上入口。对静止的守望者弹织忆弦针，再击败。|Watcher_at_the_Edge
43|帷虫之主|Library_09 Arborium_11|第三幕进入 Library_09 上方开阔处引出虫群，缺一只。若没见到，出房重进重触发。|Drapelord
44|巨型帷螨|Library_06 Hang_09 Hang_10 Ward_06 Hang_06_bank|先在 Library_06 补诵经使时顺带打一只，再到 Hang_09、Hang_10 各打一只。|
45|圣厂工虫|Under_02 Under_11 Under_12 Under_06|Under_02 沿中间竖向清两只，接着到 Under_11 或 Under_12。|
46|圣厂擦地工|Under_04 Under_11 Under_03b Under_07c Under_13 Under_19|Under_04 与清扫工、戳刺工同房，Under_11 与工虫同房，沿途回椅重复。|
47|圣厂清扫工|Under_04 Under_05 Under_07 Under_19|Under_04 上层清一只，往右进 Under_05 中段再清一只。|
48|圣厂戳刺工|Under_04 Under_02 Under_05|Under_04 右侧出口前一只，另有 Under_02 竖井三只。|
49|圣厂投掷工|Under_02 Under_05 Under_12 Library_11b|Under_02 低处和顶端各有一只。Under_05 中段及其右侧的 Under_12 可接着补。|
50|圣咏钟卫|Song_11 Song_02 Song_04 Song_15|Song_11 上段有一只，下段是圣咏长老。Song_02、04 取黑丝世界个体。|
51|圣咏长老|Song_11 Song_02 Song_12|Song_11 左侧 y≈66，或在 Song_02、12 找黑丝世界个体。|
52|圣咏大臣|Hang_13 Hang_03_top Hang_03 Hang_08|Hang_13 中上两只，和指挥一起收。Hang_03_top 高处另有两只。|
53|圣咏指挥|Hang_13 Hang_02|Hang_13 下层 x≈43。Hang_02 只有相关骑士离场时才出现。|
54|殡葬师|Ward_03|沿 y≈16 从左至右有三只，坐椅回补最后一只。|
55|机枢巡游者|Cog_08 Cog_04|Cog_08 左侧和上层三只，Cog_04 两只。顺带清棘球、守卫。|
56|机枢工蜂|Song_27 Cog_06|Song_27 右侧三只。第三幕避开只属普通世界的 Cog_07 个体。|
57|机枢棘球|Cog_08 Cog_05|Cog_08 下层两处、中上两处。Cog_05 右下角另有两处非波次个体。|
58|机枢咏者|Cog_04 Cog_08 Cog_09|Cog_04 下层和中段有三只，Cog_08 底部一只。|
59|机枢清道夫|Cog_08 Cog_04|Cog_08 中段和底部各一只，Cog_04 取黑丝世界一只。|
60|机枢守卫|Cog_08 Cog_06|Cog_08 中部一只，Cog_06 和工蜂同房一只。|
61|书库之子|Library_01 Library_04 Library_06|Library_01 回访组与 Library_04 最集中。第三幕自动放出，留意墙壁和天花板。|Vaultborn
62|执灯者|Library_04|第三幕清底部 x≈11 和黑丝世界 y≈102 处，离开后检查刷新，必要时回长椅。|
63|诵经使|Library_01 Library_06|Library_01 左下和中下两只，Library_06 左侧再补。|
64|悔罪者|Slab_15 Slab_14 Slab_05|Slab_15 底部两只，顺便清中间的弱小悔罪者。|
65|弱小悔罪者|Slab_14 Slab_15|两房均在低处，Slab_14 右侧一只默认隐藏。|
66|仆从博兰|Peak_04d Peak_02|先去 Peak_04d 右下，若从下方攀山，也可找 Peak_02 近顶个体。|
67|库特勒|Bay_Island_Twins Bay_Mansion Bay_03 Bay_04 Bay_Raft|先靠近墙壁和水面引出。双子岛高处两只，低处有互斥场景组。返程可在庄园、木筏或海湾通道补。|Kuttler
68|肥胖格罗尔|Bay_Island_Twins Bay_Island_Clam Bay_Island_Test Bay_Mansion Bay_Fort_06 Bay_Island_Pillars|双子岛、蛤咬湾、尖滩礁、庄园、堡垒和大石柱群登高顺手击杀。|
69|贪食者阿伯沙姆|Bay_Island_Pillars|击退湾内船长后接狩猎祈愿，找咸壳酒馆格莉，屋顶击退巨鸟再回话。只有大石柱群顶部终战计入。|Abersham_the_Insatiable_(Wish) The_Salty_Shell
70|鼓风蚌|Bay_Island_Clam|等张口从上方下劈，或投爆燃囊让它吞下。同点约五秒重生。|Gust_Clam
71|蚌兽|Bay_Island_Clam Bay_Cave_05|蛤咬湾下段右侧三只，高处两只。溺亡海渊另两只。|
72|跃水飞鳞|Bay_01 Bay_Open_Sea|解救船虫后从湾内摊位开始海面小游戏，累计打落 40 只。大飞鳞要两击，得分与击杀数分开。|Brig_Key Boatbug Flinnskipper
73|钩隐士|Bay_Island_Test Bay_Raft|尖滩礁沿地面从左到右五只，捕捞者木筏任务有三只。|
74|叉隐士|Bay_Island_Test Bay_Raft|尖滩礁地面 x≈372、515 两只，来回核对刷新。木筏任务另两只。|
75|翼隐士|Bay_Island_Test Bay_Raft|尖滩礁 x≈403 的高处和 x≈483 的低空，木筏任务另三只。|
76|钩索劫掠者|Bay_Fort_05 Bay_Armada|随流程打，蓝血船长终战联动补全。|
77|桅蝇劫掠者|Bay_Fort_04 Bay_Fort_05 Bay_Armada|随流程打，蓝血船长终战联动补全。|
78|火炮劫掠者|Bay_Fort_03 Bay_Armada|随流程打，蓝血船长终战联动补全。|
79|投掷劫掠者|Bay_Fort_03 Bay_Armada Bay_Ship_08|随流程打，蓝血船长终战联动补全。|
80|钳爪劫掠者|Bay_Fort_09 Bay_Ship_06 Bay_Armada|随流程打，蓝血船长终战联动补全。|
81|班头劫掠者|Bay_Fort_08 Bay_Armada|随流程打，蓝血船长终战联动补全。|
82|蓝血船长|Bay_Treasure_Island|纺络湾首战后找米戈。击败恐怖之爪交磁石，再去孵育崖，穿过舰队、无畏号并击败船长，完成战后对话和缚丝。|Captain_Blueblood Sea_of_Sorrow_(Wish)
83|绿藻斯奎布|Bay_Cave_04 Bay_Cave_05 Bay_Cave_01 Bay_Cave_06 Bay_Cave_03 Bay_Cave_08 Bay_Cave_07 Bay_Cave_11|靠近海藻和地面引出。04、05 各两只，01、03、06、07、08、11 各一只。09 有默认隐藏个体，不计入这十处。|Greensquib
84|劳拉|Bay_Cave_02 Bay_Cave_06 Bay_Cave_05 Bay_Cave_09 Bay_Cave_04 Bay_Cave_11|引小水母排队撞墙自爆也计数。02、06 的场景预设分别 14、11，另可在恐怖之爪战补。|Laola Dreadclaw
85|劳穆|Bay_Cave_06 Bay_Cave_12 Bay_Cave_02|普通织针无效，用丝技或爆燃囊，击杀后立即离开盐爆范围。06 或 12 单房各有四只。|Laomuu
86|恐怖之爪|Bay_Cave_11|接悲恸之海并找米戈。沿磁石踪迹到 11，长椅右上调查遗体，清两波再打首领。|Dreadclaw Sea_of_Sorrow_(Wish)
87|生命飞籽|Bay_Island Bay_Island_Basement Bay_Island_Basement_03 Crawl_09 Crawl_03 Bonegrave|先敲开蓝色生质茧，再追击飞出的虫。所列为茧的位置，地下实验室坍塌后优先地面和感染区。|Winged_Lifeseed Gamorga
88|生质幼虫|Crawl_09 Crawl_03 Crawl_05 Crawl_07|仅感染状态，Crawl_09 四只与生质茧同房。普通幼虫不计。|
89|爬行啄虫|Bay_Island Bay_Island_Basement|加莫加岛地面八只，优先绕岛清。坍塌前地下另有两只。|Gamorga
90|潜行啄虫|Bay_Island Bay_Island_Basement|岛地面三只，往返补足六。地下预设仅坍塌前。|Gamorga
91|生质异化的库特勒|Bay_Island|岛地面五只，右下两只，沿上半岛再找三只，往返补足。普通库特勒不计。|Gamorga Plasmified_Kuttler
92|生质拉克斯|Bay_Island_Basement_boss|岛上三阀全开，到山顶实验室拿钥匙，回底部下潜，调查下层石碑触发战斗。攻击头与上身。|Gamorga Plasmalax
93|生质迪娅|Bay_Cave_10|捕获并向庄园管家交售 36 种不同水生虫后拿卧房钥匙，进庄园主卧取蓝血饵。到海渊最深池投线触发，再击败首领。|Bedchamber_Key Lifeblood_Lure Plasmidia
94|阴影爬虫|Abyss_05 Abyss_02 Abyss_03|Abyss_05 两只，与阴影冲锋者同房。|
95|阴影冲锋者|Abyss_05 Abyss_04 Abyss_06|Abyss_05 中右上，路过 04 或 06 也各有一只。|
96|加尔皮德|Cradle_Destroyed_Challenge_01|守下段虫群通道，近身触发后站边角逐只打。用重伤害一次可记四只，缺八只。记录的是通道触发节点。|Garpid
97|伊莫巴|Cradle_Destroyed_Challenge_01|上段 y≈362～447 的浮空虫，从侧面或下方击杀四只，背甲抗下劈。|Imoba
98|沙行虫|Abandoned_town|地表小虫靠近就钻沙，快速击杀，拉开距离返回可重刷。两端都有，右端四只很集中。|Skrill"""
rows={}
for line in raw.splitlines():
    i,label,rooms,action,links=line.split('|')
    rows[int(i)]=(label,rooms.split(),action,links.split())
assert set(rows)==set(range(1,99))
