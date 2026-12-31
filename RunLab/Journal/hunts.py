"""SilkPad offline hunter planner for 1.1.33502. No session, controller or save access.

Call plan(snapshot, memory) for ONE command or a terminal 'DONE'/'STOP reason'.
Static indices load once at import. All episode state lives in caller-owned JSON memory.

Examples for the caller, never executed here:
    m = {"target": "卷球幼兽"}
    m = {"targets": ["钩隐士","叉隐士","翼隐士"], "area":"Bay_Island_Test"}
    m = {"route": 5, "max_rounds": 4, "min_hp": 4}
    m = {"max_hops": 0, "auto_refresh": False}  # only one local objective
The memory keys hunt and nav belong to this planner. Do not keep the same memory
across different saves or separate gameplay sessions. Ordinary movement uses
the local Pilot module. Only ground exits with a verified reciprocal pair and
free benches with a visible prompt can be used for resets.
"""
from __future__ import annotations

from collections import deque
import json
from math import dist, hypot, isfinite
from pathlib import Path
import re

OBSERVE = 'room scan map near journal switches read=respawnMarkerName,respawnScene,hasSuperJump'
ROOT = Path(__file__).resolve().parent
def _load(name):
    return json.loads((ROOT / name).read_bytes())

_INDEX = _load('journal-route.json')
_ENTRIES = {e['name']:e for e in _INDEX['entries']}
_ROOMS = _load('../Atlas/rooms.json')
_GRAPH = _load('../Atlas/graph.json')
_VALID = re.compile(r'^[A-Za-z0-9_][\w.-]*$', re.ASCII)
_BY_ROOM = {r:[] for r in _ROOMS}
_KEYS = {}
for _key,_entry in _ENTRIES.items():
    for _alias in (_key,_entry['label'],str(_entry['id'])):
        _KEYS[_alias.casefold()] = _key
    for _rm in _entry['rooms']:
        _BY_ROOM[_rm].append(_key)

# These select an area, not a forced itinerary. A single run latches one journal
# objective unless the caller supplies an explicit list of names.
ROUTES = {
    1:'Weave_03', 2:'Bone_East_24', 3:'Greymoor_16', 4:'Greymoor_15b',
    5:'Library_04', 6:'Cog_08', 7:'Under_04', 8:'Bay_Island_Test',
    9:'Bay_Island_Clam', 10:'Bay_Island', 11:'Bay_Cave_02', 12:'Shadow_13',
    13:'Dock_03', 14:'Shellwood_03', 15:'Slab_15', 16:'Bonegrave',
    17:'Coral_36', 18:'Bay_Island_Twins', 19:'Song_11', 20:'Hang_13'
}
# No automatic approach to bosses, deep hazards, minigames, paid transport or
# one-off quest choices. The explicit diagnostic tells the parent what is needed.
_SPECIAL = {8, 12, 27, 35, 37, 43, 61, 84, 88, 98}
_NO_ENTRY = re.compile(r'^(?:Abyss_|Cradle_|Memory_|Bay_(?:Ship|Armada|Cave_10|Cave_11|Treasure|Open_Sea|Submersible|Island_Basement)|Room_CrowCourt|Coral_39|Last_|End_|Cinematic|Menu)|boss',re.I)
_HAZARD = re.compile(r'spike|acid|thorn|lava|hazard|saw blade|fire floor|salt water|void tendril', re.I)
_PAID = re.compile(r'toll|coin|pay(?:ment)?|rosar|price|cost|shop|merchant|vendor|donat|tram|travel|machine|ferr[yY]|buy|^bell[_ ]?bench|收费|支付|念珠',re.I)
_SEAT = re.compile(r'\bRest[ _]?Bench(?:\s*\(\d+\)|_Boat)?\b',re.I)
_FSM = re.compile(r'^(-?[\d.]+),(-?[\d.]+)\s+(.+)$')
_SHAPE = re.compile(r'^.+?\s+(-?[\d.]+),(-?[\d.]+)\s+(-?[\d.]+),(-?[\d.]+)\s+(.+)$')
class _Stop(ValueError):
    pass

def _require(test,reason):
    if not test:raise _Stop(reason)

def _xy(value):
    if isinstance(value,str):value=value.split(',')
    if isinstance(value,dict):value=(value['x'],value['y'])
    _require(isinstance(value,(list,tuple)) and len(value)==2,'缺少位置观测')
    x,y=map(float,value)
    _require(isfinite(x) and isfinite(y) and max(abs(x),abs(y))<100000,'无效坐标')
    return x,y

def _integer(n,low=0,high=100000):
    _require(type(n) is int and low<=n<=high,'计数或限制不合法')
    return n

def _label(name):
    return _ENTRIES[name]['label']

def _norm(name):
    return re.sub(r'(?:\s*\((?:\d+|clone)\))+\s*$','',str(name).casefold()).strip()

def _eligible(key):
    e=_ENTRIES[key]
    return e['kind']=='常规' or e['id'] in _SPECIAL

