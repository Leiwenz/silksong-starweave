"""Derive navigation hints from collision metadata and object component names only."""
import argparse, collections, gc, json, time, traceback
from pathlib import Path
from functools import lru_cache
from extract import BASE, ROOT, UnityPy, rotate, script_map


def inventory(folder):
    names={}
    for p in (folder/'dataassets_assets_assets'/'dataassets'/'collectables').glob('*.bundle'):
        env=UnityPy.load(str(p))
        for f in env.assets:
            for obj in f.objects.values():
                if obj.type.name=='MonoBehaviour':
                    m=obj.read_typetree()
                    if m.get('m_Name'):
                        names[f.name,obj.path_id]=m['m_Name']
    return names


def merge_segments(signed):
    """Subtract shared boundaries of adjacent chunks, retaining maximal exposed spans."""
    above,below=[],[]
    for y,changes in sorted(signed.items()):
        winding=0
        start=None
        for x,change in sorted(changes.items()):
            new=winding+change
            if (new>0)-(new<0)!=(winding>0)-(winding<0):
                if winding:
                    (above if winding>0 else below).append([start,x,y])
                start=x
            winding=new
        assert winding==0
    return above,below


def inspect(path,scripts,items):
    env=UnityPy.load(str(path))
    title=next(Path(k).stem for k in env.container if k.lower().endswith('.unity'))
    horizontal=collections.defaultdict(collections.Counter)
    obstacles=[]
    markers=[]
    stats=collections.Counter()
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        objects=f.objects
        @lru_cache(None)
        def tree(idx):
            return objects[idx].read_typetree()
        @lru_cache(None)
        def chain(tid):
            tr=tree(tid)
            go=tree(tr['m_GameObject']['m_PathID'])
            pid=tr['m_Father']['m_PathID']
            return [(tr,go)] + (chain(pid) if pid else [])
        def world(x=0,y=0):
            v=(x,y,0)
            for tr,_ in transforms:
                v=rotate(v,tr)
            return tuple(round(u,3) for u in v[:2])
        wanted={'DamageHero':'damage','HealthManager':'health','TreasureTrackerItemProxy':'treasure',
            'CollectableItemPickup':'pickup','HazardRespawnMarker':'hazardRespawn','BellBench':'bench',
            'MapSceneRegion':'mapRegion','Bouncer':'bounce','DoorTargetCondition':'gateCondition'}
        selected={}
        for idx,ty in enumerate(f.types):
            if ty.class_id!=114 or ty.script_type_index<0:continue
            sid=f.script_types[ty.script_type_index].local_identifier_in_file
            script=scripts.get(sid)
            if script in wanted:selected[idx]=script
        for obj in objects.values():
            kind=obj.type.name
            script=selected.get(obj.type_id)
            if not script and kind not in ('EdgeCollider2D','BoxCollider2D','PolygonCollider2D','CircleCollider2D','CapsuleCollider2D'):continue
            data=obj.read_typetree()
            gid=data['m_GameObject']['m_PathID']
            if not gid:continue
            go=tree(gid)
            label=go['m_Name']
            if not script and (go['m_Layer'] not in (8,25,28) or data['m_IsTrigger']):continue
            transforms=chain(go['m_Component'][0]['component']['m_PathID'])
            active=all(g['m_IsActive'] for _,g in transforms) and bool(data['m_Enabled'])
            if script:
                x,y=world()
                mark=dict(kind=wanted[script],name=label,id=gid,x=x,y=y,active=active)
                if script=='CollectableItemPickup':
                    ref=data.get('item') or {}
                    if ref.get('m_FileID'):
                        asset=f.externals[ref['m_FileID']-1].path.split('/')[-1]
                        mark['item']=items.get((asset,ref['m_PathID']))
                for key in ('hp','damageDealt','hazardType','enemyType','targetScene','entryPoint','mapZone'):
                    if isinstance(data.get(key),(str,float,int)):mark[key]=data[key]
                markers.append(mark)
                continue
            ox,oy=(data['m_Offset'][axis] for axis in 'xy')
            if kind=='EdgeCollider2D' and label.startswith('Chunk ') and go['m_Layer']==8:
                pts=[world(p['x']+ox,p['y']+oy) for p in data['m_Points']]
                if not active:
                    stats['inactiveChunks']+=1
                    continue
                if len(pts)<4 or pts[0]!=pts[-1]:
                    stats['openChunks']+=1
                    continue
                area=sum(x*b-y*a for (x,y),(a,b) in zip(pts,pts[1:]))
                stats['chunks']+=1
                if area<0:stats['negativeWinding']+=1
                for (x,y),(a,b) in zip(pts,pts[1:]):
                    if y!=b:
                        if x!=a:stats['slopes']+=1
                        continue
                    horizontal[y][a]+=1
                    horizontal[y][x]-=1
                continue
            if kind=='BoxCollider2D':
                sx,sy=(data['m_Size'][k]/2 for k in 'xy')
                pts=[world(ox+u,oy+v) for u,v in ((-sx,-sy),(sx,-sy),(sx,sy),(-sx,sy))]
                typ='box' if pts[0][1]==pts[1][1] or pts[0][0]==pts[1][0] else 'tilted'
            elif kind=='PolygonCollider2D':
                pts=[world(p['x']+ox,p['y']+oy) for ring in data['m_Points']['m_Paths'] for p in ring]
                typ='polygon'
            elif kind=='EdgeCollider2D':
                pts=[world(p['x']+ox,p['y']+oy) for p in data['m_Points']]
                typ='edge'
            else:
                stats['otherShapes']+=1
                continue
            if pts:
                xx,yy=zip(*pts)
                obstacles.append(dict(name=label,id=gid,active=active,layer=go['m_Layer'],shape=typ,
                    bounds=[min(xx),min(yy),max(xx),max(yy)]))
        tree.cache_clear()
        chain.cache_clear()
    floors,ceilings=merge_segments(horizontal)
    return title,dict(floors=floors,ceilings=ceilings,obstacles=obstacles,markers=markers,stats=dict(stats))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--assets',type=Path,default=ROOT)
    parser.add_argument('--only',nargs='+')
    args=parser.parse_args()
    folder=args.assets/'aa'/'StandaloneWindows64'
    scenes=folder/'scenes_scenes_scenes'
    out=BASE/'terrain'
    out.mkdir(exist_ok=True)
    scripts=script_map(folder)
    items=inventory(folder)
    files=sorted(scenes.glob('*.bundle'))
    priority=['tut_','mosstown_','bonetown','bay_','bone','bellway']
    files.sort(key=lambda p:next((i for i,pref in enumerate(priority) if p.stem.startswith(pref)),len(priority)))
    if args.only:files=[p for p in files if p.stem in {n.lower() for n in args.only}]
    begin=time.monotonic()
    counts=collections.Counter()
    failures={}
    for i,path in enumerate(files,1):
        try:
            name,t=inspect(path,scripts,items)
            tmp=out/(name+'.tmp')
            tmp.write_text(json.dumps(t,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
            tmp.replace(out/(name+'.json'))
            counts.update(t['stats'])
            counts.update({k:len(v) for k,v in t.items() if k!='stats'})
        except Exception:
            failures[path.name]=traceback.format_exc()
            print(failures[path.name],flush=True)
            if len(failures)>4:break
        gc.collect()
        if not args.only and (i%25==0 or i==len(files)):
            status=dict(scanned=i,total=len(files),counts=dict(counts),failures=failures,elapsed=round(time.monotonic()-begin,1))
            (BASE/'terrain_status.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
            print(i,counts,flush=True)
    if failures:raise SystemExit(1)


if __name__=='__main__':
    main()
