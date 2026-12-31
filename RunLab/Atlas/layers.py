"""Survey additive scene references and locally attached activation flags, read-only."""
import collections, gc, json, time, traceback
from functools import lru_cache
from pathlib import Path
from extract import BASE,ROOT,UnityPy,rotate,script_map


def survey(path,scripts,rooms):
    env=UnityPy.load(str(path))
    name=next(Path(k).stem for k in env.container if k.lower().endswith('.unity'))
    ids={entry['id'] for rows in rooms[name].values() for entry in rows}
    layers=[]
    flags=[]
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        types={}
        for i,t in enumerate(f.types):
            if t.class_id==114 and t.script_type_index>=0:
                ty=scripts.get(f.script_types[t.script_type_index].local_identifier_in_file,'')
                if 'AdditiveLoad' in ty or ty in ('ActivateIfPlayerdataTrue','DeactivateIfPlayerdataTrue','ActivateIfPlayerdataFalse','DeactivateIfPlayerdataFalse'):
                    types[i]=ty
        if not types:continue
        objects=f.objects
        @lru_cache(None)
        def tree(oid):return objects[oid].read_typetree()
        @lru_cache(None)
        def lineage(goid):
            go=tree(goid)
            tid=go['m_Component'][0]['component']['m_PathID']
            parent=tree(tid)['m_Father']['m_PathID']
            return [goid]+(lineage(tree(parent)['m_GameObject']['m_PathID']) if parent else [])
        wanted=collections.defaultdict(list)
        if any('Playerdata' in ty for ty in types.values()):
            for uid in sorted(ids):
                for pid in lineage(uid):
                    wanted[pid].append(uid)
        for o in objects.values():
            if o.type_id not in types:continue
            ty=types[o.type_id]
            m=tree(o.path_id)
            gid=m['m_GameObject']['m_PathID']
            if not gid:continue
            if 'AdditiveLoad' in ty:
                p=(0,0,0)
                for uid in lineage(gid):
                    p=rotate(p,tree(tree(uid)['m_Component'][0]['component']['m_PathID']))
                row=dict(id=gid,name=tree(gid)['m_Name'],x=round(p[0],3),y=round(p[1],3),script=ty,
                    target=m.get('sceneNameToLoad'),alternate=m.get('altSceneNameToLoad'),
                    reposition=bool(m.get('repositionScene')),allow=m.get('doorWhiteList',[]),exclude=m.get('doorBlackList',[]))
                tests=m.get('tests') or {}
                row['fields']=[[test['FieldName'] for test in group.get('Tests',[]) if test.get('FieldName')] for group in tests.get('TestGroups',[])]
                row['questFilter']=bool(m.get('questTests'))
                layers.append(row)
            else:
                target=(m.get('objectToActivate') or m.get('objectToDeactivate') or {}).get('m_PathID') or gid
                if target not in wanted:continue
                flags.append(dict(id=target,name=tree(target)['m_Name'],script=ty,field=m.get('boolName',''),affected=wanted[target]))
        tree.cache_clear()
        lineage.cache_clear()
    return name,dict(layers=layers,flags=flags)


def main():
    rooms=json.loads((BASE/'rooms.json').read_bytes())
    folder=ROOT/'aa'/'StandaloneWindows64'
    files=sorted((folder/'scenes_scenes_scenes').glob('*.bundle'))
    files.sort(key=lambda p:0 if p.stem.startswith(('bay_','bellway','bone','tut_','mosstown_')) else 1)
    scripts=script_map(folder)
    result={}
    failures={}
    begin=time.monotonic()
    for i,p in enumerate(files,1):
        try:
            name,meta=survey(p,scripts,rooms)
            if any(meta.values()):result[name]=meta
        except Exception:
            failures[p.name]=traceback.format_exc()
            print(failures[p.name],flush=True)
            if len(failures)>3:break
        gc.collect()
        if i%100==0 or i==len(files):
            tmp=BASE/'layers.json.tmp'
            tmp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
            tmp.replace(BASE/'layers.json')
            counts={k:sum(len(row[k]) for row in result.values()) for k in ('layers','flags')}
            status=dict(scanned=i,total=len(files),counts=counts,failures=failures,elapsed=round(time.monotonic()-begin,1))
            (BASE/'layers_status.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
            print(i,counts,flush=True)
    if failures:raise SystemExit(1)


if __name__=='__main__':
    main()
