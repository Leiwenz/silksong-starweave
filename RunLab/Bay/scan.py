from pathlib import Path
import sys, json, os, re, collections, UnityPy
from collections import Counter, defaultdict
d=Path(os.environ["GAMEDATA"])
base=d/'StreamingAssets/aa/StandaloneWindows64'
ss=base/'scenes_scenes_scenes'
UnityPy.config.FALLBACK_UNITY_VERSION='6000.0.61f1'
import math,gc
from functools import lru_cache
def room(path):
 env=UnityPy.load(str(path))
 sc=Path(next(iter(env.container.keys()))).stem
 ids={o.path_id:o for o in env.objects}
 names={};trs={};got={};keys={}; pts=[];ofs={};modes={}
 for o in env.objects:
  if o.type.name=='GameObject':
   g=o.read_typetree()
   names[o.path_id]=g['m_Name']
   if g['m_Component']: got[o.path_id]=g['m_Component'][0]['component']['m_PathID']
 @lru_cache(None)
 def mat(i):
  if not i or i not in ids: return (1,0,0,1,0,0)
  v=ids[i].read_typetree()
  a,b,c,d,x,y=mat(v['m_Father']['m_PathID'])
  pos=v['m_LocalPosition']; rot=v['m_LocalRotation']; k=v['m_LocalScale']
  co=1-2*rot['z']**2; sn=2*rot['w']*rot['z']
  return ((a*co+c*sn)*k['x'],(b*co+d*sn)*k['x'],(c*co-a*sn)*k['y'],(d*co-b*sn)*k['y'],x+a*pos['x']+c*pos['y'],y+b*pos['x']+d*pos['y'])
 def coord(i):
  x,y=mat(got.get(i))[-2:]
  return [round(x,1),round(y,1)]
 for o in env.objects:
  if o.type.name!='MonoBehaviour':continue
  raw=o.get_raw_data()
  if not re.search(rb'(?i)bay_|aqueduct_|scourer|diver|seafarer|plasmidia|fishing|fishspot|reelbug|angler|linecast|telescope|spyglass|reach.*?gamo|key|fish_|lodestone|magnet|lightningbulb|locket|^.{2}.\x00\x00\x00\x00\x00',raw[:130000]) and len(raw)>750:continue
  if len(raw)>260000:continue
  try:t=o.read_typetree()
  except:continue
  g=t.get('m_GameObject',{}).get('m_PathID',0)
  if g not in names:continue
  n=names[g]
  if 'targetScene' in t and t.get('targetScene'):
   pts.append([n,t['targetScene'],t['entryPoint'],*coord(g)])
  if 'sceneNameToLoad' in t:
   modes[n]=[t.get('sceneNameToLoad'),t.get('altSceneNameToLoad')]
  if 'travelLocations' in t:
   modes[n]={k:v.get('TargetScene','') for k,v in t['travelLocations'].items()}
  if b'Bay_' in raw or b'BAY_' in raw or b'angler' in raw.lower() or b'fish' in raw.lower() or b'seafarer' in raw.lower() or b'Reelbug' in raw:
   words=sorted(set(u.decode() for u in re.findall(rb'(?i)\b(?:bay_[a-z0-9_]+|(?:get|got|seen|defeated|completed|has|met|unlocked|discovered|pickedup)[a-z0-9_]*(?:bay|seafarer|lightningbulb|location|fishing|fisher|reelbug|angler|magnet|mansion|pirate|raft|lodestone|telescope|spyglass|submersible|treasureisland|ship)[a-z0-9_]*|(?:fishing|reelbug|angler|fish)_[a-z0-9_]+)\b',raw) if not re.search(rb'(?i)achieve|defeat_angel|defeat_blueblood|bay_get_',u)))
   if words:
    keys[str(g)]=[n,*coord(g),sorted(set(keys.get(str(g),[0,0,0,[]])[3]+words))]
  if any('fish' in k.lower() or 'lure' in k.lower() for k in t) and len(str(t))<20000:
   ofs[str(g)]=[n,*coord(g),{k:v for k,v in t.items() if 'fish' in k.lower() or 'lure' in k.lower()}]
 pattern=r'(?i)bench|^rest|^door|^gate|^therm|^quest|trap door|^telescope|telescope inter|^spyglass|^key|^switch|^generator|^ward|^aqueduct|^bay |^fishing|^fish |^boss |^battle |^map |^simple|inspect$|^arena|^boss$|^elevator|^lift|^submersible|^interact|^shrine|^lightning|^reel|^wish|^item|^collect|^npc|^shakra|^sailor|^pickup|^helm|^blueblood|^angel|^treasure|^dread|^deep |^memory|^meego|^rail|^door|breakable wall|secret wall|^fall floor|^lookout|^boat|^cage|^lever|^engine|^locked|^top[0-9]|^left[0-9]|^right[0-9]|^bot[0-9]'
 uniq=Counter(names.values())
 objects=[[n,*coord(i)] for i,n in names.items() if re.search(pattern,n) and uniq[n]<=12]
 return dict(sc=sc,pts=pts,objects=objects,keys=list(keys.values()),modes=modes,fish=list(ofs.values()))
if __name__=='__main__':
 files=[*(ss.glob('bay_*.bundle')),*(ss.glob('aqueduct_*.bundle')),*(ss.glob('bellway_aqueduct.bundle')),*(ss.glob('*seafarer*.bundle'))] if len(sys.argv)==1 else [ss/(n.lower()+'.bundle') for n in sys.argv[1:]]
 with Path('rooms.jsonl').open('w' if len(sys.argv)==1 else 'a',encoding='utf8') as f:
  for file in files:
   try:
    data=room(file)
    print(data['sc'],len(data['objects']),len(data['pts']),len(data['fish']),flush=True)
    print(json.dumps(data,ensure_ascii=False),file=f,flush=True)
   except Exception as e:print(file.name,repr(e),flush=True)
   gc.collect()
