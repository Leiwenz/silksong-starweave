from pathlib import Path
import sys, json, os, re, collections, UnityPy
from collections import Counter, defaultdict
d=Path(os.environ["GAMEDATA"])
base=d/'StreamingAssets/aa/StandaloneWindows64'
ss=base/'scenes_scenes_scenes'
UnityPy.config.FALLBACK_UNITY_VERSION='6000.0.61f1'
import struct
def assets(f):
 env=UnityPy.load(str(next(base.rglob(f+'.bundle'))))
 return {o.path_id:o.read_typetree() for o in env.objects if o.type.name=='MonoBehaviour'}
refs=assets('reelbugreferences'); gr=assets('reelbuggroups'); t=assets('reelbugs')

import gc
from functools import lru_cache
env=UnityPy.load(str(base/'dataassetsmasterlists_assets_all.bundle'))
li=next(o.read_typetree() for o in env.objects if o.type.name=='MonoBehaviour' and b'Reelbug List' in o.get_raw_data()[:65])
roster={}
for x in li['list']:
 u=refs.get(x['m_PathID'],{})
 if u.get('showInCollection') and u.get('collectibleItem',{}).get('m_PathID') in t:
  c=t[u['collectibleItem']['m_PathID']]
  roster[c['m_Name']]=dict(id=len(roster)+1,key=c['displayName']['Key'],lure=u['requiredLureType'],tier=c['rewardTier'])
assert len(roster)==60
groups={}
for i,g in gr.items():
 group={}
 for row in g['reelbugGroup']:
  ref=refs.get(row['Reelbug']['m_PathID'],{})
  nm=t.get(ref.get('collectibleItem',{}).get('m_PathID'),{}).get('m_Name','')
  if nm in roster and row['Probability']>0:group[nm]=round(row['Probability'],5)
 if group:groups[g['m_Name']]=group
Path("fishing.json").write_text(json.dumps(dict(roster=roster,groups=groups),indent=1),encoding='utf-8')
env=UnityPy.load(str(base/'globalsettings_assets_all.bundle'))
globalGroups=next(o.read_typetree() for o in env.objects if o.type.name=='MonoBehaviour' and b'Reelbug Settings' in o.get_raw_data()[:80])['mapZoneDefaultGroups']
sig={struct.pack('<q',4484853785515430898):'shallow',struct.pack('<q',3457356589869774034):'water',struct.pack('<q',1882006008319788808):'lava'}
def get_db(path):
 raw=path.read_bytes()
 if b'reelbugGroup' not in raw:return
 del raw
 env=UnityPy.load(str(path))
 sc=Path(next(iter(env.container.keys()))).stem
 ids={o.path_id:o for o in env.objects}
 @lru_cache(None)
 def mat(i):
  if not i or i not in ids:return (1,0,0,1,0,0)
  v=ids[i].read_typetree()
  a,b,c,d,x,y=mat(v['m_Father']['m_PathID'])
  pos=v['m_LocalPosition']; rot=v['m_LocalRotation']; k=v['m_LocalScale']
  co=1-2*rot['z']**2; sn=2*rot['w']*rot['z']
  return ((a*co+c*sn)*k['x'],(b*co+d*sn)*k['x'],(c*co-a*sn)*k['y'],(d*co-b*sn)*k['y'],x+a*pos['x']+c*pos['y'],y+b*pos['x']+d*pos['y'])
 rows=[]
 zone=None
 for o in env.objects:
  if o.type.name!='MonoBehaviour' or o.byte_size>4500:continue
  u=o.read_typetree()
  if 'mapZone' in u and 'sceneType' in u:
   zone=u['mapZone'];break
 for o in env.objects:
  if o.type.name!='MonoBehaviour':continue
  typ=o.get_raw_data()[20:28]
  if typ not in sig and o.byte_size>3000:continue
  data=o.read_typetree()
  if 'reelbugGroup' not in data:continue
  if typ not in sig:print('unexpected',path.stem,data['m_Script'],flush=True);sig[typ]='other'
  p=data.get("reelbugGroup",{}).get('m_PathID',0)
  src='direct'
  if not p and zone is not None:
   p=globalGroups[zone]['m_PathID'];src='zone'
  if not p in gr:
   print('no group',path.stem,zone,p,flush=True);continue
  nm=gr[p]['m_Name']
  go=ids[data['m_GameObject']['m_PathID']].read_typetree()
  tr=go['m_Component'][0]['component']['m_PathID']
  a,b,c,d,x,y=mat(tr)
  bounds=[]
  for part in go['m_Component']:
   z=ids[part['component']['m_PathID']]
   if z.type.name!='BoxCollider2D':continue
   box=z.read_typetree()
   off=box['m_Offset'];sz=box['m_Size']
   cx=x+a*off['x']+c*off['y'];cy=y+b*off['x']+d*off['y']
   dx=(abs(a)*sz['x']+abs(c)*sz['y'])*.5;dy=(abs(b)*sz['x']+abs(d)*sz['y'])*.5
   bounds.append([round(i,1) for i in (cx-dx,cx+dx,cy+dy)])

  rows.append(dict(s=sc,bounds=bounds,zone=zone,source=src,flow=round(data.get('flowSpeed',0),1),x=round(x,1),y=round(y,1),object=go['m_Name'],active=go.get("m_IsActive"),surface=sig[typ],group=nm,reject=data.get('rejectReelbugLure',0)))
 return rows
if __name__=="__main__":
 with open('water.jsonl','w',encoding='utf-8') as f:
  for i,p in enumerate(sorted(ss.glob('*.bundle'))):
   try:
    data=get_db(p)
    if data:
     for line in data:print(json.dumps(line),file=f,flush=True)
     print(i,p.stem,len(data),flush=True)
   except Exception as e:
    print(i,p.stem,'ERROR',repr(e),flush=True)
   if i%5==0:gc.collect()
