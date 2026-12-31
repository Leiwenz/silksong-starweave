"""Offline search by scene, enemy name, or reelbug number. Reads only the published tables."""
from pathlib import Path
import argparse,json,sys
if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
folder=Path(__file__).resolve().parent
def load(n):return json.loads((folder/n).read_bytes())
def loc(r):return f"({r['x']:g},{r['y']:g})"
def room_header(rm,info):
    print(f"\n{rm}  {info['area']}  按初始日志快照")
def coords(points):
    if not points:return '动态生成'
    if points[0]['source']=='RangeAttacker / Sand Centipede':
        return '、'.join(loc(r) for r in points[:5])+f" 等 {len(points)} 个流沙攻击点"
    return '、'.join(loc(p)+('['+p['state']+']' if p['state']!='场景预设' else '') for p in points)
def show_bench(info):
    n=info.get('benchCandidate')
    if not n:return
    chain=[f"{g['room']} {g['gate']} {loc(g)}" for g in n['via']]+[f"{n['room']} 长椅 {loc(n)}"]
    print('长椅候选  '+' → '.join(chain))
def show_fish(rm,bySpecies,scene):
    s=set()
    for p in scene.get(rm,[]):
        params=('熔岩' if p['water']=='lava' else '浅水' if p['water']=='shallow' else '水面')
        items=[]
        for i in p['ids']:
            row=bySpecies[i];lure='熔岩' if p['water']=='lava' else '蓝血' if row['lure']=='蓝血饵' else '普通'
            items.append(f"{i:02d}{row['zh']}[{lure}]")
        text='、'.join(items)
        key=(text,str(p['bounds']))
        if key in s:continue
        s.add(key)
        print(f"{params} x左/x右/水高 {p['bounds']}  {text}")
def main():
    parser=argparse.ArgumentParser(description='按场景名、猎物名或水生虫编号查初始缺口、触发点、钓池和长椅。')
    parser.add_argument('query',help='例如 Bay_04、劳穆、Coral Judge Child、#32')
    parser.add_argument('--all',action='store_true',help='显示该怪的全部候选房间')
    a=parser.parse_args();q=a.query.strip().casefold()
    rooms=load('journal-by-room.json')['rooms']
    allitems=load('journal-route.json')['entries']
    species=load('../Bay/reelbugs.json')
    bySpecies={v['id']:v for v in species.values()}
    scene=load('../Bay/reelbugs-by-scene.json')
    if not q:parser.error('缺少检索词')
    rm=next((k for k in set(rooms)|set(scene) if k.casefold()==q),None)
    if rm:
        info=rooms.get(rm,dict(area='水生虫钓点',entries=[]))
        room_header(rm,info)
        for e in info['entries']:
            print(f"{e['label']} 缺 {e['remaining']}  {coords(e['points'])}\n  {e['method']} {e['resetHint']}")
        show_fish(rm,bySpecies,scene);show_bench(info);return
    if q.startswith('#') and q[1:].isdigit():
        i=int(q[1:])
        if i not in bySpecies:parser.error('水生虫编号限 1 到 60')
        c=bySpecies[i];print(f"{i:02d} {c['zh']}  {c['lure']}")
        for r in load('joint-stops.json')['stops']:
            if i in r['ids']:
                print(f"{r['room']} {r['water']}。{r['tip']}")
                if r['hunts']: print('同房猎物  '+'、'.join(r['hunts']))
        print('候选场景  '+'、'.join([c['scene']]+c['alternatives']));return
    exact=[k for k in allitems if q in (k['name'].casefold(), k['label'],str(k['id']))]
    hits=exact or [k for k in allitems if q in k['name'].casefold() or q in k['label']]
    if hits:
        for e in hits:
            print(f"\n{e['id']:02d} {e['label']}  {e['have']}/{e['want']}，缺 {e['remaining']}。{e['method']} {e['resetHint']}")
            rlist=list(e['rooms']) if a.all else e['preferredRooms']
            for rm in rlist:print(f"  {rm}  {coords(e['rooms'].get(rm,[]))}")
            show_fish(e['primary'],bySpecies,scene);show_bench(rooms[e['primary']])
        return
    alt=sorted(k for k in set(rooms)|set(scene) if q in k.casefold())
    if alt: print('可查的房间  '+'、'.join(alt));return
    parser.error('快照中无此缺项或房间')
if __name__=='__main__':main()
