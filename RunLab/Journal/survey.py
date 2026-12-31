"""Extract local static journal references and scene coordinates. All game data are read-only."""
from pathlib import Path
from functools import lru_cache
import re, sys, gc, time, json, struct
sys.dont_write_bytecode = True
out = Path(__file__).resolve().parent
sys.path.insert(0,str(out.parent/'Atlas'))
import extract as ex
folder=ex.ROOT/'aa'/'StandaloneWindows64'
scs=folder/'scenes_scenes_scenes'
entries=json.loads((out.parent/'journal-before.json').read_bytes())['entries']
labels={e['name']:e['label'] for e in entries}

def save(name,data):
    tmp=out/(name+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    tmp.replace(out/name)

def init():
    env=ex.UnityPy.load(str(next(folder.rglob('journalrecords.bundle'))))
    rec={o.path_id:o.read_typetree() for o in env.objects if o.type.name=='MonoBehaviour'}
    ids={i:v['m_Name'] for i,v in rec.items()}
    assert {e['name']:e['want'] for e in entries}=={ids[i]:v['killsRequired'] for i,v in rec.items() if ids[i] in labels}
    related={ids[i]:[ids[j['m_PathID']] for j in v['completeOthers'] if ids[j['m_PathID']] in labels] for i,v in rec.items() if any(ids[j['m_PathID']] in labels for j in v['completeOthers'])}
    save('relations.json',related)
    return {i:n for i,n in ids.items() if n in labels},env.assets[0].name

def scan(p,scripts,ids,cab):
    env=ex.UnityPy.load(str(p))
    titles = [Path(item).stem for item in env.container if item.lower().endswith('.unity')]
    assert len(titles)==1,(p,titles)
    room=titles[0]
    spots=[]
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        objects=f.objects
        jf=next((i+1 for i,ext in enumerate(f.externals) if ext.path.endswith(cab)),None)
        names={idx:scripts.get(f.script_types[t.script_type_index].local_identifier_in_file,'') for idx,t in enumerate(f.types) if t.class_id==114 and t.script_type_index>=0}
        fields={idx:[c.m_Name for c in t.node.m_Children if 'journal' in c.m_Name.lower()] for idx,t in enumerate(f.types) if idx in names}
        selected={i for i,n in names.items() if fields[i] or n in ('HealthManager','PlayMakerFSM','ReelbugSource','SpawnQueueGroup','RespawnEnemyInScene')}
        pattern=re.compile(b'|'.join(re.escape(struct.pack('<iq',jf,j)) for j in ids)) if jf else None
        @lru_cache(None)
        def tree(i):return objects[i].read_typetree()
        @lru_cache(None)
        def chain(tid):
            t=tree(tid)
            g=tree(t['m_GameObject']['m_PathID'])
            pid=t['m_Father']['m_PathID']
            return [(t,g)]+(chain(pid) if pid else [])
        @lru_cache(None)
        def pos(oid):
            g=tree(oid)
            comps=[r['component']['m_PathID'] for r in g['m_Component']]
            seq=chain(comps[0])
            xyz=(0,0,0)
            for t,_ in seq:xyz=ex.rotate(xyz,t)
            return dict(obj=g['m_Name'],x=round(xyz[0],2),y=round(xyz[1],2),active=all(go['m_IsActive'] for _,go in seq),parent='/'.join(go['m_Name'] for _,go in reversed(seq[1:])),go=oid),comps
        for o in objects.values():
            if o.type_id not in selected:continue
            n=names[o.type_id]
            if n in ('HealthManager','RespawnEnemyInScene'):continue
            raw=o.get_raw_data()
            if not pattern:continue
            matches={ids[struct.unpack('<iq',v.group())[1]] for v in pattern.finditer(raw)}
            if not matches:continue
            if n=='PlayMakerFSM':oid=struct.unpack('<iq',raw[:12])[1]; m={}
            else:
                m=o.read_typetree()
                oid=m['m_GameObject']['m_PathID']
            if not oid:continue
            pp,comps=pos(oid)
            cn={names.get(objects[co].type_id):co for co in comps if co in objects}
            health=tree(cn['HealthManager']) if cn.get('HealthManager') else {}
            for journal in sorted(matches):
                rec=dict(room=room,name=journal,**pp,script=n)
                if m.get('awardFullJournalEntry'):rec['full']=True
                if health:rec.update(hp=health['hp'],semi=bool(health['semiPersistent']),ignore=bool(health['ignorePersistence']),respawner=bool(cn.get('RespawnEnemyInScene')))
                if n=='MaggotRegion':
                    rec.update(mask=m['mapZoneMask'],override=m['overrideActive'],amount=m['maggotJournalRecordAmount'])
                spots.append(rec)
        tree.cache_clear();chain.cache_clear();pos.cache_clear()
    return room,spots

def main():
    ids,cab=init()
    scripts=ex.script_map(folder)
    paths=sorted(scs.glob('*.bundle'),key=lambda p:(next((i for i,pr in enumerate(('bay_','coral_','shadow_','last_','greymoor_','crawl_','cradle_','bone_')) if p.stem.startswith(pr)),20),p.name))
    if len(sys.argv)>1:paths=[p for p in paths if p.stem in sys.argv[1:]]
    data={};start=time.monotonic()
    for i,p in enumerate(paths,1):
        room,spots=scan(p,scripts,ids,cab)
        data[room]=spots
        gc.collect()
        if i%25==0 or i==len(paths) or i==71:
            save('refs.json' if len(sys.argv)==1 else 'sample.json',data)
            print(i,len(paths),round(time.monotonic()-start,1),len(set(r['name'] for v in data.values() for r in v)),sum(len(r) for r in data.values()),flush=True)

if __name__=='__main__':main()