def _journal(s):
    j=s.get('journal') or {}
    _require(isinstance(j,dict) and isinstance(j.get('entries'),list),'缺少本次 journal 观测')
    n=_integer(j.get('all'),1,1000)
    done=_integer(j.get('complete'),0,n)
    seen=set()
    missing={}
    for item in j['entries']:
        name=item['name']
        _require(isinstance(name,str) and name.strip() and name not in seen,'日志键无效或重复')
        seen.add(name)
        want=_integer(item['want'],1)
        have=_integer(item['have'])
        if name in _ENTRIES:
            _require(want==_ENTRIES[name]['want'],'日志目标数与 33502 不符')
        if have<want:missing[name]=want-have
    _require(len(missing)+done==n and len(seen)<=n,'缺项数与日志总数不一致')
    # A small partial export must never turn an absent monster into completion.
    _require(n==_INDEX['journalTotal'],'需要经典模式完整日志，当前总数与快照不符')
    return missing,done

def _read_state(s,m):
    st=s['state'];room=s['room'];near=s['near'];world=s['map']
    _require(not re.search(r'\b(?:safety|manual menu|wrong room|input timeout)\b',str(s.get('last','')),re.I),'上一段被安全保护中止')
    scene=st['scene']
    _require(isinstance(scene,str) and _VALID.fullmatch(scene) and scene in _ROOMS,'未知房间')
    _require(room.get('scene')==near.get('scene')==world.get('room')==scene,'房间、地图或附近观测过期')
    _require(isinstance(world.get('rows'),list) and isinstance(room.get('foes'),list),'缺少地图碰撞或敌人观测')
    _require(st.get('connected') is not False,'控制器已断开')
    _require(not st.get('current') and not st.get('remaining'),'上一段动作尚未结束')
    text=st.get('state') or ''
    auto=st.get('autoPaused') is True
    if re.search(r'PAUSED|/pause|NewPauseMenuScreen',text,re.I):
        _require(auto and re.search(r'/NewPauseMenuScreen/Container/Controls/(?:Options|Continue)Button\s*$',text),'手动暂停或菜单')
    _require(not re.search(r'\b(?:dead|hazard|swim|trans|loading|entering_level|exiting_level|main_menu|inventory|cutscene)\b',text,re.I),'死亡、转场、水域或菜单中')
    _require('PLAYING' in text or auto,'需要有效游戏画面')
    _require(not s.get('switches') or s['switches'].get('scene',scene)==scene,'开关观测过期')
    pos=_xy(st['xy'])
    if near.get('here'):_require(dist(pos,_xy(near['here']))<=2,'附近观测与角色位置不一致')
    flags=st.get('flags','')
    enabled=set(room.get('enabledStates') or [])
    _require(not set('HS')&set(flags) and not enabled&{'dead','hazardDeath','transitioning','swimming','inAcid','hazardRespawning'},'当前不适合地面狩猎')
    match=re.search(r'\bhp\s*[:=]?\s*(\d+)\b',text,re.I)
    hp=_integer(st.get('hp',st.get('health',int(match.group(1)) if match else None)))
    threshold=_integer(m.get('min_hp',3),3,30)
    _require(hp>=threshold,'低于最低血量')
    grounded='G' in flags if 'flags' in st else ('onGround' in enabled or bool(re.search(r'\bg[<>]',text)))
    locked=bool(re.search(r'\block\b',text)) or bool(set('!B')&set(flags))
    return scene,pos,hp,threshold,grounded,locked

def _guard(scene,pos,hp,body,ground=True):
    x,y=pos
    return (f'here={scene} check={x-.68:.2f},{x+.68:.2f},{y-.68:.2f},{y+.68:.2f},{hp},{int(ground)} '+body)

def _bounded(cmd,scene):
    _require(isinstance(cmd,str) and cmd.startswith('here='+scene+' ') and ' check=' in cmd,'动作缺少房间或坐标守卫')
    ms=0
    for token in cmd.split():
        if token=='here='+scene:continue
        if token.startswith('check='):
            numbers=token[6:].split(',')
            _require(len(numbers)==6 and all(isfinite(float(t)) for t in numbers) and float(numbers[4])>=3 and numbers[5] in ('0','1'),'无效动作守卫')
            continue
        match=re.fullmatch(r'(\d+):([a-z~!@*%.,0-9-]+)(?::[a-z0-9><=_.-]+)?',token)
        _require(match and int(match[1])>=1,'不支持的动作命令')
        key=match[2]
        _require(re.fullmatch(r'[-lrudjascn]+|!hold|!|\*[ulrd]?|[~@%][\d.,cvaj-]*',key),'动作包含菜单、物品或未许可的交互')
        ms+=int(match[1])
    _require(1000<=ms<=8000,'动作预算超出 1 至 8 秒')
    return cmd

def _journal_name(foe,scene):
    direct=foe.get('journal') or foe.get('journalName') or foe.get('journalRecord')
    if isinstance(direct,dict):direct=direct.get('name')
    if direct:return direct if direct in _ENTRIES else None
    obj=_norm(foe.get('name',''))
    if not obj:return None
    if obj=='dustroach pollywog' and scene=='Shadow_13':return 'Dustroach Pollywog'
    for name in _BY_ROOM[scene]:
        if obj==name.casefold() or obj in _OBJECTS[name]:return name
    return None

