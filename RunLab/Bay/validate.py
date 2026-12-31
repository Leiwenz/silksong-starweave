from pathlib import Path
import json,re,collections
root=Path(__file__).resolve().parent
def load(name):
 return json.loads((root/name).read_text(encoding='utf-8-sig'))
def read(name):
 return (root/name).read_text(encoding='utf-8-sig')
r={v['sc']:v for v in map(json.loads,read('rooms.jsonl').splitlines())}
roster=load('reelbugs.json')
pool=load('reelbugs-by-scene.json')
fish=load('fishing.json')
assert len(roster)==len(fish['roster'])==60 and set(fish['roster'])==set(roster)
assert {v['id'] for v in roster.values()}==set(range(1,61))
assert len({v['zh'] for v in roster.values()})==60
assert len(r)==83 and len([k for k in r if k.startswith('Bay_')])==71
assert len(pool)==152 and sum(map(len,pool.values()))==248
for item,v in roster.items():
 assert fish['roster'][item]['key']==v['key'] and fish['roster'][item]['id']==v['id']
 assert {v['scene'],*v['alternatives']}=={s for s,ps in pool.items() if any(v['id'] in p['ids'] for p in ps)}
 assert any(v['id'] in p['ids'] for p in pool[v['scene']])
for s,p in pool.items():
 for g in p:
  assert g['ids']==sorted(fish['roster'][t]['id'] for t in fish['groups'][g['group']])
  assert g['bounds'] and all(x0<x1 for x0,x1,y in g['bounds'])
assert {v['id'] for v in roster.values() if v['lure']=='蓝血饵'}=={12,13,14,19,20}
assert {v['id'] for v in roster.values() if v['lure']=='熔岩饵'}==set(range(26,32))|{43,44}
assert {v['id'] for v in roster.values() if v['lure']=='普通或熔岩饵'}=={25}
paths=[
'Bellway_Aqueduct Aqueduct_06 Aqueduct_03 Aqueduct_05 Bay_05 Bay_02 Bay_01',
'Bay_Fort_01 Bay_Fort_02 Bay_Fort_06 Bay_Fort_12 Bay_Fort_08 Bay_Fort_15',
'Bay_Fort_01 Bay_Fort_06',
'Bay_Mansion Bay_Mansion_Interior_top Bay_Mansion Bay_Mansion_Interior',
'Bay_Island Bay_Island_Lab Bay_Island Bay_Island_Basement Bay_Island_Basement_03 Bay_Submersible',
'Bay_Cave_01 Bay_Cave_09 Bay_Cave_06 Bay_Cave_03 Bay_Cave_08 Bay_Cave_03 Bay_Cave_06 Bay_Cave_Sub Bay_Cave_04 Bay_Cave_05 Bay_Cave_02 Bay_Cave_11',
'Bay_Cave_Sub Bay_Cave_04 Bay_Cave_12 Bay_Cave_07 Bay_Cave_12 Bay_Cave_10',
'Bay_Armada Bay_Ship_01 Bay_Ship_02 Bay_Ship_04 Bay_Ship_05 Bay_Ship_06 Bay_Ship_05 Bay_Ship_09 Bay_Ship_05 Bay_Ship_06 Bay_Ship_02 Bay_Ship_07 Bay_Ship_08 Bay_Ship_02 Bay_Ship_03']
checked=set()
for p in paths:
 link=p.split()
 for l,t in zip(link,link[1:]):
  assert t in [v[1] for v in r[l]['pts']], (l,t)
  checked.add((l,t))
links=set()
for doc in ['水生虫.md','海湾攻略.md']:
 for link in re.findall(r'\]\((?!https?://)([^)]+)\)',read(doc)):
  assert (root/link).is_file(),link
  links.add(link)
assert len(re.findall(r'^\| [0-9]{2} \|',read('水生虫.md'),re.M))==60
print('房间数据',len(r),'个，其中海湾 71 个，主路线对应的单向门点',len(checked),'对。')
print('物种 60/60、中文名 60 个、物品名 60 个、序号 01–60。')
print('双向索引 152 个房间、248 处候选水域。首选和所有备选房间与本版物种引用逐一吻合。')
print('独占熔岩 8、仅用蓝血饵 5、普通饵可得 47，其中 25 号也可用熔岩饵。')
print('通过相对链接检查，共',len(links),'个文件。未验证人物落脚、剧情门开启、运行时进度和 Steam 实际解锁。')
