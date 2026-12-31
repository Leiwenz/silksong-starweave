"""1.1.33502 五钟首通。序号指正在处理的房间，以 route-bells.tsv 为准。"""

BELL = {18: ("bellShrineBoneForest", "髓骨洞窟"),
        34: ("bellShrineWilds", "深坞"),
        58: ("bellShrineGreymoor", "灰沼"),
        86: ("bellShrineBellhart", "钟心镇"),
        99: ("bellShrineShellwood", "壳木林")}
SONGS = {151: ("HasMelodyLibrarian", "管理员"),
         160: ("HasMelodyArchitect", "建筑师"),
         175: ("HasMelodyConductor", "指挥家")}
ROOM_FIELDS = ("hasDash", "hasWalljump", "hasBrolly", "hasHarpoonDash", "hasDoubleJump", "hasNeedolin")
# read= 对 PlayerData 的 public 字段进行忽略大小写的子串查找。枚举由 Json.NET 输出。
FIELDS = (
    "defeatedMossMother", "churchKeeperIntro", "hasSilkSpecial", "defeatedBellBeast", "silkRegenMax",
    "bellShrine", "hasDash", "defeatedLace1", "hasBrolly", "CollectedCommonSpine", "defeatedSongGolem",
    "hitCrowCourtSwitch", "defeatedCrowCourt", "greymoor_04_battleCompleted", "CaravanTroupeLocation",
    "defeatedVampireGnatBoss", "defeatedSplinterQueen", "hasWalljump", "spinnerDefeated", "hasNeedolin",
    "nailUpgrades", "defeatedLastJudge", "SeenLastJudgeGateOpen", "song_27_opened", "collectedWardKey",
    "defeatedCogworkDancers", "opened_cog_06_door", "completedLibraryEntryBattle", "libraryRoofShortcut",
    "defeatedTrobbio", "hasHarpoonDash", "GivenLibrarianRelic", "HasMelody", "hang04Battle",
    "UnlockedMelodyLift", "defeatedLaceTower", "soulSnareReady", "blackThreadWorld", "hasDoubleJump"
)
REQUEST = "room bag read=" + ",".join(FIELDS)

# 编号、目标区段、该段结束时建议累计秒数。只作出行预算，不能代替游戏判定。
PHASES = (
    (18, "丝之矛与首钟", 1200), (34, "深坞与疾风步", 2700), (49, "裁缝与风井", 3600),
    (58, "鸦巢与灰沼钟", 4200), (67, "灰沼双塔", 4700), (82, "壳木林与蛛攀术", 5500),
    (90, "黑寡妇与磨针", 6000), (107, "五钟与末代裁决者", 7800), (124, "天平与机枢舞者", 9000),
    (136, "低语书库与舞台", 10200), (144, "熔炉与飞针索", 11400), (153, "管理员旋律", 12300),
    (161, "建筑师旋律", 13500), (178, "高庭与指挥家旋律", 15000), (184, "摇篮与结算", 17100)
)

