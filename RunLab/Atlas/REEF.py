"""Read-only 33502 survey of chimes, non-bouncing spikes and saved traversal evidence."""
import csv
import itertools
import json
import sys
from pathlib import Path
from platforms import BASE, load_unity


def shape(data, point):
    offset=data['m_Offset']
    if 'm_Points' in data:
        ring=[(p['x'],p['y']) for contour in data['m_Points']['m_Paths'] for p in contour]
    else:
        u,v=data['m_Size']['x']/2,data['m_Size']['y']/2
        ring=[(x,y) for x in (-u,u) for y in (-v,v)]
    xs,ys=zip(*(point(x+offset['x'],y+offset['y']) for x,y in ring))
    return [min(xs),min(ys),max(xs),max(ys)]


def survey():
    folder,unity,rotate,scripts=load_unity()
    env=unity.load(str(folder/'scenes_scenes_scenes'/'bay_island_test.bundle'))
    f=max(env.assets,key=lambda x:len(x.objects))

    def obj(i):return f.objects[i].read_typetree()

    def kind(c):
        if c.type.name!='MonoBehaviour':return c.type.name
        index=f.script_types[c.serialized_type.script_type_index].local_identifier_in_file
        return scripts.get(index)

    def components(g):
        return {kind(f.objects[item['component']['m_PathID']]):f.objects[item['component']['m_PathID']]
                for item in g['m_Component']}

    def point(g,x=0,y=0):
        v=(x,y,0.)
        tid=g['m_Component'][0]['component']['m_PathID']
        while tid:
            tr=obj(tid)
            v=rotate(v,tr)
            tid=tr['m_Father']['m_PathID']
        return tuple(round(a,3) for a in v[:2])

    seq=next(o.read_typetree() for o in f.objects.values() if kind(o)=='HitSequence')
    result=dict(chimes=[],completionDelay=seq['sequenceCompleteDelay'],pods=[],spikes=[])
    for target in seq['hitTargets']:
        hit=obj(target['Target']['m_PathID'])
        g=obj(hit['m_GameObject']['m_PathID'])
        coll=components(g)['BoxCollider2D'].read_typetree()
        result['chimes'].append(dict(name=g['m_Name'],count=target['HitCount'],anchor=point(g),
                                    hitbox=shape(coll,lambda x,y:point(g,x,y))))
    for record in f.objects.values():
        if record.type.name!='GameObject':continue
        name=record.peek_name()
        if name=='Pod':
            g=record.read_typetree()
            if 'BouncePod' in components(g):result['pods'].append(point(g))
        if not name or not name.startswith('Spike Collider'):continue
        g=record.read_typetree()
        x,y=point(g)
        if not 525<x<610:continue
        pieces=components(g)
        coll=pieces['PolygonCollider2D'].read_typetree()
        nb=pieces.get('NonBouncer')
        disabled=bool(nb and nb.read_typetree()['active'] and nb.read_typetree()['m_Enabled'])
        result['spikes'].append(dict(name=name,bounds=shape(coll,lambda x,y:point(g,x,y)),nonBouncer=disabled))
    result['spikes'].sort(key=lambda r:r['bounds'][0])
    result['pods'].sort()
    assert [(r['name'][-1],r['count']) for r in result['chimes']]==[('A',2),('B',3),('C',1),('D',1)]
    assert all(r['nonBouncer'] for r in result['spikes'] if r['bounds'][1]>25)
    return result


def saved_evidence(path):
    with path.open(encoding='utf-8-sig',newline='') as file:
        rows=list(csv.DictReader(file))
    def loc(r):
        return [float(r['x']),float(r['y'])]
    groups=[]
    for key,items in itertools.groupby(rows,key=lambda r:r['key']):
        part=list(items)
        groups.append(dict(startMs=int(part[0]['ms']),keys=key or '-',position=loc(part[0])))
    return dict(start=loc(rows[0]),end=loc(rows[-1]),peak=max(float(r['y']) for r in rows),
                hpStart=int(rows[0]['hp']),hpEnd=int(rows[-1]['hp']),hpMin=min(int(r['hp']) for r in rows),
                wallContacts=[loc(r) for r in rows if 'W' in r['flags']][:5],firstKeys=groups)


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    data=survey()
    data['savedTraversals']={}
    for name in ('reef-wall','reef-b1','reef-b2'):
        path=BASE.parent/'proof'/'live'/(name+'.csv')
        if path.is_file():data['savedTraversals'][name]=saved_evidence(path)
    print(json.dumps(data,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
