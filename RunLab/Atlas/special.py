"""Find scripted travel endpoints and named barriers, without exporting script data."""
import collections,csv,gc,json,re,time,traceback
from functools import lru_cache
from pathlib import Path
from extract import BASE,ROOT,UnityPy,rotate,script_map

NAMES=re.compile(r'one.?way|breakable (?:wall|floor|ceiling)|secret (?:wall|door|floor|ceiling)|wall break|hidden wall|bone chest|tool chest|silk (?:spool|heart|skill)|heart piece|mask shard|mask piece|crest get shrine|silk shrine|weaver shrine|bellway machine|simple key|lock gate|steel gate|locked door|song gate|puzzle door|quest board|bench toll|toll machine',re.I)
WANT=('BayBoatbugShop','PlayMakerFSM','PersistentBoolItem','MapSceneRegion')
ACTIONS=('BeginSceneTransition','BeginSceneTransitionV2')


def trip_prices(folder):
    env=UnityPy.load(str(folder/'dataassets_assets_assets'/'dataassets'/'costs.bundle'))
    return {(f.name,o.path_id):o.read_typetree().get('value') for f in env.assets for o in f.objects.values() if o.type.name=='MonoBehaviour'}


def travel(f,m,prices):
    def cost(c):
        if c.get('m_FileID'):
            filename=f.externals[c['m_FileID']-1].path.split('/')[-1]
            return prices.get((filename,c['m_PathID']))
    def conditions(v):
        return [[(test.get('FieldName'),test.get('BoolValue')) for test in row['Tests']] for row in v.get('TestGroups',[])]
    for name,loc in m['travelLocations'].items():
        yield dict(kind='boat',location=name,target=loc['TargetScene'],entry='door_arriveByBoat',
                   cost=cost(loc['Cost']),conditions=conditions(loc['AppearCondition']),
                   altCost=cost(loc['AltCost']),altConditions=conditions(loc['AltCostCondition']))


def transitions(fsm):
    strings={s['name']:s['value'] for s in fsm['variables']['stringVariables']}
    for state in fsm['states']:
        actions=state['actionData']
        starts=actions['actionStartIndex']+[len(actions['paramName'])]
        for i,an in enumerate(actions['actionNames']):
            action=an.split('.')[-1]
            if action not in ACTIONS or not actions['actionEnabled'][i]:continue
            row=dict(kind='script',fsm=fsm['name'],state=state['name'],action=action)
            for index in range(starts[i],starts[i+1]):
                key={'scenename':'target','entrygatename':'entry'}.get(actions['paramName'][index].lower())
                if not key or actions['paramDataType'][index]!=18:continue
                s=actions['fsmStringParams'][actions['paramDataPos'][index]]
                if s['useVariable']:
                    row[key+'Var']=s['name']
                    if strings.get(s['name']):row[key+'Default']=strings[s['name']]
                else:
                    row[key]=s['value']
            yield row


