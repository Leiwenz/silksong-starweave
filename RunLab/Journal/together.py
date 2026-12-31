"""Join the 33502 catch tables with journal candidates. The Bay directory is always read-only."""
from pathlib import Path
import json,csv
base=Path(__file__).resolve().parent
def read(file):return json.loads((base/file).read_bytes())
def save(file,obj):
    tmp=base/(file+'.tmp')
    s=obj if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False,indent=2)
    tmp.write_text(s.replace('\\'+chr(96),chr(96)) if isinstance(obj,str) else s,encoding='utf-8')
    tmp.replace(base/file)
species=read('../Bay/reelbugs.json')
byId={v['id']:dict(name=k,**v) for k,v in species.items()}
byScene=read('../Bay/reelbugs-by-scene.json')
habitats=read('pools.json');groups=read('pool-groups.json')
routes=read('journal-route.json')
joint=read('journal-by-room.json')
rooms=joint['rooms']
assert len(species)==60 and len(byId)==60 and len(rooms)==206
assert set(habitats)==set(byScene)
def ids(rm):return sorted({i for p in byScene.get(rm,[]) for i in p['ids']})
def name(i):return f"{i:02d} {byId[i]['zh']}"
for rm,v in habitats.items():
    independent={species['Reelbug '+k]['id'] for p in v for k in groups[p['group']]}
    assert independent==set(ids(rm)),rm
for rm,info in rooms.items():
    info['fishing']=[dict(**p,catches=[name(i) for i in p['ids']],lures=['熔岩饵' if p['water']=='lava' else '蓝血饵' if byId[i]['lure']=='蓝血饵' else '普通饵' for i in p['ids']]) for p in byScene.get(rm,[])]
for e in routes['entries']:
    e['fishingByRoom']={rm:[name(i) for i in ids(rm)] for rm in e['preferredRooms'] if ids(rm)}
joint['fishingNote']='与猎人日志目标同场景的候选水域。bounds 按左界、右界、水面高度排列，catches 与 lures 一一对应，水生虫不计猎人击杀。场景里有水域不代表当前阶段可以投线。'
sameRooms=set(byScene)&set(rooms)
covered={i for rm in sameRooms for i in ids(rm)}
assert len(sameRooms)==69 and len(covered)==51
assert set(range(1,61))-covered=={32,36,45,48,55,56,57,58,59}
save('journal-by-room.json',joint)
save('journal-route.json',routes)
plan="""Bay_Mansion|3 4 7|普通|取投线器后出庄园往岸边钓，再找库特勒和肥胖格罗尔。
Bay_01|2 5|普通|摊位外右侧水面。4 号飞鳞与小游戏的跃水飞鳞分开。
Bay_Island_Test|8 9 10|普通|隐士三种钓物同池，岸上另打钩、叉、翼隐士。
Bay_Island_Clam|6 11|普通|蚌兽和鼓风蚌房。5 号也能在此补。
Bay_Island_Tavern|1|普通|接漂流之虫、狩猎途中。也可在双子岛、大石柱群钓。
Bay_Cave_02|15 16 17 18|普通|劳拉群与劳穆房。06、07、11 等海渊水池可补。
Bay_Cave_10|21 22|普通|普通饵先钓两种，再换蓝血饵去触发生质迪娅。
Bay_04|50 51 52 54|普通|淤秽蛆爆燃囊刷点的两片绿水，右侧清水鱼群不同。
Shadow_13|53|普通|养殖水域引沼蛆，水中另钓沼蛆幼虫。
Aqueduct_05|55 56|普通|腐殖渠左池。从 Aqueduct_03 右口进，右池是苍湖物种。
Bay_05|57 58 59|普通|Aqueduct_05 右墙 (331.5,17) 后的苍湖下方水池。苍湖可用时也能直接钓。
Greymoor_16|33 34 35 49|普通|刷螨母前在下层钓，前 3 种也可在鸦虫湖补。
Wisp_02|36|普通|刷裁丝疯匠时从 Greymoor_06 上口经 Wisp_04 左门进入。
Shellwood_02|37 38 39|普通|两种碎裂者同房，顺便补 49 号。
Bonegrave|23 24 25|普通|年迈、念珠朝圣者同房。Crawl_02 有同样三种。
Weave_03|40|普通|下层水池，顺便补卷球幼兽。
Sprintmaster_Cave|32|普通|硬骨长者所在 Bone_East_24 下口到 18，向右进 18b，再从 (312.14,91.06) 进疾跑大师洞。独立浅水钓点。
Slab_03|45|普通|Slab_14 或 15 右口进井，降到底。Slab_07、12 也能钓。
Peak_05e|46 47 48|普通|仆从博兰所在 Peak_02 左上 (-0.5,199) 入此房，选高池。低池缺 48 号，或去 Peak_06。
Arborium_09|60|普通|下层打大型苔藓蠕虫，再从 Arborium_01 的高处左门到上层钓。
Hang_09|41 42|普通|巨型帷螨同房。找静水，流动水段换位置，也可试 Hang_10。
Abyss_03|26 27 28 29 30 31|熔岩|潜水钟出门，左上熔岩池，兼有 25 号。也可在深坞 Dock_03d 或 Dock_08 补六种。
Under_13|43 44|熔岩|Under_11 往右，和圣厂擦地工同房。Under_18、19、19b 也可。
Bay_Island|12 13 14|蓝血|加莫加地面打啄虫和生质库特勒的岛，拿卧房蓝血饵后再来。
Bay_Cave_02|19 20|蓝血|普通饵阶段来过的海渊房。到隐藏池前可在 07、12 补这两种。"""
stops=[]
used=set()
for line in plan.splitlines():
    rm,num,lure,tip=line.split('|')
    wanted=[int(i) for i in num.split()]
    assert not used.intersection(wanted),line
    used.update(wanted)
    assert all(lure in byId[i]['lure'] for i in wanted),line
    pools=[p for p in byScene[rm] if set(wanted)<=set(p['ids']) and ((p['water']=='lava')==(lure=='熔岩'))]
    assert pools,line
    regions=[b for p in pools for b in p['bounds']]
    x1,x2,y=regions[0]
    target=f'x≈{max(0,round(x1))}～{round(x2)}，y≈{y:g}' if x2-x1<=800 else f'岸边，y≈{y:g}'
    if rm=='Bay_01':target='主码头右方，y≈5'
    if rm=='Bay_04':target='x≈15～34 或 88～108，y≈3'
    if rm=='Hang_09':target='x≈21～88，y≈12'
    mobs=rooms[rm]['entries'] if rm in rooms else []
    stops.append(dict(room=rm,water=target,regions=regions,lure=lure+'饵',ids=wanted,fish=[name(i) for i in wanted],hunts=[e['label'] for e in mobs],tip=tip))
