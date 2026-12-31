"""Make a regular-lure checklist for the Bedchamber Key using static 33502 pool tables."""
from pathlib import Path
import json,sys
folder=Path(__file__).resolve().parent
def load(p):return json.loads((folder/p).read_bytes())
G=load('pool-groups.json')
P=load('pools.json')
status=load('pool-status.json')
assert status['scanned']==status['expected']==662
names=load('../Bay/reelbugs.json')
byScene=load('../Bay/reelbugs-by-scene.json')
assert len(names)==60 and len(P)==len(byScene)==152
for rm,spots in P.items():
    ourIds={names['Reelbug '+k]['id'] for r in spots for k in G[r['group']]}
    check={i for g in byScene[rm] for i in g['ids']}
    assert ourIds==check,(rm,ourIds,check)
def ordinary(group):
    return sorted((name for name,v in G[group].items() if v['lure']==-1 and v['weight']>0),key=lambda k:names['Reelbug '+k]['id'])
def disp(name):
    row=names['Reelbug '+name]
    return f"{row['id']:02d} {row['zh']}"
total={k for env in P.values() for p in env if p['kind'] in ('SurfaceWaterRegion','ReelbugSource') for k in ordinary(p['group'])}
assert len(total)==47 and total=={k.removeprefix('Reelbug ') for k,v in names.items() if '普通' in v['lure']}
rows="""Bay_Mansion|Bay Mansion|盐沫庄园外海|领工具后直接在外面试钓
Bay_01|Bay Town|纺络湾主码头|选右边海面，西侧池缺一个种类
Bay_Island_Test|Bay Reef Mid|尖滩礁中段|左、中、右三段都有相同的三种隐士类
Bay_Island_Clam|Bay Clam|蛤咬湾岸边|与蚌兽和鼓风蚌同趟
Bay_Island_Tavern|Bay Tavern|咸壳酒馆外海|上屋顶或接狩猎前钓
Bay_Cave_02|Bay Kelp East|溺亡海渊东部|06、05、07、11、12 也有同组普通种类
Bay_04|Swamp Bilewater Low|纺络湾西侧绿水|淤秽蛆所在的两片水，另两片清水种类不同
Shadow_13|Swamp Bilewater Pens|腐汁泽沼蛆房|当前钓池只含一种可入册水生虫，钓到就走
Bay_05|White Lake Descent|苍湖下方水池|可从 Bay_02 上方或 Aqueduct_05 进入
Aqueduct_05|Swamp Aqueduct High|腐殖渠左侧池|要选左池，右侧白色水池与上一站物种重合
Greymoor_16|Greymoor Low|灰沼螨母房|Bellway_04 西南，底层钓
Shellwood_02|Shellwood Low|壳木林下部|与两种碎裂者同趟
Weave_03|Moss Weave Low|阿特拉织巢|顺路打卷球幼兽，Weave_07 也有相同两种
Bonegrave|Bonegrave|骸冢右侧|找年迈朝圣者时顺路，Crawl_02、Tut_02 可替代
Peak_06|Peak Core|雪灵山水池|Peak_05e 的 Peak High 可替代
Wisp_02|Greymoor Wisp|火灵竹丛|补灰沼其他水池没有的种类
Slab_03|Slab|罪石牢狱|Slab_07、Slab_12 亦可
Arborium_09|Memorium Verdania|忆廊上层水池|先打底层大型苔藓蠕虫，再走高处入口"""
def window(box):
    x0,y0,x1,y1=box
    if x1-x0>1200:return '岸边，y≈'+str(round(y1,1))
    return f'x≈{max(0,round(x0))}～{round(x1)}，y≈{round(y1,1)}'
