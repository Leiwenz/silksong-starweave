"""Read-only survey of locally installed Silksong scenes. No assets are exported."""
import argparse, csv, gc, json, sys, time, warnings, traceback
from collections import Counter
from functools import lru_cache
from pathlib import Path
import os

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / '.libs'))
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '6000.0.61f1'
GAME = Path(os.environ.get('SILKSONG_GAME_ROOT') or BASE/'game')
ROOT = GAME / 'Hollow Knight Silksong_Data' / 'StreamingAssets'
warnings.filterwarnings('ignore', message='.*fallback.*')

GROUPS = {
    'bench':'RestBench BellBench',
    'spawn':'RespawnMarker',
    'switch':'JoinedLevers Lever Lever_tk2d ItemReceptacle BellShrineGateLock DialDoorBridge',
    'gate':'Gate InspectDoor SongGateStringControl Trapdoor',
    'loot':'CollectableItemPickup CollectableRelic CollectableItemGrower GenericPickup PlayerDataCollectable PrefabCollectable CorpseItems CogCorpseItem',
    'shop':'ShopOwner SimpleQuestsShopOwner BayBoatbugShop',
    'npc':'BasicNPC PlayMakerNPC NPCEncounterStateController RandomSpeechNPC',
    'quest':'QuestBoardInteractable SteelSoulQuestSpot QuestRewardHolder',
    'travel':'StagTravel',
    'interact':'InteractEvents',
    'transition':'TransitionPoint',
    'condition':'DoorTargetCondition',
}
CATS = {name: cat for cat, names in GROUPS.items() for name in names.split()}


def rotate(p, t):
    r = t['m_LocalRotation']
    a,b,c,d = (r[k] for k in 'xyzw')
    x,y,z = (v*t['m_LocalScale'][k] for k,v in zip('xyz', p))
    u,v,w = 2*(b*z-c*y),2*(c*x-a*z),2*(a*y-b*x)
    pos = t['m_LocalPosition']
    return (pos['x']+x+d*u+b*w-c*v, pos['y']+y+d*v+c*u-a*w, pos['z']+z+d*w+a*v-b*u)


def script_map(folder):
    source = next(folder.glob('*_monoscripts.bundle'))
    env = UnityPy.load(str(source))
    return {obj.path_id:obj.read_typetree()['m_ClassName'] for obj in env.objects if obj.type.name=='MonoScript'}


def parse_scene(path, scripts):
    env = UnityPy.load(str(path))
    titles = [Path(item).stem for item in env.container if item.lower().endswith('.unity')]
    assert len(titles)==1, (path.name, titles)
    gates, points = [], []
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):
            continue
        objects = f.objects
        @lru_cache(None)
        def tree(i):
            return objects[i].read_typetree()
        @lru_cache(None)
        def chain(tid):
            t = tree(tid)
            go = tree(t['m_GameObject']['m_PathID'])
            pid = t['m_Father']['m_PathID']
            return [(t,go)] + (chain(pid) if pid else [])
        def world(transforms,x=0,y=0):
            p = (x,y,0)
            for t,_ in transforms:
                p = rotate(p,t)
            return tuple(round(v,3) for v in p[:2])
        selected = {}
        for idx, ty in enumerate(f.types):
            if ty.class_id != 114 or ty.script_type_index<0:
                continue
            sid = f.script_types[ty.script_type_index].local_identifier_in_file
            name = scripts.get(sid)
            fields = {ch.m_Name for ch in ty.node.m_Children}
            if name in CATS or 'interactLabel' in fields:
                selected[idx] = (name or str(sid),CATS.get(name,'interact'))
            if name=='TransitionPoint':
                assert {'targetScene','entryPoint'} <= fields
        for obj in objects.values():
            if obj.type_id not in selected:
                continue
            name,category = selected[obj.type_id]
            m = obj.read_typetree()
            oid = m['m_GameObject']['m_PathID']
            if not oid:
                continue
            go = tree(oid)
            components = [ref['component']['m_PathID'] for ref in go['m_Component']]
            transforms = chain(components[0])
            x,y = world(transforms)
            rec = dict(name=go['m_Name'],x=x,y=y,active=all(g['m_IsActive'] for _,g in transforms),
                       enabled=bool(m['m_Enabled']),id=oid,
                       parent='/'.join(g['m_Name'] for _,g in reversed(transforms[1:])))
            if name=='TransitionPoint':
                rec.update(target=m['targetScene'],entry=m['entryPoint'],door=bool(m['isADoor']),inactive=bool(m['isInactive']),
                           dx=round(m['entryOffset']['x'],3),dy=round(m['entryOffset']['y'],3))
                for c in components:
                    if objects[c].type.name=='BoxCollider2D':
                        box = tree(c)
                        sx,sy = (box['m_Size'][k]/2 for k in 'xy')
                        ox,oy = (box['m_Offset'][k] for k in 'xy')
                        xx,yy = zip(*(world(transforms,ox+i,oy+j) for i in [-sx,sx] for j in [-sy,sy]))
                        rec.update(box=[min(xx),min(yy),max(xx),max(yy)],collider=bool(box['m_Enabled']))
                        break
                gates.append(rec)
            else:
                rec.update(kind=category,script=name)
                for k in ('promptLabel','playerDataBool','setPlayerDataBool','targetScene','entryPoint'):
                    if m.get(k) and isinstance(m[k],str):
                        rec[k]=m[k]
                points.append(rec)
        tree.cache_clear()
        chain.cache_clear()
    order = lambda d:(d['x'],d['y'],d['name'],d['id'])
    return titles[0],dict(gates=sorted(gates,key=order),points=sorted(points,key=order))


