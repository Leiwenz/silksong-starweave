"""Room and nearby navigation queries. Uses only the Python standard library."""
import argparse, collections, csv, heapq, itertools, json, math, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
NOTES = {
    ('Shadow_23','right1'): '回程挡板 (48.75,9.53) 与 Bay_04 的单向墙共享 BayReturnOnewayWall 标记。首访请加 --first-bay。',
    ('Bay_04','left1'): '单向墙 (5.57,11.51) 与 Shadow_23 的挡板共享 BayReturnOnewayWall 标记。',
    ('Aqueduct_05','right1'): '先打破金属矿 (328.01,17.21)，再打墙 (329.711,17.127)。',
    ('Bay_05','bot1'): '附近可破坏墙体位于 (65.285,29.89)、(51.81,14.94)、(60.99,15.23)。'
}


def load(p):
    return p.read_text(encoding='utf-8')


def resolve(rooms):
    """One edge per source TransitionPoint. Keep all matching destination objects."""
    graph={}
    for name,room in rooms.items():
        edges=[]
        for g in room['gates']:
            t=g['target']
            matching=[h for h in rooms.get(t,{}).get('gates',[]) if h['name']==g['entry']]
            reverse=any(h['target']==name and h['entry']==g['name'] for h in matching)
            if not t:status='no_target'
            elif t=='[dynamic]':status='dynamic'
            elif t not in rooms:status='missing_room'
            elif not matching:status='missing_gate'
            elif reverse:status='paired'
            else:status='directed'
            startup=bool(g['active'] and g['enabled'] and not g['inactive'] and g.get('collider',True))
            arrivals=[dict(id=h['id'],x=h['x'],y=h['y'],active=h['active']) for h in matching]
            edges.append(dict(id=g['id'],name=g['name'],x=g['x'],y=g['y'],target=t,entry=g['entry'],door=g['door'],
                startup=startup,status=status,arrivals=arrivals))
            if (name,g['name']) in NOTES:edges[-1]['note']=NOTES[name,g['name']]
        graph[name]=edges
    return graph


