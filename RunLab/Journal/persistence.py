"""Read the scene's persistent-flag metadata. No player data are accessed."""
from survey import *
def inspect(room,refs,scripts,anchors):
    env=ex.UnityPy.load(str(scs/(room.lower()+'.bundle')))
    records={}
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        types={i:scripts.get(f.script_types[t.script_type_index].local_identifier_in_file,'') for i,t in enumerate(f.types) if t.class_id==114 and t.script_type_index>=0}
        def components(go):
            return [f.objects[r['component']['m_PathID']] for r in f.objects[go].read_typetree()['m_Component']]
        for r in refs:
            if r['script']!='EnemyDeathEffectsRegular':continue
            comps=components(r['go'])
            cfg=[]
            for co in comps:
                if types.get(co.type_id)!='PersistentBoolItem':continue
                m=co.read_typetree()
                if not m.get('dontSave') and m['m_Enabled']:cfg.append('semi' if m['itemData']['IsSemiPersistent'] else 'persistent')
            records[str(r['go'])]=','.join(sorted(set(cfg))) or 'absent'
        if room=='Bay_Island_Test':
            for o in f.objects.values():
                if types.get(o.type_id)!='HitSequence':continue
                seq=o.read_typetree()
                if f.objects[seq['m_GameObject']['m_PathID']].read_typetree()['m_Name']!='Chime Sequence':continue
                order=[]
                for x in seq['hitTargets']:
                    oid=f.objects[x['Target']['m_PathID']].read_typetree()['m_GameObject']['m_PathID']
                    r=next(r for r in anchors[room] if r['go']==oid)
                    order.append({k:r[k] for k in ['obj','x','y','go','box']}|{'hits':x['HitCount']})
                save('chimes.json',dict(room=room,sequence=order,delay=seq['sequenceCompleteDelay']))
    return records

def main():
    refs=json.loads((out/'refs.json').read_bytes())
    aux=json.loads((out/'anchors.json').read_bytes())
    scripts=ex.script_map(folder)
    found={}
    for room,rr in refs.items():
        if not any(r['script']=='EnemyDeathEffectsRegular' for r in rr):continue
        found[room]=inspect(room,rr,scripts,aux)
        gc.collect()
    save('persistent-flags.json',found)
    print('persistent flags',sum(len(r) for r in found.values()))
if __name__=='__main__':main()
