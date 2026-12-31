from pathlib import Path
import json,collections
f=json.loads(Path("fishing.json").read_text())
grid=list(map(json.loads,Path('water.jsonl').read_text().splitlines()))
groups=f["groups"]; roster=f['roster']
data=collections.defaultdict(set)
for row in grid:
 if row['group'] not in groups or row['reject']:continue
 data[row['group']].add(row['s'])
from collections import Counter
names="""纺鳍 黏液虫 斯奎布幼虫 飞鳞 海洋克里格 盐海胆 丘贡 壳隐士 荚隐士 锥隐士 绯红格伦迪斯
生质异化的斯奎布幼虫 水啄虫 生质埃拉 索莎 莉德拉 劳玛 海凝胶 生质异化的凝胶 生质虫 巨型海凝胶 贵妇纱虫
苔蒲虫 潘德拉幼虫 恰斯克 髓丘虫 博恩 熔甲虫 宝甲虫 熔岩蛞蝓幼虫 斯库克林 萨罗尼亚
灰叶虫 破布虫 斯奎霸 乌格利 滑水者幼虫 水生碎裂者 曼达拉 仆从利斯 镀金纺鳍 天使鳍 斯梅格 碎甲鳍
硬壳海胆 奥卡拉卡拉 涅米奈特 巨型涅米奈特 疾走虫 泥唇虫 沼栖飞蚋幼虫 莫格 沼蛆幼虫 金囊虫 酸涎飞蚋幼虫 戈拉格 白翼虫 芙蕾 芙露虫 绿叶虫""".split()
assert len(names)==60==len(roster)
use=[
("双子岛","Bay_Island_Twins","1 2 3"),
("盐沫庄园外海","Bay_Mansion","4 7"),
("蛤咬湾","Bay_Island_Clam","5 6 11"),
("尖滩礁","Bay_Island_Test","8 9 10"),
("加莫加外海","Bay_Island","12 13 14"),
("溺亡海渊入口右池","Bay_Cave_01","15 16 18"),
("恐怖之爪战前水道","Bay_Cave_02","17 19"),
("溺亡海渊沉船旁","Bay_Cave_Sub","20"),
("溺亡海渊隐藏池","Bay_Cave_10","21 22"),
("苔藓洞穴","Tut_02","23 24 25"),
("髓骨洞窟","Bone_02","26 27 28"),
("深坞","Dock_12","29 30"),
("远野","Bone_East_08","31"),
("远野，疾跑大师洞内浅水","Sprintmaster_Cave","32"),
("灰沼，鸦虫湖","Greymoor_15","33 34 35"),
("火灵竹丛","Wisp_02","36 49"),
("壳木林下层","Shellwood_01","37 38 39"),
("织巢下层","Weave_03","40"),
("高庭","Hang_09","41 42"),
("圣堡工厂","Under_18","43 44"),
("罪石牢狱","Slab_07","45"),
("雪灵山，晶脉区","Peak_06","46 47 48"),
("罪途","Dust_02","50 52"),
("腐汁泽","Shadow_01","51 54"),
("腐汁泽养殖区","Shadow_13","53"),
("腐殖渠","Aqueduct_03","55 56"),
("苍湖，蚤托邦右侧或海湾入口","Aqueduct_05","57 58 59"),
("忆廊，翠庭展区","Arborium_09","60")]
priority={int(i):(place,room) for place,room,ids in use for i in ids.split()}
assert set(priority)==set(range(1,61))
pools=[p for p in grid if p['source']=='direct' and not p['reject'] and p['group'] in groups and p['bounds']]
book={}
scenes=collections.defaultdict(list)
for p in pools:
 ids=sorted([roster[k]['id'] for k in groups[p['group']]])
 scenes[p['s']].append(dict(group=p['group'],ids=ids,water=p["surface"],bounds=p['bounds'],initiallyActive=p['active']))
for k,v in roster.items():
 no=v['id']
 place,room=priority[no]
 candidates=[p for p in pools if k in groups[p['group']]]
 assert room in [p['s'] for p in candidates],(no,k,room)
 kinds={p['surface'] for p in candidates}
 which=('蓝血饵' if v['lure']==2 else '普通或熔岩饵' if 'lava' in kinds and 'water' in kinds else '熔岩饵' if 'lava' in kinds else '普通饵')
 book[k]=dict(id=no,zh=names[no-1],key=v['key'],lure=which,place=place,scene=room,alternatives=sorted({p['s'] for p in candidates if p['s']!=room}))
