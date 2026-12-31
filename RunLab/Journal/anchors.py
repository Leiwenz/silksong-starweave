"""Locate spawners and objective anchors where an actor's transform is transient."""
from survey import *

def scan(p,scripts):
    env=ex.UnityPy.load(str(p))
    room=next(Path(item).stem for item in env.container if item.lower().endswith('.unity'))
    recs=[]
    wanted=re.compile(rb'(?i)(craw_court_summons_pin|chime [ABCD]|cog_lever_[123]|Surface Water Region Normal|Surface Water Region \([34]\)|Health Cocoon|Dustroach Pollywog Spawner|Centipede Trap Node|Blue Angel$|^Angel$|Blue Angel\x00|^Boss Scene$|Surface Water Region Boss|Boss Scene Loader|Bay Pirate Boss|Brig Key|Lure Collectables|No Plasmium|bay_mansion_key_gate|Crow Summons|Craw Summons|Crow Court|Crowcourt|Crow Juror|Craw Juror|bay fort lock|Bay Smeebug|Reel Point|Bay Boatbug Game Pre|Tavern Lookout NPC|Collectable Item Pickup Fishing Hook|Gull Attack Control|Bay Gull Huge|Bay Pirate Hulk Kelp|Mansion Attendant|Bay Mansion Lock|Hermit Man|Bay Boss Bell|Pirate Riddle|Telescope|Inspect Region Battle Start|Boss Yank|Sea Control|Lodestone|Lure Pickup|Collectable Item Pickup Lure|Blue Whale Boss|Plasmium Lure|telescope poo|Bay Cave Tracking Inspect Override|Fort Door|Fort Key|Oyster|tavern bartender|Reelbug Board|Bay Mansion Key|Bay Health)')
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        objects=f.objects
        names={idx:scripts.get(f.script_types[t.script_type_index].local_identifier_in_file,'') for idx,t in enumerate(f.types) if t.class_id==114 and t.script_type_index>=0}
        @lru_cache(None)
        def tree(i):return objects[i].read_typetree()
        @lru_cache(None)
        def chain(tid):
            t=tree(tid)
            g=tree(t['m_GameObject']['m_PathID'])
            pid=t['m_Father']['m_PathID']
            return [(t,g)]+(chain(pid) if pid else [])
        for oid,o in objects.items():
            if o.type.name!='GameObject':continue
            if not wanted.search(o.get_raw_data()) or b"poo_0001" in o.get_raw_data():continue
            g=tree(oid);comps=[r['component']['m_PathID'] for r in g['m_Component']]
            seq=chain(comps[0]);xyz=(0,0,0)
            for t,_ in seq:xyz=ex.rotate(xyz,t)
            r=dict(room=room,obj=g['m_Name'],x=round(xyz[0],2),y=round(xyz[1],2),active=all(go['m_IsActive'] for _,go in seq),
                   parent='/'.join(go['m_Name'] for _,go in reversed(seq[1:])),go=oid)
            cn={names.get(objects[co].type_id):co for co in comps if co in objects}
            if 'HealthCocoon' in cn:
                m=tree(cn['HealthCocoon'])
                r['cocoon']={k:v for k,v in m.items() if type(v) in (int,float,str)}
            if any('Collider2D' in objects[co].type.name for co in comps):
                for co in comps:
                    if objects[co].type.name=='BoxCollider2D':
                        box=tree(co)
                        corners=[]
                        for i in [-.5,.5]:
                            for j in [-.5,.5]:
                                xyz=tuple(box['m_Offset'][a]+t*box['m_Size'][a] for a,t in zip('xy',(i,j)))+(0,)
                                for t,_ in seq:xyz=ex.rotate(xyz,t)
                                corners.append(xyz[:2])
                        xx,yy=zip(*corners);r['box']=[round(v,2) for v in [min(xx),min(yy),max(xx),max(yy)]]
            recs.append(r)
        tree.cache_clear();chain.cache_clear()
    return room,recs

def main():
    scripts=ex.script_map(folder)
    atlas=json.loads((out.parent/'Atlas'/'rooms.json').read_bytes())
    data={}
    for room,contents in atlas.items():
        if room.startswith(('Bay_','Crawl_','Bonegrave','Shadow_13','Cradle_Destroyed_Challenge_01','Room_CrowCourt','Greymoor_15')) or any(r['kind']=='bench' for r in contents['points']):
            room,recs=scan(scs/(room.lower()+'.bundle'),scripts)
            if recs:data[room]=recs
            gc.collect()
    save('anchors.json',data)
    print(len(data),'rooms,',sum(map(len,data.values())),'anchors')

if __name__=='__main__':main()
