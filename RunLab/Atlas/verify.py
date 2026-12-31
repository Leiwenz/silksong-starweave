"""Independent consistency checks against the pinned local 33502 survey."""
from pathlib import Path
import collections,csv,json,math
from atlas import BASE, resolve, find_route, nearby, add_network, add_boats


def read(name):
    return json.loads((BASE/(name+'.json')).read_bytes())


def count_csv(name):
    with (BASE/(name+'.csv')).open(encoding='utf-8-sig',newline='') as fp:
        return sum(1 for _ in csv.DictReader(fp))


def main():
    rooms,graph,travel,special,layers=map(read,('rooms','graph','travel','special','layers'))
    assert read('status')['revision']=='33502'
    for report in ('status','terrain_status','special_status','layers_status'):
        s=read(report)
        assert s['scanned']==s['total']==len(rooms)==662 and not s['failures'],(report,s)
    assert graph==resolve(rooms)
    assert {p.stem for p in (BASE/'terrain').glob('*.json')}==set(rooms)
    checked=collections.Counter()
    states=collections.Counter()
    for room,data in rooms.items():
        terrain=read('terrain/'+room)
        assert len(data['gates'])==len(graph[room])
        for g,edge in zip(data['gates'],graph[room]):
            checked['gates']+=1
            states[edge['status']]+=1
            assert g['id']==edge['id'] and g['target']==edge['target']
            for a in edge['arrivals']:
                assert any(t['name']==g['entry'] and t['id']==a['id'] and (a['x'],a['y'])==(t['x'],t['y'])
                           for t in rooms[g['target']]['gates'])
            if edge['status']=='paired':
                assert any(t['name']==g['entry'] and t['target']==room and t['entry']==g['name']
                           for t in rooms[g['target']]['gates'])
            if g.get('box'):
                x,y,u,v=g['box']
                assert x<=u and y<=v
        for key in ('floors','ceilings'):
            for l,r,h in terrain[key]:
                assert l<r and all(math.isfinite(t) for t in (l,r,h))
                checked[key]+=1
        for key in ('markers','obstacles'):
            checked[key]+=len(terrain[key])
        checked['points']+=len(data['points'])
        checked['benchRooms']+=any(p['kind']=='bench' for p in data['points'])
        for row in data['gates']+data['points']+terrain['markers']+special.get(room,[]):
            assert math.isfinite(row['x']) and math.isfinite(row['y'])
        for flag in layers.get(room,{}).get('flags',[]):
            assert set(flag['affected'])<={m['id'] for group in data.values() for m in group}
    assert states=={'paired':1555,'directed':54,'dynamic':45,'no_target':108,'missing_gate':3,'missing_room':3}
    assert checked['gates']==count_csv('gates')==count_csv('links')==1768
    assert checked['points']==count_csv('points')==2545
    assert sum(map(len,special.values()))==count_csv('special')
    assert sum(map(len,travel.values()))==count_csv('travel')
    assert {s:len({p['room'] for p in travel[s]}) for s in travel}=={'bellway':12,'tube':7,'sub':13}
    assert len([p for p in special['Bay_01'] if p['kind']=='boat' and p['matched']])==8
    assert [g['x'] for g in rooms['Bay_01']['gates'] if g['name']=='door1']==[131.21,131.21]
    assert [r['target'] for r in find_route(graph,'Aqueduct_05','Bay_01')]==['Bay_05','Bay_02','Bay_01']
    assert [r['target'] for r in find_route(graph,'Shadow_23','Bay_01')]==['Bay_04','Bay_03','Bay_01']
    assert find_route(graph,'Bay_Submersible','Bay_01') is None
    first=find_route(graph,'Bonetown','Bay_01',blocked={'shadow_23.right1'})
    assert first and first[-3]['room']=='Aqueduct_05'
    info=nearby(rooms,graph,'Tut_01',(48,6.568),15,special,layers)
    assert any(m.get('item')=='Rosary_Set_Frayed' for m in info['markers'])
    assert [23,62,3] in info['floors']
    for sys,n in [('bellway',12),('tube',7),('sub',13)]:
        extra=resolve(rooms)
        add_network(extra,rooms,travel,sys,layers)
        assert sum(e['status']==sys for edges in extra.values() for e in edges)==(n if sys=='sub' else n*(n-1))
    add_boats(graph,rooms,special)
    trip=find_route(graph,'Bay_01','Bay_Island_Clam')
    assert len(trip)==1 and trip[0]['status']=='boat' and trip[0]['cost']==30
    print(json.dumps(dict(valid=True,rooms=len(rooms),checked=checked,states=states),indent=2))


if __name__=='__main__':
    main()