assert len({b['zh'] for b in book.values()})==60
assert len({b['key'] for b in book.values()})==60
assert sum(len(p['ids']) for g in scenes.values() for p in g)>60
Path('reelbugs.json').write_text(json.dumps(book,ensure_ascii=False,indent=2),encoding='utf-8')
Path('reelbugs-by-scene.json').write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding='utf-8')
print('order',len(book),'unique',len(set(book)),'pools',len(pools),'scenes',len(scenes),'bait',Counter(v['lure'] for v in book.values()))
intro="""# 丝之歌 1.1.33502 水生虫对照

按本机投线器图鉴顺序排列。中间的英文名称可直接与游戏物品名逐字比对。编号和地点按本机静态资源核对，推荐点是实际包含该物种的鱼群，未逐个实机试钓。水域坐标指鱼饵落点，单位为场景世界坐标，并非人物应站的位置。

- [主路线与检查条件](海湾攻略.md) · [按物品名查编号与候选房间](reelbugs.json) · [按场景查鱼群、水域横向范围及水面高度](reelbugs-by-scene.json)
- 在长椅将投线器装入红槽并选饵。站在可落脚的岸边，投线消耗 1 丝，按住约 1 秒可蓄到最远。小幅试探时等待，浮标猛烈下沉时连续按技能键收线。钓物会落到身后，记得回头收取，避开会把钓物打死的攻击。网具上限 99 条，重复品也占位。
- 每次回盐沫庄园与斯克拉奇结算，12 种完成仪式，22 种给熔岩饵，36 种给卧房钥匙，60 种领取捕捞者忆痕。先交到手的再检查空位。第 25 种在苔藓洞穴就能用普通饵获得。熔岩独占 8 种，蓝血饵专属 5 种。
- 第 32、48 种通常要第三幕灵丝升腾。第 60 种直奔忆廊绿色展区，回忆场景中的钓物可能在拾取前消失。第 42 种天使鳍和隐藏首领生质迪娅是两件事。
- 进度用已交和网中持有的不同物种求并集。集齐 60 种后仍要交给斯克拉奇，直到拿到忆痕。海湾鱼群和大陆鱼群各有独有种，重复垂钓并不会增加种类。

## 推荐钓点

| 编号 | 中文 | 游戏物品名 | 适用饵 | 首选地点 | 场景 |
|---:|---|---|---|---|---|
"""
rows=[]
for name,v in book.items():
 rows.append(f"| {v['id']:02} | {v['zh']} | `{name}` | {v['lure']} | {v['place']} | `{v['scene']}` |")
extra="""
## 顺路收集

1. 海岛一圈。双子岛、盐沫庄园、蛤咬湾、尖滩礁四站就覆盖 01–11。尖滩礁三个池都有 08–10，左侧落点 x 小于 290，中段 x 292–598，右侧 x 大于 725 都可尝试。无需等船虫小游戏。
2. 接米戈心愿后进溺亡海渊。入口左池 x 至 39，右池 x 81–122，右池可补 15–18。在 02、06 或 11 等水池可补劳玛。用普通饵进 10 号房最底部小池，先补 21、22，水面约 (13–64, 6.6)。这时海上最多覆盖 17 个普通种。
3. 从海湾回苍湖，可在 Bay_05 和 Aqueduct_05 右侧湖面补 57–59。Aqueduct_03 兼有 52、54–56。Aqueduct_05 的 x 13–40 是腐殖渠鱼群，x 189–328 是苍湖鱼群。若活动层覆盖水面，留意 Aqueduct_05_festival。回庄园提交至 22 种后，再出发收集熔岩种类。
4. 苔藓洞穴补 23–25，织巢补 40。普通饵在腐汁泽 Shadow_13 的可收集物种仅 53，Bay_06 也有 53。灰沼鸦虫湖 35 比一般池更值得尝试，雪灵山 48 优先选 Peak_06，另一个候选是 Peak_05e 的高处池。绿叶虫用 Arborium_09，池面 x 38–63、y 78。
5. 换熔岩饵在髓骨洞窟、深坞、远野、圣堡工厂合计可补 26–31、43–44。若已有普通饵的 25，无需再钓。收齐 36 种即可回庄园领奖，无需先扫完整个大陆。
6. 卧房取蓝血饵并在长椅选中，去加莫加海边补 12–14。左池 x 至 237，中间浅水 x 268–306，右侧外海 x 373 起。再去溺亡海渊补 19、20，最后进 Bay_Cave_10 挑战生质迪娅。若池水处于首领状态，需先战胜她或改用普通饵重进补 21、22。

## 证据和边界

- 本地游戏资源位于 `Hollow Knight Silksong_Data/StreamingAssets/aa/StandaloneWindows64`。从 `dataassetsmasterlists_assets_all.bundle` 的 Reelbug List 依次取 ShowInCollection 且有图鉴物品的项，经 `reelbugreferences.bundle`、`reelbugs.bundle` 对应名称和词条，由 `reelbuggroups.bundle` 的有正权重条目反查具体房间的水域、浅水、熔岩碰撞体。公开中文名与[中文图鉴分段](https://www.bilibili.com/video/BV1EWCdzjENh/)和[物品索引](https://hollowsilk.gg/zh/silksong/inventory/watertokk/)交叉核对。
- `reelbugs-by-scene.json` 的 bounds 每组依次为最左 x、最右 x、水面 y。极宽碰撞体可超出可行走范围。只列有明确鱼群引用、有盒形边界且可投饵的候选，不含按大区回退的默认鱼群、过场和杂物专池。initiallyActive 为打包初始状态，运行时首领、剧情和节庆可能切换水面。所有 60 种都已覆盖。备用点只证明存在该鱼群，仍需判断是否有合适的岸边和落点。
- 本机 `ReelbugGroup.GetReelbug` 按鱼饵筛选，并会动态提高前次未中条目的权重，基础权重不可当成固定成功率。[投线器操作](https://hollowknight.wiki/w/Linecaster)、[水生虫与三幕条件](https://hollowknight.wiki/w/Reelbugs)、[鱼饵与奖励](https://hollowknight.wiki/w/Lifeblood_Lure)供复核。
"""
Path('水生虫.md').write_text(intro+'\n'.join(rows)+'\n'+extra,encoding='utf-8')