seen=set()
route=[]
for line in rows.splitlines():
    rm,group,title,tip=line.split('|')
    match=[p for p in P[rm] if p['group']==group and p['kind']=='SurfaceWaterRegion' and p['active'] and p.get('box')]
    assert match,(rm,group)
    species=ordinary(group)
    fresh=[e for e in species if e not in seen];seen.update(species)
    assert fresh,rm
    best=max(match,key=lambda e:e['box'][2]-e['box'][0])
    region=window(best['box'])
    if rm=='Bay_01':region='主码头右侧，x>64、y≈5'
    if rm=='Bay_04':region='x≈15～34 或 88～108，y≈3'
    route.append(dict(room=rm,group=group,title=title,water=region,tip=tip,waterBoxes=[p['box'] for p in match],species=['Reelbug '+n for n in species],newSpecies=['Reelbug '+n for n in fresh],newNames=list(map(disp,fresh)),totalUnique=len(seen)))
assert len(seen)==42 and len({v for item in route[:14] for v in item['species']})==36
msg='普通水面的场景配置，已排除熔岩池、蓝血饵限定种、杂物与测试对象。每行列出此前各行没有的种类，累计数是假定前面全部钓齐的上限。'
(folder/'fishing-36.json').write_text(json.dumps(dict(game='1.1.33502',aim='生质迪娅所需卧房钥匙',required=36,ordinaryWaterCandidates=len(total),selected=len(seen),notes=msg,route=route),ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# 生质迪娅前置，普通饵 36 种路线','',
'先在盐沫庄园找盐之仆从斯克拉奇领投线器，钓到后捡起身后的水生虫，再回到 \`Bay_Mansion_Interior (361.08, 42.62)\` 交售。**交售 36 种不同的水生虫**后取卧房钥匙，同种重复不上涨。可分批交，鱼网容量 99。钓竿猛烈下拽时连续按工具键收线。[投线器](https://hollowknight.wiki/w/Linecaster) · [容量](https://hollowknight.wiki/w/Reelbugs) · [卧房钥匙](https://hollowknight.wiki/w/Bedchamber_Key)','',
'**前 14 处合计最多 36 种，后 4 处把上限扩到 42 种。** 哪里先到就先钓，遇到反复重复先换池。无需事先取得蓝血饵。'+msg,
'',
'全表普通饵候选 47 种，包含疾跑大师洞内浅水的 32 号萨罗尼亚。主路线没有用到生质迪娅的深池，也没有依赖受流水影响的高庭。若要集齐 60 种，第一次去深池时可提前用普通饵钓 21 和 22 号。坐标指水面范围，站在岸上投向水面，具体落脚位置看地形。'+('种名、编号已和[海湾水生虫表](../Bay/水生虫.md)匹配。' if names else '代码列保留本机物品内部键，省略公共前缀 \`Reelbug \`。'),
'',
'| 顺序 | 区域和场景 | 水面 | 新增／累计上限 | '+('游戏编号和新增种名' if names else '新增种类代码')+' | 顺路提示 |','| ---: | --- | --- | ---: | --- | --- |']
for i,r in enumerate(route,1):
    lines.append(f"| {i} | {r['title']} \`{r['room']}\` | {r['water']} | +{len(r['newSpecies'])}／{r['totalUnique']} | {'、'.join(r['newNames'])} | {r['tip']} |")
lines+=['','拿到钥匙后去 \`Bay_Mansion_Interior_top\` (390.10, 84.61) 开门，(410.44, 84.73) 拿蓝血饵。休息换饵，经过 \`Bay_Cave_12\` 左下门去 \`Bay_Cave_10\` 的最深水池，x≈13～63、y≈7 处投线。[蓝血饵](https://hollowknight.wiki/w/Lifeblood_Lure) · [生质迪娅](https://hollowknight.wiki/w/Plasmidia)','',
'详细数据见 [钓点和物种键](fishing-36.json) 与 [全 60 种顺路表](猎人与钓点对照.md)。只依据 33502 的水域碰撞范围与物种表，未实机验证每处落点、出货速度或本轮已售品种。']
(folder/'普通饵36种.md').write_text('\n'.join(lines).replace('\\'+chr(96),chr(96))+'\n',encoding='utf-8')
print(len(route),len(seen),len(names),'unselected',sorted(total-seen))
