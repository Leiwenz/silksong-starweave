"""Scan the island and inland catch tables for the Plasmidia journal prerequisite."""
from survey import *
def records(file):
    env=ex.UnityPy.load(str(next(folder.rglob(file+'.bundle'))))
    return {o.path_id:o.read_typetree() for o in env.objects if o.type.name=='MonoBehaviour'}
def table():
    species=records('reelbugs')
    critters=records('reelbugreferences')
    groups=records('reelbuggroups')
    result={}
    for i,group in groups.items():
        creatures={}
        for item in group['reelbugGroup']:
            r=critters.get(item['Reelbug']['m_PathID'])
            if not r or item['Probability']<=0:continue
            j=r['collectibleItem']['m_PathID']
            if j not in species or not r['showInCollection']:continue
            key=species[j]['m_Name'].removeprefix('Reelbug ')
            creatures[key]=dict(lure=r['requiredLureType'],difficulty=r['catchDifficulty'],weight=round(item['Probability'],3))
        if creatures:result[i]=dict(group=group['m_Name'],species=creatures)
    return result
def scan(p,scripts,G):
    env=ex.UnityPy.load(str(p))
    room=next(Path(item).stem for item in env.container if item.lower().endswith('.unity'))
    points=[]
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
        for o in objects.values():
            if names.get(o.type_id) not in ('LavaBox','SurfaceWaterRegion','ReelbugSource'):continue
            m=o.read_typetree()
            if not m.get('m_Enabled') or m.get('rejectReelbugLure'):continue
            key=m['reelbugGroup']['m_PathID']
            if key not in G:continue
            oid=m['m_GameObject']['m_PathID']
            g=tree(oid);comps=[r['component']['m_PathID'] for r in g['m_Component']]
            seq=chain(comps[0])
            def pos(x,y):
                xyz=(x,y,0)
                for t,_ in seq:xyz=ex.rotate(xyz,t)
                return [round(xyz[0],2),round(xyz[1],2)]
            r=dict(room=room,obj=g['m_Name'],origin=pos(0,0),active=all(go['m_IsActive'] for _,go in seq),
                   parent='/'.join(go['m_Name'] for _,go in reversed(seq[1:])),kind=names[o.type_id],go=oid,group=G[key]['group'])
            for co in comps:
                if objects[co].type.name=='BoxCollider2D':
                    box=tree(co)
                    if not box.get('m_Enabled',True):continue
                    corners=[pos(*(box['m_Offset'][a]+t*box['m_Size'][a] for a,t in zip('xy',(i,j)))) for i in [-.5,.5] for j in [-.5,.5]]
                    xx,yy=zip(*corners);r['box']=[min(xx),min(yy),max(xx),max(yy)]
                    break
            points.append(r)
        tree.cache_clear();chain.cache_clear()
    return room,points
def main():
    scripts=ex.script_map(folder);G=table()
    save('pool-groups.json',{v['group']:v['species'] for v in G.values()})
    atlas=json.loads((out.parent/'Atlas'/'rooms.json').read_bytes())
    start=int(sys.argv[1]) if len(sys.argv)>1 else 0
    data=json.loads((out/'pools.json').read_bytes()) if start else {}
    for i,room in enumerate(atlas,1):
        if i<=start:continue
        resolved,spots=scan(scs/(room.lower().replace(' ','')+'.bundle'),scripts,G)
        assert room==resolved

        if spots:data[room]=spots
        gc.collect()
        if i%100==0 or i==len(atlas):
            save('pools.json',data)
            save('pool-status.json',dict(scanned=i,expected=len(atlas),rooms=len(data)))
            print(i,len(data),'rooms,',sum(map(len,data.values())),'pools',flush=True)
if __name__=='__main__':main()