def save(rooms, out):
    snapshot = out / 'rooms.json.tmp'
    snapshot.write_text(json.dumps(rooms,ensure_ascii=False,separators=(',',':')), encoding='utf-8')
    snapshot.replace(out / 'rooms.json')
    for group in ['gates','points']:
        rows = [dict(room=k,**entry) for k,val in rooms.items() for entry in val[group]]
        if not rows: continue
        snapshot = out / (group+'.csv.tmp')
        with snapshot.open('w', encoding='utf-8-sig',newline='') as fp:
            writer = csv.DictWriter(fp, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
            writer.writeheader()
            writer.writerows(rows)
        snapshot.replace(out / (group+'.csv'))


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--assets',type=Path,default=ROOT)
    ap.add_argument('--only',nargs='+')
    args=ap.parse_args()
    folder = args.assets/'aa'/'StandaloneWindows64'
    revision = json.loads((args.assets/'BuildMetadata.json').read_bytes())['revision']
    scripts = script_map(folder)
    files = sorted((folder/'scenes_scenes_scenes').glob('*.bundle'))
    def priority(p):
        return next((i for i,s in enumerate(['tut_','mosstown_','bonetown','bay_','bone','bellway']) if p.stem.startswith(s)),6)
    files.sort(key=priority)
    out=BASE
    if args.only:
        names={n.lower() for n in args.only}
        files=[p for p in files if p.stem in names]
        out=BASE/'sample'
        out.mkdir(exist_ok=True)
    assert files and scripts
    start=time.monotonic()
    rooms={}
    failures={}
    for i,path in enumerate(files,1):
        try:
            name,data=parse_scene(path,scripts)
            assert name not in rooms
            rooms[name]=data
        except Exception:
            failures[path.name]=traceback.format_exc()
            print(path.name,failures[path.name],flush=True)
            if len(failures)>6: break
        gc.collect()
        if i in [1,6,12] or i%25==0 or i==len(files):
            save(rooms,out)
            report=dict(revision=revision,unity=UnityPy.config.FALLBACK_UNITY_VERSION,unitypy=UnityPy.__version__,
                scanned=i,total=len(files),rooms=len(rooms),gates=sum(len(r['gates']) for r in rooms.values()),
                points=sum(len(r['points']) for r in rooms.values()),elapsed=round(time.monotonic()-start,1),failures=failures)
            (out/'status.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(report,flush=True)
    if failures: raise SystemExit(1)


if __name__=='__main__':
    main()
