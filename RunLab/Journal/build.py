"""Build the offline Act 3 index using survey.py, anchors.py and the local Atlas."""
from pathlib import Path
from collections import defaultdict, Counter, deque
import csv, json, re, os
from strategy import rows

base=Path(__file__).resolve().parent
def data(path):
    return json.loads((base/path).read_bytes())
def write(path,b):
    temp=base/(path+'.tmp')
    if isinstance(b,str): temp.write_text(b,encoding='utf-8')
    else:temp.write_text(json.dumps(b,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(base/path)

info=data('../journal-before.json')
entries=info['entries']
atlas=data('../Atlas/rooms.json')
meta=data('../Atlas/status.json')
ref=data('refs.json')
links=data('relations.json')
aux=data('anchors.json')
bells=data('chimes.json')
flags=data('persistent-flags.json')
ordered={e['name']:i for i,e in enumerate(entries,1)}
bosses={v:k for k,a in links.items() for v in a}
assert info['all']==258 and info['complete']==160 and len(entries)==len(rows)==98
assert meta['revision']=='33502' and set(ref)==set(atlas) and len(atlas)==662
assert sum(len(v) for v in links.values())==9 and all(s in ordered for s in bosses)
assert [p['obj'] for p in bells['sequence']]==['chime A','chime B','chime C','chime D']
assert [p['hits'] for p in bells['sequence']]==[2,3,1,1]
def xy(r):return (round(r['x'],2),round(r['y'],2))
def coords(r):return f"({r['x']:.2f}, {r['y']:.2f})"
def wiki(key):return 'https://hollowknight.wiki/w/'+key.replace('(','%28').replace(')','%29').replace("'",'%27')
def src(keys):return [wiki(k) for k in keys]
def link(title,key):return f'[{title}]({wiki(key)})'
def kind(i):
    if entries[i-1]['name'] in bosses:return '首领联动'
    if i in [25,42,69,82,86,92,93]:return '首领'
    if i in [26,36,70,85]:return '特殊攻击'
    if i in [27,87,96]:return '动态生成'
    if i in [8,12,35,37,43,61,88,97,98]:return '特殊条件'
    if i==72:return '小游戏'
    return '常规'
def area(room):
    groups={'Room_Forge':'深坞','Shellgrave':'甲冢','Chapel_Wanderer':'漫游者教堂','Bay_Island_Twins':'双子岛','Bay_Island_Test':'尖滩礁','Bay_Island_Clam':'蛤咬湾','Bay_Island_Pillars':'大石柱群','Bay_Island_Tavern':'咸壳酒馆','Bay_Raft':'捕捞者木筏','Bay_Cave':'溺亡海渊','Bay_Treasure':'孵育崖','Bay_Ship':'无畏号','Bay_Armada':'舰队','Bay_Mansion':'盐沫庄园','Bay_Island':'加莫加','Bay_Fort':'劫掠者堡垒','Bay_Open':'海上小游戏','Bay_':'纺络湾','Bone_East':'远野','Bonegrave':'骸冢','Bone_':'髓骨洞窟','Arborium':'忆廊','Weave':'阿特拉织巢','Crawl_':'沙噬虫道','Greymoor_15':'鸦虫湖','Greymoor':'灰沼','Dock':'深坞','Room_CrowCourt':'鸦虫审判庭','Shadow':'腐汁泽','Dust':'罪途','Shellwood':'壳木林','Belltown':'钟心镇','Under':'圣堡工厂','Hang':'高庭','Song':'圣咏殿','Ward':'白愈厅','Cog':'机枢核心','Library':'低语书库','Slab':'罪石牢狱','Peak':'雪灵山','Abyss':'深渊','Cradle':'摇篮圣所上方','Abandoned_town':'无名镇','Tut_':'苔藓洞穴'}
    if room.startswith('Coral_'):
        return '风蚀长阶' if room in {'Coral_02','Coral_03','Coral_11','Coral_11b','Coral_12','Coral_32','Coral_33','Coral_35','Coral_35b','Coral_36'} else '卡拉卡沙川'
    return next((s for p,s in groups.items() if room.startswith(p)),room)
def tag(r):
    p=r['parent']
    if r['room']=='Room_CrowCourt_02' or 'Battle Scene' in p or 'Wave ' in p:return '场次或波次'
    if r['room'].startswith('Bay_Island_Basement'):return '地下实验室坍塌前'
    if 'Fort States/' in p:return {'Initial':'堡垒初期','Post Invasion':'遇袭后','Final':'堡垒后期'}.get(p.split('Fort States/')[1].split('/')[0],'堡垒阶段')
    if 'Rosary Pilgrim' in p:return '一次性'
    if 'Pilgrim Groups/' in p:return '随机组'
    if 'Infected' in p or 'PUSTULE' in p:return '感染后'
    if 'Black Thread World' in p:return '第三幕条件'
    if 'Quest' in p or 'Scene Control' in p or 'Scene/' in p or 'Control/' in p:return '剧情或触发组'
    if not r['active']:return '默认隐藏'
    return '场景预设'
points=defaultdict(lambda:defaultdict(list))
def add(i,r,status,proof):
    assert r['room'] in atlas and r['x']>=0
    o=dict(x=xy(r)[0],y=xy(r)[1],object=r['obj'],source=proof,state=status,sceneObjectId=r['go'],hierarchy=r['parent'],activeInFile=r['active'])
    if r.get('respawner'):o['respawnComponent']='RespawnEnemyInScene'
    persistence=flags.get(r['room'],{}).get(str(r['go']))
    if persistence:o['persistentBoolItem']=persistence
    if r.get('box'):o['box']=r['box']
    if r.get('amount'):o['amount']=r['amount']
    points[i][r['room']].append(o)
for rm,rr in ref.items():
    for r in rr:
        i=ordered[r['name']]
        if r['script']=='EnemyDeathEffectsRegular':
            if i in (27,72,82,87,93,96):continue
            if re.search('Normal World|unused|not used|/Crow Summons|/First Cluster|Dustroach Pollywog Pool',r['parent'],re.I):continue
            if i==12 and rm=='Shellgrave':continue
            if i==69 and rm=='Bay_Island_Tavern':continue
            add(i,r,'终战' if i in (25,42,69,86,92) else tag(r),'EnemyDeathEffectsRegular.journalRecord')
        elif r['script']=='MaggotRegion' and rm in rows[26][1]:
            if r['override']['IsEnabled'] and not r['override']['Value']:continue
            if rm=='Bay_04':
                x=next(q for q in aux[rm] if q['go']==r['go'])
                r=r|{'box':x['box']}
            add(26,r,'强制带蛆水面' if r['override']['IsEnabled'] else '看绿水翻蛆再投','MaggotRegion.maggotJournalRecord')
        elif r['script']=='RangeAttacker' and i==36 and r['x']>=0:
            add(36,r,'流沙攻击点','RangeAttacker / Sand Centipede')
for rm,v in aux.items():
    for r in v:
        n=r['obj']
        if n.startswith('Dustroach Pollywog Spawner'):add(27,r,'跳出点','Dustroach Pollywog Spawner')
        if n.startswith('Health Cocoon'):add(87,r,tag(r) if not rm=='Bay_Island' else '地面生质茧','HealthCocoon')
        if n.startswith('Centipede Trap Node'):add(96,r,'虫群触发点','Centipede Trap Node')
        if n=='Blue Angel' and rm=='Bay_Cave_10':add(93,r,'首领初始位置','Boss Scene/Blue Angel')
        if n=='Surface Water Region Normal' and rm=='Bay_Cave_10':add(93,r,'蓝血饵投线水域','Surface Water Region Normal')
        if n=='Bay Boatbug Game Pre' and rm=='Bay_01':add(72,r,'救出船虫后对话','Bay Boatbug Game Pre')
        if n=='Bay Pirate Boss' and rm=='Bay_Treasure_Island':add(82,r,'终战','Boss Scene + Award Boss Journal Entry')
assert any(r['name']=='Pirate Boss' and 'Award Boss Journal' in r['obj'] for r in ref['Bay_Treasure_Island'])
assert any(r['name']=='Flying Reelbug' for r in ref['Bay_Open_Sea'])
assert set(points)==set(rows)
for i,t in points.items():
    for rm,lst in t.items():
        lst.sort(key=lambda p:(p['state'] in {'默认隐藏','剧情或触发组','场次或波次'},p['x'],p['y']))
        assert len(set(p['sceneObjectId'] for p in lst))==len(lst)
assert len(points[27]['Shadow_13'])==3 and len(points[26]['Bay_04'])==2
assert len(points[85]['Bay_Cave_06'])==4 and len(points[84]['Bay_Cave_02'])==14
assert len(points[87]['Bay_Island'])==1
assert len(points[96]['Cradle_Destroyed_Challenge_01'])>30
def bench(rm):
    opts=[p for p in atlas[rm]['points'] if p['kind']=='bench' and p['script']=='RestBench' and p['enabled'] and (p['active'] or rm in ['Bay_01','Bay_Submersible']) and 'Steel Soul' not in p['parent'] and 'Boat' not in p['name']]
    return opts[0] if opts else None
def backtrack(start):
    """Shortest number of Atlas transitions to a bench. Only advisory, ignore locked doors."""
    todo=deque([(start,[])]);seen={start}
    while todo:
        rm,edges=todo.popleft()
        p=bench(rm)
        if p:return dict(room=rm,x=xy(p)[0],y=xy(p)[1],via=edges)
        if len(edges)>=5:continue
        for g in atlas[rm]['gates']:
            dest=g['target']
            if dest in seen or dest not in atlas or g['inactive'] or not g['enabled'] or not g['active']:continue
            if g['x'] < -3 or abs(g['x'])>900 or g['y']<-10 or 'Normal World' in g['parent'] or 'Unused' in g['parent']:continue
            seen.add(dest);todo.append((dest,edges+[dict(room=rm,gate=g['name'],x=xy(g)[0],y=xy(g)[1],to=dest)]))
    return None
def brief(i,rm):
    p=points[i][rm]
    if i in (22,23,24):return '审判庭波次，教父联动'
    if i in (76,77,78,79,80,81):return '堡垒或舰队，船长联动'
    if i==67:return '高处 (256.37, 91.83)、(261.65, 79.91)'
    if i==13:return 'x≈90，y≈14、30、50'
    if i==70:return '低层 (358.80, 7.03)，可重复'
    if i==71:return '下层 x≈382～386，另有高处两只'
    if i==36:
        q=next((r for r in p if r['x']>3 and r['y']>1.5),p[0]);return coords(q)+' 流沙'
    if i==96:return 'x≈25～33，y≈99'
    if i==93:return '水面 x≈13～63，y≈7'
    if i==26:return '水面 x≈15～34、88～108，y≈3'
    if i==37:return 'x≈26～43，y≈3～6'
    if i==97:return 'x≈19～35，y≈362～447'
    if i==98:return '右端 x≈315～337，y≈7'
    if len(p)>3:return '、'.join(map(coords,p[:2]))+f' 等 {len(p)} 处'
    return '、'.join(map(coords,p))
def refresh(i,primary):
    manual={
     3:'出房再进',8:'回椅并换房找随机组',12:'一次性，查另一处',26:'同片绿水再投',27:'水边反复引出',
     36:'同片沙坑再投',37:'弹奏再引，必要时换房',43:'换房重新触发虫群',70:'同点约 5 秒',
     72:'多次小游戏累计',87:'换下一个生质茧',96:'停在虫道口反复触发',97:'等替补虫飘入',98:'拉远后折返'}
    if i in manual:return manual[i]
    if kind(i) in ('首领联动','首领'):return '按流程结算'
    p=points[i][primary]
    if any(x.get('respawnComponent') for x in p):return '优先回椅或船上休息，再查原处'
    if any(x.get('persistentBoolItem')=='semi' for x in p):return '优先坐椅再回'
    return '先试换房，未刷新再坐椅'
def item(i,e):
    label,rms,method,keys=rows[i]
    assert label==e['label']
    assert all(rm in points[i] for rm in rms if rm!='Bay_Open_Sea'),(i,rms,set(points[i]))
    primary=rms[0]
    q=points[i]
    order=rms+[s for s in sorted(q) if s not in rms]
    use={s:q[s] for s in order if s in q}
    return dict(id=i,**e,remaining=e['want']-e['have'],kind=kind(i),area=area(primary),primary=primary,preferredRooms=rms,positionHint=brief(i,primary),method=method,resetHint=refresh(i,primary),creditedBy=bosses.get(e['name']),credits=links.get(e['name'],[]),sources=src(keys),rooms=use)
allitems=[item(i,e) for i,e in enumerate(entries,1)]
common=dict(game='1.1.33502',snapshot='journal-before.json',journalTotal=info['all'],completed=info['complete'],incomplete=len(entries),undiscovered=sum(e['have']==0 for e in entries),remainingCounts=sum(e['want']-e['have'] for e in entries),bossLinkedCounts=sum(e['want']-e['have'] for e in entries if e['name'] in bosses),scenesScanned=len(atlas),coordinates='Unity 场景内世界坐标，横向向右为正，纵向向上为正。仅供定位，不能据此判断落脚安全或当前是否刷出。',evidence='本机 33502 场景与日志配置，补充公开攻略。仅分析离线快照。脚本预设、动态生成点、波次、互斥组与首领结算分开。长椅路径只按静态场景门连通，未核查锁、房内地形或单向机关。刷新建议依据同对象 PersistentBoolItem 的半持久设置和 RespawnEnemyInScene 组件推断，特殊目标另按攻略，均未实机验证。',journalSource=wiki("Hunter's_Journal_(Silksong)"))
assert common['remainingCounts']==746 and common['bossLinkedCounts']==137
write('journal-route.json',dict(**common,entries=allitems))
byroom={}
for rm in sorted({rm for i in allitems for rm in i['rooms']}|{'Bay_Open_Sea'}):
    foes=[dict(id=i['id'],name=i['name'],label=i['label'],remaining=i['remaining'],method=i['method'],resetHint=i['resetHint'],kind=i['kind'],preferred=rm in i['preferredRooms'],points=i['rooms'].get(rm,[])) for i in allitems if rm in i['rooms'] or rm in i['preferredRooms']]
    byroom[rm]=dict(area=area(rm),benchCandidate=backtrack(rm),entries=foes)
write('journal-by-room.json',dict(**common,rooms=byroom))
with (base/'journal.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(['序号','中文名','日志键','已有','目标','尚缺','类别','区域','首选场景','定位','备选或后续场景','刷新建议','做法','参考'])
    for x in allitems:w.writerow([x['id'],x['label'],x['name'],x['have'],x['want'],x['remaining'],x['kind'],x['area'],x['primary'],x['positionHint'],'、'.join(x['preferredRooms'][1:]),x['resetHint'],x['method'],' '.join(x['sources'])])
print('route:',len(allitems),'by room:',len(byroom),'points:',sum(len(l) for rm in points.values() for l in rm.values()),'bench paths:',sum(bool(r['benchCandidate']) for r in byroom.values()))