_OBJECTS={key:{_norm(p['object']) for v in e['rooms'].values() for p in v if p['source']=='EnemyDeathEffectsRegular.journalRecord'} for key,e in _ENTRIES.items()}

def _foes(s,scene):
    alive=[]
    for foe in s['room']['foes']:
        if foe.get('live') is not True or (foe.get('hp') or 0)<=0:continue
        p=_xy(foe['xy'])
        if p[0]<0 or p[1]<-1:continue
        key=_journal_name(foe,scene)
        if key:alive.append((key,p,int(foe['hp'])))
    return alive

def _risk(s,p,radius):
    """Keep fixed danger zones separate from damageable monsters."""
    x,y=p
    for obj in s['map']['rows']:
        layer=obj.get('layer','')
        if layer in ('Enemies','Enemy Attack','Projectiles'):continue
        if not obj.get('hazard') and layer not in ('Hazard','Spikes'):continue
        left,bot,right,top=map(float,obj['bounds'])
        if left-radius<x<right+radius and bot-.55-radius<y<top+1.55+radius:return True
    for obj in s['near'].get('samples',[]):
        if (obj.get('risk') or 0)<=0 or (obj.get('hp') or 0)>0 or not _HAZARD.search(obj.get('name','')):continue
        at=_xy(obj['xy']);size=_xy(obj.get('size') or (1,1))
        if abs(x-at[0])<radius+size[0]/2 and abs(y-at[1])<1.65+radius+size[1]/2:return True
    return False

def _events(s):
    for line in [*str(s.get('fsms','')).splitlines(),*(s['near'].get('active') or [])]:
        z=_FSM.fullmatch(line)
        if z:yield (float(z[1]),float(z[2])),z[3]
    for line in str(s.get('shapes','')).splitlines():
        z=_SHAPE.fullmatch(line)
        if z:yield ((float(z[1])+float(z[3]))/2,(float(z[2])+float(z[4]))/2),z[5]

def _gate_info(scene,link):
    return next((g for g in _ROOMS[scene]['gates'] if g['id']==link['id']),None)

def _edge_live(s,link):
    for a in s['room'].get('gates',[]):
        if a.get('name')==link['name'] and a.get('to')==link['target'] and a.get('gate',link['entry'])==link['entry']:
            if a.get('closed') is not False or a.get('door') is not False:continue
            if dist(_xy(a['xy']),(link['x'],link['y']))<1.0:return True
    return False

def _links(room,s=None):
    for g in _GRAPH.get(room,[]):
        if not g['startup'] or g['status']!='paired' or g['door']:continue
        if not re.fullmatch(r'(left|right)\d+',g['name']) or not re.fullmatch(r'(left|right)\d+',g['entry']):continue
        if g['target']==room or _NO_ENTRY.search(g['target']):continue
        if {room,g['target']}=={'Shadow_23','Bay_04'}:continue
        gate=_gate_info(room,g)
        if not gate or not gate.get('box') or not gate.get('collider'):continue
        if s is not None and not _edge_live(s,g):continue
        reverse=any(r['name']==g['entry'] and r['target']==room and r['entry']==g['name'] and r['startup'] and not r['door'] for r in _GRAPH[g['target']])
        if reverse:yield g

def _places(s,scene,pos,limit):
    """Nearest accessible rooms; only walk through a gate after seeing its live state."""
    queue=deque([(scene,[])])
    seen={scene}
    while queue:
        rm,path=queue.popleft()
        yield rm,path
        if len(path)>=limit:continue
        edges=list(_links(rm,s if rm==scene else None))
        if not path:edges.sort(key=lambda g:dist(pos,(g['x'],g['y'])))
        for g in edges:
            if g['target'] in seen:continue
            seen.add(g['target'])
            queue.append((g['target'],path+[(rm,g)]))

def _bench_list(rm):
    result=[]
    for p in _ROOMS[rm]['points']:
        if p['script']!='RestBench' or not p.get('enabled') or not p.get('active'):continue
        if _PAID.search(p['name']+' '+p['parent']) or re.search(r'bell[_ ]?bench|boat|steel soul|unused',p['parent']+' '+p['name'],re.I):continue
        if any(_PAID.search(t.get('name','')) and hypot(t['x']-p['x'],t['y']-p['y'])<4 for t in _ROOMS[rm]['points']):continue
        result.append((p['x'],p['y']))
    return result

def _candidate(key,rm):
    return [p for p in _ENTRIES[key]['rooms'].get(rm,[]) if p['state'] not in ('场次或波次','默认隐藏','地下实验室坍塌前') and 'Battle Scene' not in p['hierarchy']]

def _within(key,rm,area):
    if not area:return True
    q=str(area).strip().casefold()
    return (rm.casefold()==q or rm.casefold().startswith(q.rstrip('_')+'_') or _ENTRIES[key]['area'].casefold()==q)