def scan(path,scripts,prices):
    env=UnityPy.load(str(path))
    title=next(Path(k).stem for k in env.container if k.lower().endswith('.unity'))
    records=[]
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        objects=f.objects
        types={}
        for i,t in enumerate(f.types):
            if t.class_id==114 and t.script_type_index>=0:
                types[i]=scripts.get(f.script_types[t.script_type_index].local_identifier_in_file)
        @lru_cache(None)
        def tree(idx):return objects[idx].read_typetree()
        @lru_cache(None)
        def where(gid):
            go=tree(gid)
            tid=go['m_Component'][0]['component']['m_PathID']
            coords=(0,0,0)
            active=True
            parents=[]
            while tid:
                tr=tree(tid)
                obj=tree(tr['m_GameObject']['m_PathID'])
                active=active and obj['m_IsActive']
                parents.append(obj['m_Name'])
                coords=rotate(coords,tr)
                tid=tr['m_Father']['m_PathID']
            return dict(id=gid,name=go['m_Name'],x=round(coords[0],3),y=round(coords[1],3),
                        active=bool(active),parent='/'.join(reversed(parents[1:])))
        for obj in objects.values():
            script=types.get(obj.type_id)
            if obj.type.name=='GameObject':
                label=obj.peek_name()
                if not label or not NAMES.search(label):continue
                go=tree(obj.path_id)
                comps=[objects[c['component']['m_PathID']] for c in go['m_Component']]
                actions={types.get(c.type_id) for c in comps}
                collider=any(c.type.name.endswith('Collider2D') for c in comps)
                if not (collider or actions.intersection({'PlayMakerFSM','PersistentBoolItem','InteractEvents'})):continue
                record=dict(**where(obj.path_id),kind='object',collider=collider)
                for c in comps:
                    if types.get(c.type_id)=='PersistentBoolItem':
                        m=tree(c.path_id)
                        item=m.get('itemData',{})
                        if item.get('ID'):
                            record.update(flag=item['ID'],flagRoom=item.get('SceneName') or title,
                                          hiddenWhenSet=bool(m['disableIfActivated']))
                    if types.get(c.type_id)=='PlayMakerFSM' and b'breakable_wall' in c.get_raw_data():
                        fsm=tree(c.path_id)['fsm']
                        record['wallFSM']=fsm['name']
                records.append(record)
            elif script=='PlayMakerFSM' and b'BeginSceneTransition' in obj.get_raw_data():
                m=tree(obj.path_id)
                gid=m['m_GameObject']['m_PathID']
                if gid:
                    for entry in transitions(m['fsm']):
                        records.append(dict(**where(gid),**entry,enabled=bool(m['m_Enabled'])))
            elif script=='BayBoatbugShop':
                m=tree(obj.path_id)
                for entry in travel(f,m,prices):
                    records.append(dict(**where(m['m_GameObject']['m_PathID']),**entry))
        tree.cache_clear()
        where.cache_clear()
    return title,records


def main():
    folder=ROOT/'aa'/'StandaloneWindows64'
    files=sorted((folder/'scenes_scenes_scenes').glob('*.bundle'))
    files.sort(key=lambda p:0 if p.stem in ('aqueduct_05','shadow_23','bay_01','bay_04','bay_05') else 1 if p.stem.startswith(('bay_','bone','tut_','mosstown_')) else 2)
    rooms=json.loads((BASE/'rooms.json').read_bytes())
    scripts=script_map(folder)
    prices=trip_prices(folder)
    records={}
    failures={}
    begin=time.monotonic()
    for i,path in enumerate(files,1):
        try:
            title,rows=scan(path,scripts,prices)
            for row in rows:
                if row['kind'] in ('script','boat'):
                    row['matched']=any(t['name']==row.get('entry') for t in rooms.get(row.get('target'),{}).get('gates',[]))
            if rows:records[title]=rows
        except Exception:
            failures[path.name]=traceback.format_exc()
            print(failures[path.name],flush=True)
            if len(failures)>5:break
        gc.collect()
        if i in (5,75) or i%100==0 or i==len(files):
            tmp=BASE/'special.json.tmp'
            tmp.write_text(json.dumps(records,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
            tmp.replace(BASE/'special.json')
            flat=[dict(room=room,**r) for room,entries in records.items() for r in entries]
            report=dict(scanned=i,total=len(files),counts=collections.Counter(r['kind'] for r in flat),failures=failures,elapsed=round(time.monotonic()-begin,1))
            (BASE/'special_status.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(i,report['counts'],flush=True)
    with (BASE/'special.csv').open('w',newline='',encoding='utf-8-sig') as fp:
        writer=csv.DictWriter(fp,fieldnames=list(dict.fromkeys(k for row in flat for k in row)))
        writer.writeheader()
        writer.writerows(flat)
    if failures:raise SystemExit(1)


if __name__=='__main__':
    main()