def export(rooms,graph):
    links=[]
    for room,edges in graph.items():
        for e in edges:
            a=e['arrivals']
            xs={(p['x'],p['y']) for p in a}
            tx,ty=next(iter(xs)) if len(xs)==1 else (None,None)
            links.append(dict(room=room,**{k:v for k,v in e.items() if k!='arrivals'},arrivalX=tx,arrivalY=ty,arrivalCount=len(a)))
    (BASE/'graph.json').write_text(json.dumps(graph,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    with (BASE/'links.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=list(dict.fromkeys(k for row in links for k in row)))
        writer.writeheader()
        writer.writerows(links)
    counts=dict(rooms=len(rooms),roomsWithGates=sum(bool(es) for es in graph.values()),gates=len(links),
                status=collections.Counter(e['status'] for e in links),
                fixedStartup=sum(e['startup'] and e['status'] in ('paired','directed') for e in links),
                duplicateEndpoints=sum(e['arrivalCount']>1 for e in links),
                points=collections.Counter(p['kind'] for r in rooms.values() for p in r['points']))
    (BASE/'graph_status.json').write_text(json.dumps(counts,indent=2),encoding='utf-8')
    return counts


def add_boats(graph,rooms,special):
    for room,entries in special.items():
        for obj in entries:
            if obj['kind']!='boat' or not obj['matched']:continue
            arrivals=[dict(id=g['id'],x=g['x'],y=g['y'],active=g['active'])
                      for g in rooms[obj['target']]['gates'] if g['name']==obj['entry']]
            edge={k:obj[k] for k in ('id','name','x','y','target','entry','cost','conditions','altConditions','altCost')}
            edge.update(startup=False,status='boat',arrivals=arrivals,door=False,
                        note=f"剧情条件渡船。基础船费 {obj['cost']}，发现条件 {obj['conditions']}。")
            graph[room].append(edge)


def add_network(graph,rooms,travel,system,layers):
    name={'bellway':'Travel Interaction','tube':'City Travel Tube','sub':'Machine'}[system]
    stops=travel[system]
    origins={'Bay_Submersible'} if system=='sub' else {s['room'] for s in stops}
    for src in sorted(origins):
        spaces=[src]
        if system=='bellway':
            spaces.extend(row['target'] for row in layers.get(src,{}).get('layers',[]) if not row['reposition'])
        for location in spaces:
            for p in rooms.get(location,{}).get('points',[]):
                if p['name']!=name:continue
                for dest in sorted({s['room'] for s in stops} - {src}):
                    options=[s for s in stops if s['room']==dest]
                    arrivals=[{key:s[key] for key in ('id','x','y','active')} for s in options]
                    desc=f"需已解锁 {system} 和目的站，交互点来自 {location}。"
                    edge=dict(id=p['id'],name=p['name'],x=p['x'],y=p['y'],target=dest,entry=options[0]['name'],
                              door=False,status=system,startup=False,arrivals=arrivals,note=desc)
                    graph[src].append(edge)


def find_route(graph,start,end,at=None,mode='startup',blocked=()):
    """Lexicographic ranking by transition count, flagged doors, then straight-line distance."""
    states=itertools.count()
    q=[(0,0,0.0,next(states),start,at,[])]
    visited=set()
    while q:
        depth,flagged,length,_,name,pos,path=heapq.heappop(q)
        if (name,pos) in visited:continue
        visited.add((name,pos))
        if name==end:return path
        for edge in graph[name]:
            optional=edge['status'] in ('boat','sub','bellway','tube')
            if edge['status'] not in ('paired','directed') and not optional:continue
            if mode!='all' and not edge['startup'] and not optional:continue
            if mode=='paired' and edge['status']!='paired':continue
            if (name+'.'+edge['name']).lower() in blocked:continue
            cost=math.dist(pos,(edge['x'],edge['y'])) if pos else 0.0
            for arrival in edge['arrivals']:
                newpos=(arrival['x'],arrival['y'])
                if (edge['target'],newpos) in visited:continue
                step={k:v for k,v in edge.items() if k!='arrivals'}
                step.update(room=name,arrivalX=newpos[0],arrivalY=newpos[1])
                heapq.heappush(q,(depth+1,flagged+(not edge['startup']),length+cost,next(states),
                                  edge['target'],newpos,path+[step]))
    return None


def nearby(rooms,graph,name,pos,radius,special=None,layers=None):
    data=dict(room=name)
    if pos:
        def near_list(rows):
            result=[]
            for r in rows:
                dist=math.dist(pos,(r['x'],r['y']))
                if dist<=radius:result.append(dict(**r,distance=round(dist,2)))
            return sorted(result,key=lambda r:r['distance'])
    else:
        def near_list(rows):return rows
    data['gates']=near_list(graph[name])
    data['points']=near_list(rooms[name]['points'])
    data['special']=near_list((special or {}).get(name,[]))
    data['layers']=(layers or {}).get(name,{}).get('layers',[])
    data['flags']=(layers or {}).get(name,{}).get('flags',[])
    if pos:
        file=BASE/'terrain'/(name+'.json')
        if file.exists():
            terrain=json.loads(load(file))
            x,y=pos
            for key in ('floors','ceilings'):
                spans=[s for s in terrain[key] if s[0]<=x+radius and s[1]>=x-radius and abs(s[2]-y)<=radius]
                data[key]=sorted(spans,key=lambda s:abs(s[2]-y))
            data['obstacles']=[]
            for obstacle in terrain['obstacles']:
                l,b,r,t=obstacle['bounds']
                if x+radius>=l and x-radius<=r and y+radius>=b and y-radius<=t:
                    data['obstacles'].append(obstacle)
            data['markers']=near_list(terrain['markers'])
    return data


def print_room(room):
    def tag(r):return '' if r.get('startup',r.get('active',True)) else ' [条件项]'
    for layer in room['layers']:
        print(f"叠加场景 {layer['target']} 移位={layer['reposition']} 条件字段={layer['fields']}")
    for g in room['gates']:
        print(f"EXIT {g['name']} ({g['x']},{g['y']}) -> {g['target']}.{g['entry']} {g['status']}{tag(g)}")
        if g.get('note'):print('    '+g['note'])
    for s in room['special']:
        detail=''
        if s['kind']=='boat':detail=f" -> {s['target']} 基础船费 {s['cost']} 条件 {s['conditions']}"
        elif s['kind']=='script':detail=f" -> {s.get('target') or '[variable]'}.{s.get('entry') or '[variable]'}"
        elif s.get('flag'):detail=' '+s['flag']
        print(f"{s['kind']:<12} ({s['x']},{s['y']}) {s['name']}{detail}{tag(s)}")
    seen=set()
    for p in room['points']+room.get('markers',[]):
        k=p['id'],p['kind']
        if k in seen:continue
        seen.add(k)
        print(f"{p['kind']:<12} ({p['x']},{p['y']}) {p.get('item') or p['name']}{tag(p)}")
    for kind in ('floors','ceilings'):
        if kind in room:print(kind,*(f"[{l},{r}]@{y}" for l,r,y in room[kind]))
    for o in room.get('obstacles',[]):
        print(f"{o['shape']:<12} {o['bounds']} {o['name']}{tag(o)}")


def main():
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='Offline room hints. Routes ignore progression and within-room walls.')
    parser.add_argument('source',nargs='?')
    parser.add_argument('target',nargs='?')
    parser.add_argument('--at',type=float,nargs=2,metavar=('X','Y'))
    parser.add_argument('--radius',type=float,default=20.)
    parser.add_argument('--mode',choices=['startup','paired','all'],default='startup')
    parser.add_argument('--block',action='append',default=[],metavar='ROOM.GATE')
    parser.add_argument('--first-bay',action='store_true',help='Skip the Shadow_23 return barrier.')
    parser.add_argument('--boat',action='store_true',help='Include conditional Bay_01 boat fares as outbound options.')
    parser.add_argument('--network',choices=['bellway','tube','sub'],action='append',default=[],
                        help='Allow an unlocked transit network. Repeat for more than one.')
    parser.add_argument('--json',action='store_true')
    parser.add_argument('--build',action='store_true')
    args=parser.parse_args()
    rooms=json.loads(load(BASE/'rooms.json'))
    graph=resolve(rooms)
    if args.build:
        print(json.dumps(export(rooms,graph),indent=2))
        return
    keys={k.lower():k for k in rooms}
    def lookup(s):
        if not s or s.lower() not in keys:parser.error(f'Unknown room {s!r}')
        return keys[s.lower()]
    src=lookup(args.source)
    at=tuple(args.at) if args.at else None
    special=json.loads(load(BASE/'special.json')) if (BASE/'special.json').exists() else {}
    layers=json.loads(load(BASE/'layers.json')) if (BASE/'layers.json').exists() else {}
    if args.network:
        if args.mode=='paired':parser.error('--network cannot be combined with --mode paired')
        travel=json.loads(load(BASE/'travel.json'))
        for system in dict.fromkeys(args.network):add_network(graph,rooms,travel,system,layers)
    if args.target:
        if args.first_bay:args.block.append('Shadow_23.right1')
        if args.boat and args.mode=='paired':parser.error('--boat cannot be combined with --mode paired')
        if args.boat:add_boats(graph,rooms,special)
        path=find_route(graph,src,lookup(args.target),at,args.mode,{s.lower() for s in args.block})
        if path is None:
            print('null' if args.json else '按当前筛选条件未找到可配对的静态路线。')
            raise SystemExit(1)
        if args.json:print(json.dumps(path,ensure_ascii=False))
        else:
            print(f'共 {len(path)} 次跨场景。仅核对静态门点，房内通道、能力、剧情和解锁状态仍需确认。')
            for e in path:
                print(f"{e['room']}.{e['name']} ({e['x']},{e['y']}) -> {e['target']}.{e['entry']} ({e['arrivalX']},{e['arrivalY']})"
                      + (' [条件项]' if not e['startup'] else '') + (' [单向配对]' if e['status']=='directed' else ''))
                if e.get('note'):print('    '+e['note'])
    else:
        room=nearby(rooms,graph,src,at,args.radius,special,layers)
        if args.json:print(json.dumps(room,ensure_ascii=False))
        else:print_room(room)


if __name__=='__main__':
    main()