assert used==set(range(1,61))
save('joint-stops.json',dict(version='1.1.33502',journalRooms=len(rooms),overlapRooms=len(sameRooms),inSameScene=len(covered),stops=stops))
lines=['# 第三幕猎人日志与钓点对照','',
'**可以在同一场景里碰到猎人日志缺项和水生虫的有 69 间，水域配置合计覆盖 51 种。** 剩下 9 种可从下表的远野洞穴、火灵竹丛、罪石牢狱、雪灵山高池、腐殖渠与苍湖补。表内每一编号只安排一次。个别任务房、倒塌场景、流动水段和小游戏不能随时投线。下表选用可回访的候选点，尚未实钓。',
'',
'领取投线器后沿途分批交售。**12 种**结束初次仪式，**22 种**领熔岩饵，**36 种**领卧房钥匙，**60 种**领捕捞者忆痕。熔岩饵、蓝血饵有了即可提前去对应地点。首领触发前先用普通饵补 21、22。光钓到鱼不会增加猎人日志对应怪的击杀数。[来源与 60 种总表](../Bay/水生虫.md) · [仅补生质迪娅的 36 种短表](普通饵36种.md) · [全 98 项路线](第三幕猎人日志.md)','',
'水面坐标是投线目标，非角色站位。按角色所在场景查全部鱼、猎物、触发条件和长椅见 [逐房索引](journal-by-room.json)。','']
for lure in ['普通饵','熔岩饵','蓝血饵']:
    st=[e for e in stops if e['lure']==lure]
    lines+=['## '+lure+'，本表安排 '+str(sum(len(e['ids']) for e in st))+' 种','','| 场景 | 投线水面 | 本站分配的水生虫 | 同行目标和条件 |','| --- | --- | --- | --- |']
    lines += [f"| \`{e['room']}\` | {e['water']} | {'、'.join(e['fish'])} | {e['tip']} |" for e in st]+['']
lines+=['## 数据核对','','游戏 1.1.33502，扫描 662 个场景，分普通水面、浅水和熔岩。对照 [海湾逐房表](../Bay/reelbugs-by-scene.json) 后，152 个有物种数据的场景逐房编号集合一致。该表依据配置给出地点，未读取钓物持有情况。未解锁内容与当前刷新次数需要以实战结果为准。']
save('猎人与钓点对照.md','\n'.join(lines)+'\n')
print('same-room',len(sameRooms),'species',len(covered),'stops',len(stops),'assigned',len(used))