# 有明确完成位的战斗。坐标来自 room.foes 的当前中心，不能拿预制体初始出生点当落点。
BATTLES = {
    6: ("defeatedMossMother", "苔藓之母", "Mossbone Mother", "先向左进战场。冲撞后从侧面反击，落石时不贪连段。"),
    17: ("defeatedBellBeast", "钟兽", "Bone Beast", "朝封印用丝之矛，躲开地面突进后还击。战后取丝心再向右。"),
    33: ("defeatedLace1", "蕾丝一战", "Lace Boss1", "开约 (72.91,17.07) 的侧杆。在刺击落空后反击，格挡架势时停手。"),
    46: ("defeatedSongGolem", "第四圣咏团", "SG_head", "保留上升气流，平台破碎后开伞升起，打落两侧爆石。"),
    54: ("defeatedCrowCourt", "鸦巢连战", "Crowman", "先清近身敌人，结束后上到杆处释放气球。"),
    62: ("greymoor_04_battleCompleted", "灰沼东塔封门战", "Farmer Centipede", "清场后等左下门开。"),
    66: ("defeatedVampireGnatBoss", "荒沼翼主", "Vampire Gnat", "留出横向空间躲俯冲，确认旅团尚未占据场地。"),
    79: ("defeatedSplinterQueen", "碎裂者修女", "Splinter Queen", "避开连续下刺，先清小怪再贴近，结束后从左口离开。"),
    86: ("spinnerDefeated", "黑寡妇", "Spinner Boss", "从上层往下进场，先处理悬钟。战后学织忆弦针并检查镇钟。"),
    107: ("defeatedLastJudge", "末代裁决者", "Last Judge", "确认五钟再靠近门。避开持续火焰，倒地后远离最终爆炸。"),
    124: ("defeatedCogworkDancers", "机枢舞者", "Dancer A|Dancer B", "等两人交叉完成再输出。场地打开后从底口进下半区。"),
    128: ("completedLibraryEntryBattle", "书库入口连战", "Scholar", "走下层，清场后再向右。"),
    136: ("defeatedTrobbio", "特罗比奥", "Trobbio", "从上方绕到舞台，先开闸。避开连续爆炸，胜后乘右侧电梯。"),
    174: ("hang04Battle", "高庭连战", "Song Heavy Sentry|Song Administrator", "保持能退的一侧，优先清飞行敌人，末轮别被两名重卫夹住。"),
    180: ("defeatedLaceTower", "蕾丝二战", "Lace Boss2", "在反击架势时收招，远距离骗刺击。收丝心后再过右门。")
}
# 一些房内开关没有逐项公开的 PlayerData 位，给可直接观察的动作和位置，不伪造完成标记。
NOTES = {
    1: ("跳台", "左行，第一段台沿接近 x23.5 和 x15.5 时起跳，目标为最下层左门。"),
    2: ("跳台", "从下右入口向左绕水池，再由上右出口折返。首幕条件台可能在 (52.2,14.54) 附近。"),
    3: ("跳台", "在中层往右，约 x46.68 起跳跨到 x53.33。勿落回起点层。"),
    4: ("跳台", "中层靠右爬高再左返。若到 x123.5、y38.55 的低顶段，短跳至 x129.5，避开顶刺。"),
    5: ("跳台", "上层向左，缺口约从 x51.51 到 x44.50，再向左上。"),
    8: ("战斗与开闸", "先过封门战，打开约 (87.58,12.57) 的 Bone Lever，再出右下口。"),
    10: ("机关", "先上右侧断链，借落下的台阶回左上。右侧直通道的压力板在对面。"),
    12: ("机关", "靠悬台向左绕上方，检查 (157.73,4.98)、(118.19,24.25) 一带的杆。"),
    19: ("机关", "从钟殿侧回到上层，先开 (45.56,91.01) 附近侧杆再向右。"),
    26: ("机关与跳台", "上层近路需从冲刺像侧打开。先看 (42.02,24.81)、(5.41,55.8) 一带的悬台杆。"),
    28: ("机关", "低处左绕，先炸开通道的堵石。"),
    30: ("机关", "绑定后向左，先看 (6.54,13.16) 一带捷径杆。更高的跳蚤杆可略过。"),
    40: ("任务", "在 (27.63,8.37) 与裁缝谈到接下 Flexile Spines，再返回右侧取刺。"),
    47: ("气流", "用漂浮斗篷逐段上升。约 y133 击开堵风爆石，顶部栅栏从另一侧开，先转右上。"),
    49: ("气流与机关", "依次确认下杆 (12.42,2.95) 与中杆 (18.84,81.01)。开伞沿风柱上升至顶部。"),
    55: ("跳台", "借已释放气球向左上绕行，不必去顶层拿技能。"),
    56: ("机关", "在 (71.06,67.32) 附近开高路杆，再向左。"),
    59: ("机关", "回西灰沼时检查 (117.24,17.05) 附近杆，向左下离开。"),
    65: ("机关", "落到底部前反开下层捷径，进入下一房后放开风道。"),
    71: ("战斗与机关", "先清东侧连战。电梯从上端开启，第一次先经左下口绕。"),
    72: ("机关", "下行后先向右打开回镇横门，第二次经过时可省高路。"),
    77: ("机关", "从上层开启电梯，再往右上水池。"),
    84: ("跳台", "从上层水池的右墙爬到钟心镇上区。"),
    89: ("商店", "磨针师 Plinney 在 (25.81,8.36) 附近，首次免费。5 小时主线可放弃额外购物。"),
    105: ("机关", "从中口回来开 (20.82,123.96) 的杆，爬到右侧最高出口。"),
    109: ("机关与跳台", "向上斩调整天平高度，爬到 y68 破开右墙。下层右口是故障电梯。"),
    110: ("机关", "打通天花板，留意 (21.96,33.86) 附近通风口杆。"),
    116: ("机关", "从另一侧解开 (4.15,10.37) 的捷径杆。"),
    118: ("机关与跳台", "此行走转轮上层右门 y229。下次才走 y190。"),
    122: ("可选拾取", "白钥匙约 (102.08,6.29)，供后续白愈厅使用。纯首通可略。"),
    125: ("机关", "先沿左井下落，再从右井回升。开中间捷径和右上通道，下一次不用再绕。"),
    126: ("机关", "从机枢侧开门，确认右端约 (87.29,30.42) 处可过。"),
    130: ("机关", "先看 (59.21,195.46) 的斜梯和顶部暗道，开通回盟地捷径。再下到 y97 右口。"),
    134: ("机关", "打 (10.15,88.13) 附近杆连通上下层，随后进舞台通路。首通不必折回镇升级。"),
    137: ("升降机", "乘舞台电梯往下，到 y91 先开左闸，别从上部钟道绕回。"),
    139: ("气流", "开西侧风道，乘气流往左上，不从底下错误通道进熔炉。"),
    143: ("战斗与机关", "学会飞针索后，用上层环钩穿过熔炉连战。确认 (128.14,47.25) 一带上门开启。"),
    146: ("升降机", "走升降机下方 y70 的右口。上层 y158 是另一条通道。"),
    152: ("机关", "从斜梯和顶部暗道返回圣歌盟地。若先前没开，现在从书库侧开。"),
    156: ("机关", "若右上门仍锁，从左下绕行至右上，开通后再进小门。"),
    158: ("机关", "钩动上层两处机关，确认左上天窗打开。"),
    166: ("机关", "到 y181 先开右侧通道杆，再用飞针索往左进高庭。"),
    172: ("机关与跳台", "沿下降机关逐个拉开三道钩爪闸。若有工艺金属，可绕 left2 制作 Cogfly。"),
    173: ("机关", "先打开约 (28.91,3.44) 的地板捷径。补给后再入左边高庭连战。"),
    181: ("跳台", "首次从左侧 y86 进，y129 高路须先从摇篮内侧解锁。"),
}
SHOPS = {
    7: "骸底镇商店、心愿墙均可暂缓。",
    12: "沙克拉的地图、羽毛笔和指南针可暂缓。",
    21: "工艺金属若顺路则取，留给高庭备用。",
    48: "Mort 的工具袋非必需，顺路再买。",
    61: "中途之家可补给，5 小时线略过采集。",
    68: "首次路过先去壳木林，磨针等打过黑寡妇。",
    88: "打完黑寡妇先领免费磨针，第二次升级才需要苍白油。",
    122: "首通无需捐款或做商人支线。",
    134: "要补第二次磨针才绕 Library_01 → Library_03 拿苍白油。",
    139: "第十二建筑师的工具可暂缓。",
    144: "有余钱和工艺金属才选齿轮工具。别为购物折回。",
    172: "左口 Hang_09 可用工艺金属制 Cogfly。"
}
# 仅确认完成后才可直接改走同房间更晚出口，避免跨房假定快捷门已开。
SKIPS = {
    13: (17, "spear"), 26: (32, "hasDash"), 39: (45, "hasBrolly"), 41: (45, "hasBrolly"),
    43: (45, "hasBrolly"), 50: (59, "bellShrineGreymoor"), 53: (55, "hitCrowCourtSwitch"),
    68: (88, "bellShrineBellhart"), 75: (82, "hasWalljump"), 80: (82, "hasWalljump"),
    88: (90, "sharpened"), 98: (100, "bellShrineShellwood"), 120: (122, "bellShrineEnclave"),
    155: (162, "HasMelodyArchitect"), 162: (179, "HasMelodyConductor"), 173: (177, "HasMelodyConductor"),
}