def _explicit(m):
    targets=m.get('targets')
    if targets is None and m.get('target') is not None:targets=[m['target']]
    if targets is None:return []
    _require(isinstance(targets,list) and 1<=len(targets)<=98,'targets 需要非空列表')
    result=[]
    for raw in targets:
        key=_KEYS.get(str(raw).strip().casefold())
        _require(key,'未知猎人目标 '+str(raw)[:50])
        if key not in result:result.append(key)
    return result

def _options(m):
    area=m.get('area') or m.get('zone')
    if m.get('route') is not None and not area:
        route=m['route']
        area=ROUTES.get(int(route)) if str(route).isdigit() else route
        _require(isinstance(area,str) and area,'未知狩猎路线')
    return area,_integer(m.get('max_hops',3),0,5)

def _choose(s,scene,pos,remaining,requested,area,hops,alive):
    options=[]
    live={(key,p) for key,p,_ in alive}
    for rm,path in _places(s,scene,pos,hops if area or requested else 0):
        for key in _BY_ROOM[rm]:
            if key not in remaining or requested and key not in requested or not _eligible(key) or not _within(key,rm,area):continue
            fresh=[dist(pos,p) for k,p in live if k==key and rm==scene]
            short=min(fresh,default=9999.)
            candidates=_candidate(key,rm)
            if not fresh and not candidates:continue
            if not requested and not candidates and short>=15:continue
            nearest=min((dist(pos,(p['x'],p['y'])) for p in candidates),default=9999.)
            score=(0 if fresh else 1,len(path),int(short>6),int(_ENTRIES[key]['kind']!='常规'),remaining[key],min(short,nearest),key,rm)
            options.append(score)
    if not options:
        reason='附近没有可核实的普通猎物或安全横向通道'
        for key in requested:
            if key in remaining and not _eligible(key):
                reason=_label(key)+'需专门流程。'+_ENTRIES[key]['method'];break
        raise _Stop(reason)
    return min(options)[-2:]


def _navigate(s,nav,x,y,*,skills,tolerance,min_hp):
    # Import on demand. Pilot is supplied by the caller's sys.path; no connection
    # to the game or its controller is established by this module.
    try:
        from navigator import navigate
    except ImportError as exc:
        raise _Stop('未加载 Atlas/Pilot/navigator') from exc
    return navigate(s,nav,x,y,skills=skills,tolerance=tolerance,min_hp=min_hp)

def _floor_ok(s,pos,direction):
    floor=s['near'].get('floor')
    if isinstance(floor,list) and len(floor)==33:
        return all(v is not None and .5<float(v)<3.0 for v in [floor[16],floor[16+direction]])
    x,y=pos
    for p in s['map']['rows']:
        if p.get('trigger') or p.get('hazard') or p.get('layer') not in ('Terrain','Hero Only','Soft Terrain'):continue
        l,_,r,t=p['bounds']
        if abs(y-1.553-t)<.45 and l+.3<x<r-.3 and l+.3<x+direction<r-.3 and not p.get('paths'):return True
    return False

def _stand(s,aim,current,kind):
    """Project an actor onto a safe nearby standing pose, never move to its transform."""
    x,y=aim
    side=1 if current[0]<=x else -1
    x0=x-side*2.25 if kind=='foe' else x
    try:
        from field import Field
    except ImportError:
        return x0,y
    geom=s['map']
    world=Field.snapshot({'room':geom['room'],'rows':[r for r in geom['rows'] if r.get('layer') not in ('Enemies','Enemy Attack','Projectiles')]})
    choices=[]
    for p in world.platforms:
        u=p.limit(x0)
        if p.right-p.left>.5:u=max(p.left+.2,min(u,p.right-.2))
        if abs(u-x)>(5 if kind=='foe' else 1.2):continue
        if abs(p.y-y)>(5 if kind=='foe' else 2.3):continue
        if _risk(s,(u,p.y),.28):continue
        score=abs(u-x0)+1.35*abs(p.y-y)+.04*dist(current,(u,p.y))
        choices.append((score,u,p.y))
    if choices:
        _,u,v=min(choices)
        return round(u,2),round(v,2)
    return x0,y  # The navigator still independently verifies the position.

class _Episode:
    def __init__(self,s,m):
        self.s=s;self.m=m
        self.scene,self.pos,self.hp,self.minimum,self.ground,self.locked=_read_state(s,m)
        self.missing,self.done=_journal(s)
        self.requested=_explicit(m)
        self.area,self.hops=_options(m)
        self.alive=_foes(s,self.scene)
        self.events=list(_events(s))
        sig=[self.requested,self.area,self.hops]
        h=m.get('hunt')
        if not isinstance(h,dict) or h.get('signature')!=sig:
            h=dict(signature=sig,goals=self.requested,steps=0)
            m['hunt']=h
            m['nav']={}
        self.h=h
        self.st=s['state']
        frame=self.st.get('frame')
        if frame is not None:
            _integer(frame,0,2147483647)
            _require(frame>h.get('frame',-1),'需要新的状态帧')
            h['frame']=frame
        if self.s['journal'].get('frame') is not None:
            stamp=_integer(self.s['journal']['frame'],0,2147483647)
            _require(stamp>h.get('journalFrame',-1),'日志观测未更新')
            h['journalFrame']=stamp
        _require(self.done>=h.get('complete',0),'日志总进度倒退，需重新确认快照')
        h['complete']=self.done
        self.x,self.y=self.pos

    def select(self):
        h=self.h
        goals=h['goals']
        left=[k for k in goals if k in self.missing]
        if goals and not left:
            h['phase']='done'
            h['confirmed']=goals.copy()
            return False
        # If a named group still has live members here, clear them before a
        # bench detour. Keep the entire list as the completion condition.
        focus=h.get('focus')
        grouped=(len(left)>1 and h.get('phase')=='hunt' and h.get('home')==self.scene and not h.get('gate'))
        nearby={k for k,p,hp in self.alive if k in left and _eligible(k) and _within(k,self.scene,self.area)}
        swap=grouped and bool(nearby) and focus not in nearby
        if h.get('focus') not in left or swap:
            key,rm=_choose(self.s,self.scene,self.pos,self.missing,sorted(nearby) if swap else left,self.area,self.hops,self.alive)
            if swap:
                h['swaps']=h.get('swaps',0)+1
                _require(h['swaps']<=max(8,len(goals)*3),'多次切换目标仍未完成，停止当前房间')
            if not goals:h['goals']=[key]
            h.update(focus=key,home=rm,phase='hunt',rounds=0,blankRounds=0,lastLeft=self.missing[key],trail=[],patrolled=False,
                     visited=[],attacks=0,withoutProgress=0,steps=0)
            for k in ('gate','bench','lastFoe','lastScene','lastAction','probing','tried','tile','repeats'):
                h.pop(k,None)
            self.m['nav']={}
        self.key=h['focus']
        self.e=_ENTRIES[self.key]
        left=self.missing[self.key]
        _require(left<=h['lastLeft'],'当前目标进度倒退')
        if left<h['lastLeft']:
            h.update(lastLeft=left,withoutProgress=0,attacks=0,blankRounds=0,repeats=0,swaps=0,patrolled=False)
        h['remaining']=left
        h['steps']+=1;h['withoutProgress']+=1
        _require(h['steps']<=_integer(self.m.get('max_steps',240),1,1000),'超过本目标分段上限')
        _require(h['withoutProgress']<=_integer(self.m.get('max_idle',40),3,120),'连续多段未增加日志计数')
        previous=h.get('hp',self.hp)
        h['hurt']=h.get('hurt',0)+1 if self.hp<previous else 0
        h['hp']=self.hp
        _require(h['hurt']<2,'连续两段受伤')
        return True

    def issue(self,body,tag,ground=True):
        self.h['lastAction']=tag
        return _guard(self.scene,self.pos,self.minimum,body,ground)

    def move(self,p,tag,tolerance=.85):
        _require(not _risk(self.s,p,.2),'目标位置有固定伤害区')
        _require(not (self.s.get('switches') or {}).get('rows') or not any(row.get('done') is False and ((row.get('count') or 0)>0 or (row.get('next') or 0)>0) for row in self.s['switches']['rows']),'敲钟解谜未完成，暂停自动狩猎')
        h=self.h
        if h.get('lastAction')!=tag:self.m['nav']={}
        h['lastAction']=tag
        nav_s=self.s
        player=self.s['room'].get('player') or {}
        # SilkPad Details does not always include hasSuperJump. If Progress has
        # the explicit flag, use a local copy, never alter the supplied snapshot.
        soar=(self.s.get('progress') or {}).get('hasSuperJump')
        if 'hasSuperJump' not in player and isinstance(soar,bool):
            nav_s=dict(self.s,room=dict(self.s['room'],player=dict(player,hasSuperJump=soar)))
        cmd=_navigate(nav_s,self.m.setdefault('nav',{}),p[0],p[1],skills=self.m.get('skills'),
                      tolerance=tolerance,min_hp=self.minimum)
        _require(isinstance(cmd,str),'导航器未返回动作')
        if cmd.startswith('STOP'):raise _Stop('导航未找到安全路径。'+cmd[4:].strip())
        if cmd=='DONE':
            _require(dist(self.pos,p)<=tolerance+.55,'导航完成但角色未到目标')
            return None
        if not cmd.startswith('here='):
            cmd=_guard(self.scene,self.pos,self.minimum,cmd,self.ground)
        return cmd

    def travel(self,destination,*,specific=None):
        _require(self.scene!=destination,'不能原地切换房间')
        if specific:
            link=next((g for g in _links(self.scene,self.s) if g['target']==destination and g['name']==specific),None)
        else:
            path=next((p for rm,p in _places(self.s,self.scene,self.pos,self.hops) if rm==destination),None)
            link=path[0][1] if path else None
        _require(link,'没有可核实且可返回的横向门，目标 '+destination)
        gate=_gate_info(self.scene,link)
        l,b,r,t=gate['box']
        sign=1 if gate['name'].startswith('right') else -1
        edge=l if sign>0 else r
        at=(edge-self.x)*sign
        near=0<=at<=2.1 and b+.2<=self.y<=t+.7
        if not near:
            goal=_stand(self.s,(edge-sign*1.2,gate['y']),self.pos,'gate')
            cmd=self.move(goal,'gate:'+gate['name'],.55)
            if cmd:return cmd
            _require(-.18<=at<=2.3 and b<=self.y<=t+.75,'门口高度或方向不符')
        _require(not self.s['near'].get('prompt'),'门口与可交互物重叠')
        _require(not _risk(self.s,(edge-sign*.35,self.y),.38),'门口存在固定伤害')
        _require(not any(dist(p,self.pos)<3.3 for _,p,_ in self.alive),'门口有近敌')
        self.h['gate']={'source':self.scene,'to':gate['target'],'name':gate['name'],'entry':gate['entry']}
        direction='r' if sign>0 else 'l'
        return self.issue('740:'+direction+':scene 1700:-:control','cross')

    def check_travel(self):
        h=self.h
        gate=h.get('gate')
        if gate:
            if self.scene==gate['source']:
                _require(not h.get('crossWait'),'横向门未成功切换')
                h['crossWait']=True
                return self.issue('1100:-:control','wait-cross',self.ground)
            _require(self.scene==gate['to'],'转场落点与地图不符')
            h.pop('gate');h.pop('crossWait',None)
            self.m['nav']={}
            if h['phase']=='leave':h['phase']='return'
        elif h.get('lastScene',self.scene)!=self.scene:
            raise _Stop('非预期换房')
        h['lastScene']=self.scene
        return None

    def return_loop(self):
        h=self.h
        if h['phase']=='patrol':
            _require(self.scene==h['home'],'巡回时意外换房')
            if not any(k==self.key for k,p,v in self.alive):
                cmd=self.move(tuple(h['backtrack']),'patrol',1.25)
                if cmd:return cmd
                h['visited']=[]
            h['phase']='hunt'
        if h['phase']=='return':
            if self.scene!=h['home']:
                return self.travel(h['home'],specific=h.get('returnGate'))
            h['phase']='hunt'
            h.pop('returnGate',None)
            h.update(visited=[],attacks=0,tried=0,probing=None)
            self.m['nav']={}
        if h['phase']=='leave':
            return self.travel(h['neighbor'],specific=h['exitGate'])
        if h['phase']=='bench':
            if self.scene!=h['bench']['room']:return self.travel(h['bench']['room'])
            return self.rest()
        if self.scene!=h['home']:return self.travel(h['home'])
        return None

    def refresh(self):
        h=self.h
        _require(self.m.get('auto_refresh',True) is True,'已禁用刷新回路')
        _require(h['rounds']<_integer(self.m.get('max_rounds',16),0,40),'已达到刷新上限')
        _require(h['blankRounds']<2,'两轮刷新后日志没有增加')
        _require(self.e['id']!=12,'念珠朝圣者不会刷新，请检查另一处')
        _require(self.hops>0 or _bench_list(self.scene) or len(h['trail'])>1,'本房没有可用长椅且未允许换房')
        h['rounds']+=1;h['blankRounds']+=1
        h.pop('returnGate',None)
        candidates=_candidate(self.key,self.scene)
        bench_first=any(p.get('persistentBoolItem')=='semi' or p.get('respawnComponent') for p in candidates)
        if self.hops>0 and not bench_first and h['blankRounds']==1:
            gates=sorted(_links(self.scene,self.s),key=lambda g:dist(self.pos,(g['x'],g['y'])))
            if gates:
                g=gates[0]
                h.update(phase='leave',neighbor=g['target'],exitGate=g['name'],returnGate=g['entry'])
                return self.return_loop()
        for rm,path in _places(self.s,self.scene,self.pos,min(self.hops,3)):
            seats=_bench_list(rm)
            if seats:
                xy=min(seats,key=lambda p:dist(self.pos,p))
                h.update(phase='bench',bench=dict(room=rm,xy=list(xy)))
                return self.return_loop()
        # Island exits often go only to a vehicle. Never interact with it.
        # A single pass over already visited ground may rearm a room respawner.
        # Verify through the next live foe/journal snapshots, never assume a reset.
        if not h['patrolled'] and any(p.get('respawnComponent') for p in candidates):
            previous=[p for p in h['trail'] if 24<=dist(p,self.pos)<=80 and not _risk(self.s,p,.35)]
            if previous:
                h.update(phase='patrol',backtrack=min(previous,key=lambda p:dist(p,self.pos)),patrolled=True)
                return self.move(tuple(h['backtrack']),'patrol',1.25)
        raise _Stop('未找到无收费风险的可回访长椅')

    def rest(self):
        bx,by=self.h['bench']['xy']
        if abs(self.x-bx)>1.3 or abs(self.y-by)>2.35:
            cmd=self.move(_stand(self.s,(bx,by+.9),self.pos,'bench'),'to-bench',.58)
            if cmd:return cmd
        _require(abs(self.x-bx)<=1.35 and abs(self.y-by)<=2.35,'没有对准长椅')
        _require(self.s['near'].get('prompt') is True,'未出现长椅提示')
        nearby=[label for pos,label in self.events if dist(pos,(bx,by))<=3.8]
        _require(any(_SEAT.search(label) for label in nearby),'没有本地长椅物件证据')
        _require(not any(_PAID.search(label) for label in nearby),'长椅附近有收费、交通或商店交互')
        _require(not any(dist(p,self.pos)<5.8 for _,p,_ in self.alive),'长椅附近仍有敌人')
        _require(not any((o.get('risk') or 0)>0 and dist(_xy(o['xy']),self.pos)<4 for o in self.s['near'].get('samples',[])),'长椅附近仍有伤害源')
        self.h.update(phase='sit',seatXY=list(self.pos),seatWait=0)
        return self.issue('205:- 65:u 2400:-','sit')

    def seated(self):
        h=self.h;bx,by=h['bench']['xy']
        _require(self.scene==h['bench']['room'] and abs(self.x-bx)<1.7 and abs(self.y-by)<2.8,'坐椅后位置异常')
        velocity=_xy(self.st.get('velocity') or [0,0])
        st=self.st.get('state','')
        player=self.s['room'].get('player') or {}
        marker=str((self.s.get('progress') or {}).get('respawnMarkerName',''))
        valid=(player.get('respawnScene')==self.scene and re.fullmatch(r'RestBench(?:\s*\(\d+\))?',marker,re.I)
               and 'PLAYING' in st and re.search(r'\block\b',st) and not self.ground and hypot(*velocity)<.35)
        if not valid:
            if h['seatWait']<1 and self.locked and not self.ground:
                h['seatWait']+=1
                return self.issue('1050:-','verify-seat',False)
            raise _Stop('未确认已坐下，核对 respawnScene、respawnMarkerName 和 lock air')
        h['phase']='stand'
        # A jump does not pick a direction or risk a nearby interaction.
        return self.issue('105:j 1800:-:control','stand',False)

    def recover(self):
        if self.h['phase']=='sit':return self.seated()
        if self.h['phase']=='stand':
            _require(self.ground and not self.locked,'未确认起身落地')
            self.h['phase']='return'
            self.m['nav']={}
        if not self.ground or self.locked:
            self.h['settle']=self.h.get('settle',0)+1
            _require(self.h['settle']<=2,'持续未落地或输入锁定')
            return self.issue('1300:-:control','settle',self.ground)
        self.h['settle']=0
        return None


    def can_attack(self):
        _require(self.hp>self.minimum,'血量不足以承受近身战')
        _require(self.s['near'].get('prompt') is not True,'当前有交互提示，不盲击')
        _require(not _risk(self.s,self.pos,.38),'脚边存在固定伤害区')
        danger=[t for t in self.s['near'].get('samples',[]) if (t.get('risk') or 0)>0 and t.get('xy') and dist(_xy(t['xy']),self.pos)<3.5]
        _require(not any(t['risk']>self.hp-self.minimum for t in danger),'近距离伤害过高')
        _require(sum(dist(p,self.pos)<3.25 for _,p,_ in self.alive)<=2,'近距离敌人过多')
        conflict=re.compile(r'chime|hitsequence|lever|quest[_ ]?board|inspectdoor|shopkeeper|npc\b|gate lock|button switch|rest[ _]?bench',re.I)
        _require(not any(dist(p,self.pos)<5.1 and conflict.search(t) for p,t in self.events),'近战会影响机关或交互')
        _require(not any(obj.get('xy') and dist(_xy(obj['xy']),self.pos)<5.1 and conflict.search(obj.get('name',''))
                         for obj in self.s['near'].get('samples',[])),'附近有机关，停止攻击')
        _require(not any(row.get('done') is False and ((row.get('count') or 0)>0 or (row.get('next') or 0)>0)
                         for row in (self.s.get('switches') or {}).get('rows',[])),'正在敲钟解谜，停止攻击')

    def attack(self,point,foe_hp,*,hidden=False):
        self.can_attack()
        _require(foe_hp<=450,'高生命目标需要单独战斗策略')
        x,y=point;dx=x-self.x;dy=y-self.y
        _require(abs(dx)<=5.3 and -2.8<=dy<=4.6,'没有可控攻击角度')
        h=self.h
        last=h.get('lastFoe')
        if last and dist(last[:2],point)<3.5 and 0<foe_hp<last[2]:h['attacks']=0
        h['lastFoe']=[x,y,foe_hp]
        h['attacks']+=1
        _require(h['attacks']<=_integer(self.m.get('max_attacks',5),1,12),'连续攻击后目标与日志无进展')
        side=1 if dx>=0 else -1
        text=self.st.get('state','')
        facing='>' if side>0 else '<'
        turn=abs(dx)>.35 and 'g'+facing not in text
        if turn:
            _require(_floor_ok(self.s,self.pos,side),'转身方向脚下无可靠平台')
        prefix=('49:r ' if side>0 else '49:l ') if turn else ''
        if self.e['id']==37:
            _require(self.s['room'].get('player',{}).get('hasNeedolin') is True,'需要织忆弦针')
            silk=re.search(r'\bsilk(\d+)',text)
            _require(silk and int(silk.group(1))>=2,'引幼虫所需灵丝不足')
            return self.issue(prefix+'1540:n 50:- 1120:* 260:-:control','lure')
        # !hold can still turn or jump in SilkPad. Restrict it to broad platforms
        # with no sensitive interactions nearby. Else swing without a chase.
        can_hold=(not hidden and (dy>2.3 or abs(dx)>3.2) and _floor_ok(self.s,self.pos,-1)
                  and _floor_ok(self.s,self.pos,1) and self.hp>=self.minimum+2
                  and not any(k!=self.key and dist(p,self.pos)<dist(point,self.pos) for k,p,hp in self.alive))
        if can_hold:return self.issue('1390:!hold 940:-:control','fight')
        mode='*u' if dy>1.15 and abs(dx)<2.2 else '*'
        return self.issue(prefix+'1120:'+mode+' 340:-:control','swing')

    def hunt(self):
        h=self.h
        if not h['trail'] or dist(h['trail'][-1],self.pos)>6.0:
            h['trail'].append(list(self.pos))
            h['trail']=h['trail'][-12:]
        live=[(p,v) for k,p,v in self.alive if self.key==k]
        live.sort(key=lambda pv:dist(pv[0],self.pos))
        for point,hp in live:
            dx=point[0]-self.x;dy=point[1]-self.y
            if abs(dx)<=5.1 and -2.2<=dy<=4.2:
                return self.attack(point,hp)
        if live:
            point,hp=live[0]
            goal=_stand(self.s,point,self.pos,'foe')
            cmd=self.move(goal,'approach')
            if cmd:return cmd
            return self.attack(point,hp)
        spots=_candidate(self.key,self.scene)
        if self.e['id']==27:
            # No trip into the water. Only intercept genuinely emerging creatures.
            if any(abs(p['x']-self.x)<5.5 and abs(p['y']-self.y)<4 for p in spots):
                return self.attack((self.x+1.5,self.y+.5),0,hidden=True)
            raise _Stop('沼蛆仅在已站稳的水岸引出，不把生成点当作落脚点')
        if self.e['id']==37 and spots:
            center=(sum(p['x'] for p in spots)/len(spots),sum(p['y'] for p in spots)/len(spots))
            if dist(center,self.pos)<5:return self.attack(center,0,hidden=True)
        # A fresh observation without foes is not proof of a kill. Probe only
        # known activators, once per location and at most twice per visit.
        eligible=[p for p in spots if p['sceneObjectId'] not in h['visited']]
        eligible.sort(key=lambda p:dist(self.pos,(p['x'],p['y'])))
        for p in eligible:
            at=(p['x'],p['y'])
            if dist(self.pos,at)<5.6:
                h['visited'].append(p['sceneObjectId'])
                if self.e['id'] in (35,43,84,98) and any(dist(pt,at)<2 and any(_norm(t) in ev.casefold() for t in _OBJECTS[self.key]) for pt,ev in self.events):
                    return self.attack(at,0,hidden=True)
        if self.e['id'] in (8,12,35,37,43,61,67,68,83,84,88,98):
            for p in eligible:
                if p['sceneObjectId'] in h['visited']:continue
                if h.get('probing')!=p['sceneObjectId']:
                    if h.get('tried',0)>=2:continue
                    h['tried']=h.get('tried',0)+1
                    h['probing']=p['sceneObjectId']
                cmd=self.move(_stand(self.s,(p['x'],p['y']),self.pos,'foe'),'probe')
                if cmd:return cmd
                h['visited'].append(p['sceneObjectId'])
                return self.issue('1070:-','observe')
        return self.refresh()

    def run(self):
        if not self.select():return 'DONE'
        _require(not _NO_ENTRY.search(self.scene),'当前为首领、深渊或剧情高风险场景')
        _require(not _risk(self.s,self.pos,.16),'当前位置有固定伤害源')
        h=self.h
        tile=[self.scene,h['phase'],round(self.x*2),round(self.y*2),h['remaining']]
        h['repeats']=h.get('repeats',0)+1 if h.get('tile')==tile else 0
        h['tile']=tile
        _require(h['repeats']<7,'原地重复且日志未变化')
        cmd=self.check_travel() or self.recover() or self.return_loop() or self.hunt()
        return _bounded(cmd,self.scene)

def plan(s,m)->str:
    """Return a guarded 1–8 second segment. Pass the SAME JSON memory on each call.

    m['target'] can be a journal key, Chinese label or one-based 98-entry ID.
    m['targets'] is a list, m['area'] a room, prefix or area. Omitting all picks
    one eligible target in the current room. m['route'] selects ROUTES by number.
    """
    try:
        _require(isinstance(s,dict) and isinstance(m,dict),'输入必须是 JSON 对象')
        return _Episode(s,m).run()
    except _Stop as exc:
        return 'STOP '+str(exc)
    except (KeyError,ValueError,TypeError,AttributeError,OverflowError,IndexError,ArithmeticError) as exc:
        return 'STOP 快照或导航信息不完整 '+str(exc)[:120]
