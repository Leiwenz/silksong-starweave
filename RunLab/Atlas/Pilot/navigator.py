"""One offline navigation decision per supplied snapshot. No I/O or command delivery.

Public API: navigate(snapshot, memory, x, y, *, skills=None, tolerance=1.0, ...).
Coordinates are the hero transform, never feet. Pass a fresh observation for every call.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
import sys

# The standalone Pilot CLI uses sibling imports. Keep it usable both as a package
# and from a directory already present on the caller's module search path.
_dir = str(Path(__file__).resolve().parent)
_inserted = _dir not in sys.path
if _inserted:
    sys.path.insert(0, _dir)
try:
    from field import Field, Platform, FOOT, HEIGHT, HALF, PAD, NAME, STEER_PAD, coords
    from arcs import (DT, DX, SPEED, flight, hits, mantle, profile, landing, soar,
                      subplatforms, wall)
    from pilot import compile_move, horizontal, number, plan
finally:
    if _inserted:
        sys.path.pop(0)


class Unsafe(ValueError):
    """The snapshot cannot support a safe next decision."""


def xy(value):
    if isinstance(value,str):value=value.split(',')
    if isinstance(value,dict):value=(value.get('x'),value.get('y'))
    return coords(value,2)


def amount(v):
    if isinstance(v,bool):raise Unsafe('数值类型错误')
    n=float(v)
    if not math.isfinite(n) or n<0 or n>100000:raise Unsafe('数值不在有效范围')
    return int(n)


def scalar(key,*sources,default=None):
    for row in sources:
        if row.get(key) is not None:return amount(row[key])
        if key=='hp' and row.get('health') is not None:return amount(row['health'])
        text=row.get('state') or row.get('status') or ''
        if isinstance(text,str):
            match=re.search(r'(?:^|\s)'+key+r'\s*[:=]?\s*(\d+)\b',text,re.I)
            if match:return int(match[1])
    if default is not None:return default
    raise Unsafe('快照缺少当前生命值')


SKILL_FIELDS={'double':'hasDoubleJump','dash':'hasDash','wall':'hasWalljump','soar':'hasSuperJump'}


def unlocked(player,skills):
    """Explicit false always wins. Never infer Super Jump from possession of Clawline."""
    if isinstance(skills,str):skills=skills.replace(',',' ').split()
    if isinstance(skills,dict):skills=[k for k,v in skills.items() if v is True or v==1]
    allowed=set()
    for key,flag in SKILL_FIELDS.items():
        entry=player.get(flag)
        if key=='wall' and entry is None:entry=player.get('hasWallJump')
        if entry is not None and entry is not True and entry!=1:continue
        if skills is None:
            if entry is True or entry==1:allowed.add(key)
        elif key in skills or flag in skills or (key=='wall' and 'hasWallJump' in skills):
            allowed.add(key)
    return allowed


@dataclass
class Observation:
    scene:str
    pos:tuple
    velocity:tuple
    hp:int
    silk:int
    flags:str
    text:str
    grounded:bool
    locked:bool
    skills:set
    player:dict
    near:dict
    room:dict
    geometry:dict
    stamp:list | None


def observe(snapshot,skills):
    state=snapshot.get('state') or {}
    near=snapshot.get('near') or {}
    room=snapshot.get('room') or {}
    geometry=snapshot.get('map') or {}
    if not all(isinstance(item,dict) for item in (state,room,near,geometry)):
        raise Unsafe('快照结构错误')
    scene=state.get('scene')
    if not isinstance(scene,str) or not NAME.fullmatch(scene):raise Unsafe('场景标识无效')
    if geometry.get('room')!=scene or any(r.get('scene',scene)!=scene for r in (room,near)):
        raise Unsafe('房间、地图或附近观测不匹配')
    if not isinstance(geometry.get('rows'),list):raise Unsafe('缺少碰撞地图')
    if state.get('connected') is False:raise Unsafe('控制器已断开')
    if state.get('remaining',0) or state.get('current') or state.get('key'):raise Unsafe('上一段动作尚未结束')
    pos=xy(state.get('xy'))
    vel=xy(state.get('velocity') or (0,0))
    if near.get('here') and math.dist(xy(near['here']),pos)>2.:
        raise Unsafe('附近观测与当前位置相差过大，请更新快照')
    text=str(state.get('state') or room.get('state') or near.get('status') or '')
    flags=str(state.get('flags') or '')
    player=room.get('player') or {}
    enabled=set(room.get('enabledStates') or [])
    if '/pause' in text.lower() or state.get('paused') or re.search(r'\bPAUSED\b',text,re.I):
        if state.get('autoPaused') is not True:raise Unsafe('手动暂停或菜单中')
        if not text.rstrip().endswith('/NewPauseMenuScreen/Container/Controls/ContinueButton'):
            raise Unsafe('暂停菜单不是可自动恢复的位置')
    if re.search(r'\b(dead|hazard|trans|loading|exiting_level|entering_level)\b',text,re.I) or 'H' in flags or enabled & {'dead','hazardDeath','hazardRespawning','transitioning'}:
        raise Unsafe('死亡、复位或正在转场')
    if 'S' in flags or ' swim' in text or enabled & {'swimming','inAcid'}:
        raise Unsafe('水域不适用陆地路线')
    ground='G' in flags or ('flags' not in state and ('onGround' in enabled or bool(re.search(r'\bg[<>]',text))))
    locked=bool(re.search(r'\block\b',text)) or '!' in flags or 'B' in flags
    hp=scalar('hp',state,room,near,player)
    silk=scalar('silk',state,room,near,player,default=0)
    stamp=None
    if state.get('frame') is not None and (state.get('time') or state.get('id')):
        stamp=[str(state.get('frame')),str(state.get('time','')),str(state.get('id',''))]
    return Observation(scene,pos,vel,hp,silk,flags,text,ground,locked,unlocked(player,skills),
                       player,near,room,geometry,stamp)


@dataclass
class Threat:
    x:float
    y:float
    hp:int
    risk:int
    vx:float=0.
    vy:float=0.
    halfw:float=.5
    halfh:float=.75
    source:str='foe'

    def distance(self,at,dt=0.):
        dx=max(0.,abs(self.x+self.vx*dt-at[0])-self.halfw)
        dy=max(0.,abs(self.y+self.vy*dt-at[1])-self.halfh)
        return math.hypot(dx,dy)


STATIC_NAMES=('spike','acid','thorn','lava','hazard','saw','trap','beam','pool','fire floor')


def threats(obs):
    found=[]
    for row in obs.near.get('samples',[]):
        if not row.get('xy'):continue
        hp=amount(row.get('hp') or 0) if (row.get('hp') or 0)>0 else 0
        risk=amount(row.get('risk') or 0)
        if hp<=0 and risk<=0:continue
        layer=str(row.get('layer','')).lower()
        name=str(row.get('name','')).lower()
        if any(w in name for w in STATIC_NAMES):continue
        if layer not in ('11','12','22','enemies','projectiles','enemy attack','') and not (risk and hp):continue
        x,y=xy(row['xy'])
        vx,vy=xy(row.get('vel') or (0,0))
        w,h=xy(row.get('size') or (1,1.5))
        if w>12 or h>14:continue
        found.append(Threat(x,y,hp,risk,vx,vy,max(.1,w/2),max(.1,h/2),'sample'))
    for foe in obs.room.get('foes',[]):
        if not foe.get('live') or not foe.get('xy') or (foe.get('hp') or 0)<=0:continue
        if any(k in str(foe.get('name','')).lower() for k in STATIC_NAMES):continue
        x,y=xy(foe['xy'])
        if math.dist((x,y),obs.pos)>36:continue
        existing=next((t for t in found if math.hypot(t.x-x,t.y-y)<1.35),None)
        if existing:existing.hp=max(existing.hp,amount(foe['hp']))
        else:found.append(Threat(x,y,amount(foe['hp']),1))
    return sorted(found,key=lambda t:min(t.distance(obs.pos),t.distance(obs.pos,.28)))


def scene_field(obs,foes):
    # Dynamic hurtboxes backed by a current observation are handled as moving
    # threats. All other hazards and transition colliders remain in the map.
    rows=[]
    seen_hazards=set()
    for row in obs.geometry['rows']:
        if row.get('hazard') and row.get('layer') in ('Enemies','Enemy Attack','Projectiles'):
            a,b,c,d=coords(row['bounds'])
            if any(t.distance(((a+c)*.5,(b+d)*.5))<1.0 for t in foes):
                continue
        if row.get('hazard'):
            l,b,r,t=coords(row['bounds'])
            seen_hazards.add((row.get('name'),round((l+r)/2,1),round((b+t)/2,1)))
        rows.append(row)
    for sample in obs.near.get('samples',[]):
        label=str(sample.get('name',''))
        if not sample.get('risk') or not sample.get('size') or not sample.get('xy'):continue
        if not any(n in label.lower() for n in STATIC_NAMES):continue
        x,y=xy(sample['xy'])
        if (label,round(x,1),round(y,1)) in seen_hazards:continue
        width,height=xy(sample['size'])
        if width<=0 or height<=0:continue
        rows.append(dict(layer='Hazard',name=label,trigger=True,hazard=True,oneway=False,
                         bounds=[x-width/2,y-height/2,x+width/2,y+height/2],paths=None))
    return Field.snapshot({'room':obs.scene,'rows':rows})


def standing(world,obs):
    """A nearby platform is insufficient if the centre ray sees a hole."""
    p=world.stance(*obs.pos)
    if not p:raise Unsafe('当前位置的静态碰撞与站立状态不一致')
    floor=obs.near.get('floor')
    if isinstance(floor,list) and len(floor)==33:
        x,y=xy(obs.near.get('here') or obs.pos)
        distance=floor[16]
        if abs(x-obs.pos[0])<=.25 and (distance is None or not math.isfinite(float(distance))
                or float(distance)<0 or abs(y+.32-float(distance)-p.z)>.50):
            raise Unsafe('脚下探测没有确认当前台面')
    return p


def blocked_reason(world,here,goal):
    """Describe a local obstruction without guessing the state of a switch."""
    target=world.stance(*goal)
    if not target:
        near=world.snap(*goal)
        if near and near.margin(goal[0])<-.02:
            return '目标横坐标在可站台沿之外'
        if near and abs(near.y-goal[1])>.35:
            return '目标高度与站立高度不符'
        return '目标中心没有已确认的支撑'
    start=world.stance(*here)
    if start and abs(start.z-target.z)<.04:
        x,u=here[0],goal[0]
        line=[(x,start.z),(u,target.z)]
        rows=world.window(min(x,u)-PAD,min(start.z,target.z)-.02,
                          max(x,u)+PAD,max(start.z,target.z)+HEIGHT+.04)
        first=min(((abs((l if u>x else r)-x),l if u>x else r,k)
                   for l,b,r,t,k,label in rows if k!='oneway' and hits(line,[(l,b,r,t,k,label)])),
                  default=None)
        if first:
            _,at,kind=first
            obstacle={'solid':'实体','hazard':'伤害区','gate':'转场区'}[kind]
            return '水平路径遇到'+obstacle+' x='+number(at)+'，未找到安全绕行'
    return '当前能力与地形未找到安全通路'


def check(x,y,hp,ground=True,left=.32,right=.32,dy=.48):
    values=(x-left,x+right,y-dy,y+dy,hp,1 if ground else 0)
    return 'check='+','.join(number(v) for v in values)


def stand_check(p,x,y,hp,tolerance=.32):
    """Do not let a broad guard accept an adjacent gap or another ledge."""
    left=max(.015,min(tolerance,x-p.left))
    right=max(.015,min(tolerance,p.right-x))
    return check(x,y,hp,True,left,right,.30)


def length(words):
    return sum(int(w.split(':',1)[0]) for w in words if ':' in w)


def edge_id(start,end):
    return ','.join(number(round(v,1)) for v in (start[1],end[1],end[0]//4))


def move_id(move):
    return number(move['start'][0])+' '+move['keys'].split(' ',1)[1]


def predict_progress(meta,obs,foes,max_retries):
    previous=meta.get('pending')
    if not previous:return
    if obs.stamp and previous.get('stamp')==obs.stamp:
        raise Unsafe('上一段尚无新观测')
    start=previous['start']
    end=previous['end']
    phase=previous['phase']
    lost=max(0,previous['hp']-obs.hp)
    meta['damage']=meta.get('damage',0)+lost
    meta['hurt_streak']=meta.get('hurt_streak',0)+1 if lost else 0
    if meta['hurt_streak']>=2:raise Unsafe('连续两段受伤')
    reached=math.dist(end,obs.pos)<=previous.get('tolerance',.55)
    old_dist=math.dist(start,end)
    delta=old_dist-math.dist(obs.pos,end)
    if phase=='combat':
        fighting=next((t for t in foes if t.hp>0 and t.distance(obs.pos)<4.5),None)
        progress=not fighting or fighting.hp<previous.get('foe_hp',0)
    elif phase=='wait':
        progress=obs.grounded and not obs.locked
    elif phase=='evade':
        progress=math.dist(start,obs.pos)>.5
    elif phase in ('walk','sprint','align','hop'):
        progress=not lost and (reached or delta>min(.35,old_dist*.5))
    elif phase in ('wall-recovery','settle'):
        progress=reached or (obs.grounded and delta>.4) or obs.pos[1]>start[1]+2.
    else:
        support=previous.get('support')
        progress=bool(obs.grounded and support and support[0]-.12<=obs.pos[0]<=support[1]+.12
                      and abs(obs.pos[1]-support[2])<=.6)
        if not progress and not obs.grounded:
            progress=math.dist(obs.pos,start)>1.2 and not lost
        approach=previous.get('takeoff')
        if approach and math.dist(start,approach)>.45 and math.dist(obs.pos,approach)<.4 and not lost:
            # An intermediate check may have stopped the request before the jump.
            progress=True
        if not progress and previous.get('edge'):
            failed=meta['failed'].setdefault(previous['edge'],[])
            failed.append(previous['variant'])
            if len(failed)>=max_retries:raise Unsafe('同一跳台多次未落稳')
    meta['stalled']=0 if progress else meta['stalled']+1
    if meta['stalled']>=max_retries:raise Unsafe('多次未取得有效进展')
    # Catch back-and-forth motion even when every individual approach succeeded.
    trail=meta['trail']
    tile=[round(obs.pos[0]*2),round(obs.pos[1]*2)]
    trail.append(tile)
    del trail[:-10]
    if len(trail)>=8 and len({tuple(v) for v in trail[-8:]})<=2 and phase not in ('combat','wait'):
        raise Unsafe('重复往返，停止当前路线')
    meta['pending']=None


def frame_memory(memory,obs,goal,tolerance):
    identity=[obs.scene,*goal,round(tolerance,3)]
    current=memory.get('pilot_nav')
    if not isinstance(current,dict) or current.get('objective')!=identity:
        current=dict(objective=identity,steps=0,stalled=0,failed={},trail=[],damage=0,hurt_streak=0)
        memory['pilot_nav']=current
    return current


class Decision:
    def __init__(self,obs,meta,world,foes,goal,tolerance,min_hp,silk,combat,search_limit):
        self.obs=obs
        self.m=meta
        self.w=world
        self.foes=foes
        self.goal=goal
        self.tolerance=tolerance
        self.min_hp=min_hp
        self.silk=silk
        self.combat=combat
        self.limit=search_limit
        self.x,self.y=obs.pos
        self.p=standing(world,obs) if obs.grounded else None
        self.retry=meta['stalled']

    def issue(self,phase,end,words,*,pre=None,**extra):
        ms=length(words)
        if ms>6000:raise Unsafe('动作超过六秒，当前无可靠分段点')
        if ms<1000:words=words+[f'{1000-ms}:-:control']
        if pre is None:
            pre=stand_check(self.p,self.x,self.y,self.obs.hp) if self.p else check(
                self.x,self.y,self.obs.hp,self.obs.grounded)
        command=' '.join(['here='+self.obs.scene,pre,*words])
        self.m['steps']+=1
        self.m['phase']=phase
        self.m['pending']=dict(start=list(self.obs.pos),end=list(end),phase=phase,hp=self.obs.hp,
                               stamp=self.obs.stamp,**extra)
        return command

    def walk(self,target,*,precision=False,guard=True,tag=None):
        if not self.p:raise Unsafe('未确认站立平台')
        target=self.p.inset(target)
        if target is None:raise Unsafe('当前平台不足以保留横向制动余量')
        sign=1 if target>=self.x else -1
        side='r' if sign>0 else 'l'
        d=abs(target-self.x)
        sprint=('dash' in self.obs.skills and not self.retry and d>21.5 and guard)
        d=min(d,34. if sprint else (30. if self.retry==0 else 7. if self.retry==1 else 3.))
        x=self.x+sign*d
        if sprint and abs(x-target)<3.5:x=target-sign*3.5
        x=self.p.inset(x)
        d=abs(x-self.x)
        if d<.02:raise Unsafe('无法在现有台面继续接近')
        combat_guard=guard and d>=7 and not self.retry
        if precision or self.retry>=2 or d<.26:
            # ~ would immediately consider a sub-0.18 correction complete.
            aim=f'{side}:x{">" if sign>0 else "<"}{number(x)}'
            if d<.18:aim=side
            cap=max(25,round((d/SPEED+(.15 if d>=.18 else 0))*1000))
        else:
            aim=horizontal(x,sprint)+(':danger' if combat_guard else '')
            cap=round((d/SPEED*1.22+.4)*1000)
        if self.retry>=3 and d>1. and not self.foes:
            # Last retry is a short ordinary hop over a confirmed, clear floor.
            # Never delegate an unbounded jump or assume another unlocked skill.
            local=list(self.w.window(min(self.x,x)-.4,self.p.z+.02,max(self.x,x)+.4,self.p.z+8.))
            if not local and min(self.p.margin(x),self.p.margin(self.x))>1.:
                return self.issue('hop',(x,self.p.y),[f'100:{side}j',f'520:~{number(x)}:land','700:-:control'])
        return self.issue(tag or ('sprint' if sprint else 'align' if precision else 'walk'),
                          (x,self.p.y),[f'{min(cap,5640)}:{aim}','105:-'],
                          tolerance=.12 if precision else .4)



    def enemy_response(self):
        if not self.foes:return None
        nearest=self.foes[0]
        now=nearest.distance(self.obs.pos)
        soon=nearest.distance(self.obs.pos,.28)
        if min(now,soon)>3.1:return None
        if self.obs.hp<=max(self.min_hp,nearest.risk+1) or nearest.risk>=self.obs.hp-1:
            raise Unsafe('当前生命值不足以接近伤害源')
        if not self.obs.grounded:
            if min(now,soon)<1.3:raise Unsafe('空中近距离伤害源')
            return None
        if not self.p:raise Unsafe('有近敌且脚下平台未知')
        if sum(t.distance(self.obs.pos)<3.2 for t in self.foes)>2:
            raise Unsafe('近距离多目标，无法可靠通行')
        sign=1 if nearest.x>=self.x else -1
        if min(now,soon)<1.4 and (not nearest.hp or soon+.25<now):
            retreat=self.p.limit(self.x-sign*2.15)
            if abs(retreat-self.x)>1.2 and all(t.distance((retreat,self.y),.25)>1.25 for t in self.foes):
                return self.walk(retreat,guard=False,tag='evade')
            raise Unsafe('有近距离来袭物且无安全退路')
        if not nearest.hp:
            return self.issue('avoid',self.obs.pos,['220:-:danger','780:-:control'])
        if not self.combat:raise Unsafe('敌人在近身范围且未启用应对')
        if self.obs.near.get('prompt') or any('chime' in str(s.get('name','')).lower() and s.get('xy') and
            math.dist(xy(s['xy']),self.obs.pos)<5 for s in self.obs.near.get('samples',[])):
            raise Unsafe('近敌与可交互目标重合，不进行盲击')
        if abs(nearest.y-self.y)>3.7:return None
        if nearest.hp>max(45,amount(self.obs.player.get('nailDamage') or 5)*10):
            raise Unsafe('高生命目标需要独立战斗策略')
        side='r' if sign>0 else 'l'
        facing='>' if sign>0 else '<'
        up=nearest.y>self.y+1.25 and abs(nearest.x-self.x)<2.2
        attack='ua' if up else 'a'
        turn=not up and (('g'+facing) not in self.obs.text)
        if turn and self.p.margin(self.x+sign*.48)<.05:
            raise Unsafe('平台边缘不足以转身出招')
        cmd=[]
        if turn:cmd.append('43:'+side)
        # Re-check hp and groundedness before a new attack. No auto-chase.
        still=check(self.x,self.y,self.obs.hp,True,.85,.85,.6)
        cmd.extend(['75:'+attack,'235:-',still,'75:'+attack,'235:-',still,'75:'+attack,'385:-:control'])
        return self.issue('combat',self.obs.pos,cmd,foe_hp=nearest.hp)

    def floor_boundary(self,target):
        """Live downward samples can veto an apparently flat section of a stale map."""
        sample=self.obs.near.get('floor')
        if not isinstance(sample,list) or len(sample)!=33:return target
        ox,oy=xy(self.obs.near.get('here') or self.obs.pos)
        sign=1 if target>=self.x else -1
        for i in range(1,17):
            px=ox+i*sign
            if (px-target)*sign>.05:break
            v=sample[16+i*sign]
            if v is None:continue
            v=float(v)
            if v<0 or abs(oy+.32-v-self.p.z)>1.1:
                ahead=(px-self.x)*sign
                if ahead<1.6:raise Unsafe('地面探测与地图不符，前方有缺口或墙')
                return px-sign*1.15
        return target

    def obstacle(self,destination,moving=False):
        """Check nearby active threats on the intended horizontal line and at landing."""
        goal_x,goal_y=destination
        sign=1 if goal_x>self.x else -1
        checks=[]
        for foe in self.foes:
            for dt in (0.,.35,.75):
                dx=(foe.x+dt*foe.vx-self.x)*sign
                if dx<-.4 or dx>abs(goal_x-self.x)+foe.halfw+1.25:continue
                y=foe.y+foe.vy*dt
                if not moving and abs(y-self.y)>2.8+foe.halfh:continue
                if moving and (y<min(goal_y,self.y)-foe.halfh-2 or y>max(goal_y,self.y)+foe.halfh+5.5):continue
                if abs(foe.x+foe.vx*dt-goal_x)<foe.halfw+1.7 or dx>=0:checks.append((dx,foe))
        if not checks:return None
        dist,foe=min(checks,key=lambda r:r[0])
        if moving:
            if foe.hp or abs(foe.vx)+abs(foe.vy)>.05:
                return self.issue('avoid',self.obs.pos,['220:-:danger','780:-:control'])
            raise Unsafe('落点或跳跃通道有伤害源')
        stop=self.x+sign*max(0,dist-foe.halfw-2.65)
        if abs(stop-self.x)<.16:
            return self.issue('avoid',self.obs.pos,['220:-:danger','780:-:control'])
        return self.walk(stop,guard=False)

    def wall_recovery(self):
        if 'wall' not in self.obs.skills or not ({'C','W'} & set(self.obs.flags)):return None
        if self.goal[1]<self.y-.6:return None
        z=self.y-FOOT
        near=list(self.w.window(self.x-4.,z-.05,self.x+4.,z+8.1))
        options=[]
        for l,b,r,t,k,_ in near:
            if k!='solid' or b>z+1 or t<z+1.:continue
            for side,edge in ((1,l),(-1,r)):
                if .235<=(edge-self.x)*side<.65:
                    if any(a-.08<edge<c+.08 and low<z+5.5 and top>z for a,low,c,top in self.w.forbid):continue
                    options.append((abs(edge-self.x),side,edge,t))
        if not options:return None
        _,sign,edge,top=min(options)
        contact=edge-sign*(HALF+.012)
        if abs(contact-self.x)>.10:return None
        dest=next((q for q in self.w.platforms if abs(q.z-top)<.04 and
                   abs((q.left-PAD if sign>0 else q.right+PAD)-edge)<.045),None)
        final=bool(dest and 1<top-z<5.32)
        if not final and top-z<5.9:return None
        ys=landing('jump',24,round(top-z,5)) if final else profile('jump',24)[:25]
        if not ys:return None
        u=dest.limit(edge+sign*1.1) if final else contact
        trace=[(contact,z)]
        for j,dy in enumerate(ys[1:]):
            last=trace[-1][0]
            if j<5:new=last-sign*DT*(25-j*(25-SPEED)/15)
            else:new=last+sign*min(DX,abs(u-last))
            trace.append((new,z+dy))
        if abs(trace[-1][0]-u)>.04 or hits(trace,near):return None
        side='r' if sign>0 else 'l'
        if final:
            cmd=[f'390:{side}j',f'440:{side}:x{">" if sign>0 else "<"}{number(u)}','790:-:control']
            return self.issue('wall-recovery',dest.pose(u),cmd)
        # One kick only. Check same-wall contact on the next independent observation.
        return self.issue('wall-recovery',(u,self.y+ys[-1]),[f'370:{side}j',f'670:{side}:wall'])

    def settle(self):
        if self.obs.locked:
            if self.obs.grounded:return self.issue('wait',self.obs.pos,['1250:-:control'])
            raise Unsafe('空中处于不可控动作')
        recovery=self.wall_recovery()
        if recovery:return recovery
        if 'V' in self.obs.flags or 'D' in self.obs.flags or 'P' in self.obs.flags:
            raise Unsafe('升腾、冲刺或伞降仍在进行，无法重新起跳')
        vx,vy=self.obs.velocity
        if abs(vx)>12 or vy>3.:raise Unsafe('当前空中速度超出接地预测范围')
        options=[]
        for dest in self.w.platforms:
            height=self.y-dest.y
            if height<-.05 or height>12:continue
            u=dest.limit(self.x)
            if abs(u-self.x)>2.55:continue
            if abs(u-self.x)>.15:u=dest.limit(u+math.copysign(.6,u-self.x))
            trace=[(self.x,self.y-FOOT)]
            current=self.x
            z=self.y-FOOT
            speed=vy
            for j in range(50):
                speed=max(-30.,speed-1.2)
                z+=speed*DT
                current+=max(-DX,min(DX,u-current))
                trace.append((current,max(z,dest.z)))
                if z<=dest.z:break
            if z>dest.z or abs(u-current)>.08 or dest.margin(u)<0:continue
            walls=list(self.w.window(min(u,self.x)-.5,dest.z-.02,max(u,self.x)+.5,self.y+1.))
            if hits(trace,walls):continue
            options.append((height+abs(u-self.x),u,dest))
        if not options:raise Unsafe('空中没有可核对的落地点')
        _,u,dest=min(options,key=lambda v:v[0])
        words=[] if abs(u-self.x)<.18 else [f'630:~{number(u)}:land']
        return self.issue('settle',dest.pose(u),words+['1050:-:control'])

    def choose_variant(self,original):
        """Change a failed trajectory, keeping the same physical landing support."""
        landing_id=edge_id(original['start'],original['end'])
        failed=self.m['failed'].get(landing_id,[])
        identity=move_id(original)
        if identity not in failed:return original,landing_id,identity
        dest=self.w.snap(*original['end'])
        if not dest:raise Unsafe('原落点已经失效')
        for a,b in subplatforms(self.p,dest):
            generators=[]
            if 'double' in self.obs.skills:generators.append(lambda:flight(self.w,a,b,'double',18))
            generators.extend((lambda hold=n:flight(self.w,a,b,'jump',hold)) for n in (36,24,17,14,10,7,4))
            generators.append(lambda:mantle(self.w,a,b))
            if 'wall' in self.obs.skills:generators.append(lambda:wall(self.w,a,b))
            if 'dash' in self.obs.skills:
                generators.extend((lambda:flight(self.w,a,b,'dash',17),lambda:flight(self.w,a,b,'dash',5)))
                if 'double' in self.obs.skills:generators.append(lambda:flight(self.w,a,b,'double-dash',18))
            if 'soar' in self.obs.skills and self.silk:generators.append(lambda:soar(self.w,a,b,'double' in self.obs.skills))
            # Keep the actual wall and opposite edge intact. Restricting the
            # launch interval forces a closer stance and rechecks the same kick.
            sign=1 if b.left>a.right else -1
            if 'wall' in self.obs.skills and original['action']=='wall':
                for width in (.55,.25,.12):
                    if a.right-a.left<=width:continue
                    narrow=Platform(a.right-width,a.right,a.z) if sign>0 else Platform(a.left,a.left+width,a.z)
                    generators.append(lambda src=narrow:wall(self.w,src,b))
            if original['action'] in ('double','double-dash','dash','jump'):
                for shift in (.25,.50,.85):
                    if a.right-a.left<=shift+.25:continue
                    narrow=Platform(a.left,a.right-shift,a.z) if sign>0 else Platform(a.left+shift,a.right,a.z)
                    kind=original['action']
                    generators.append(lambda src=narrow,k=kind:flight(self.w,src,b,k,
                                      {'jump':24,'double':18,'dash':17,'double-dash':18}[k]))
            for make in generators:
                option=make()
                if option is None:continue
                move=compile_move(self.w,option,self.p,dest)
                signature=move_id(move)
                if signature not in failed:return move,landing_id,signature
        raise Unsafe('没有其他通过碰撞检查的跳法')

    def reanchor(self,move):
        """Recompute a sensitive takeoff from the actual pose or just inside the lip."""
        if move['action'] not in ('jump','double','mantle','drop'):
            return None
        dest=self.w.stance(*move['end'])
        if not dest:return None
        target=move['start'][0]
        anchors=[]
        if abs(self.x-target)<=.4 and self.p.margin(self.x)>=.05:
            anchors.append(self.x)
        inward=self.p.inset(target,.23)
        if inward is not None:anchors.append(inward)
        # A longer gap can need the last usable strip of the departure ledge.
        # Keep at least the entire steering margin on both platforms.
        edge=self.p.right if move['end'][0]>target else self.p.left
        for margin in (.23,.19):
            near_edge=self.p.inset(edge,margin)
            if near_edge is not None:anchors.append(near_edge)
        variants=[('jump',n) for n in (24,36,14,10,17,7,4,12,18,21)]
        if 'double' in self.obs.skills:variants.append(('double',18))
        for x in dict.fromkeys(anchors):
            for a,b in subplatforms(self.p,dest):
                if a.margin(x)<0:continue
                launch=Platform(x,x,a.z)
                if move['action']=='mantle':
                    # Check approach uncertainty on the actual ledge, rather
                    # than translating the old mantle through a wall.
                    trials=[mantle(self.w,Platform(x+dx,x+dx,a.z),b)
                            if a.margin(x+dx)>=0 else None for dx in (0.,-.18,.18)]
                    if all(trials) and trials[0].margin>=STEER_PAD:
                        new=compile_move(self.w,trials[0],self.p,dest)
                        new['offsetTolerance']=[.18,.18]
                        edge=edge_id(new['start'],new['end'])
                        signature=move_id(new)
                        if signature not in self.m['failed'].get(edge,()):
                            return new,edge,signature
                    continue
                for kind,hold in variants:
                    trial=flight(self.w,launch,b,kind,hold)
                    if not trial or dest.margin(trial.end[0])<STEER_PAD:continue
                    new=compile_move(self.w,trial,self.p,dest)
                    if min(new.get('offsetTolerance') or (0,))<.05:continue
                    edge=edge_id(new['start'],new['end'])
                    signature=move_id(new)
                    if signature not in self.m['failed'].get(edge,()):
                        return new,edge,signature
        return None

    def through_jump(self,move):
        """Jump on a checked run-up and keep moving on the far deck before stopping.

        A very long gap can have enough support for a moving footfall while a
        stationary stop there would overlap the edge. Never stop at first contact.
        """
        if move['action']!='jump' or self.retry:return None
        q=self.w.stance(*move['end'])
        if not q or self.p.right-self.p.left<1.25:return None
        sign=1 if q.left>self.p.right else -1
        edge=sign*(self.p.right if sign>0 else self.p.left)
        lip=sign*(q.left if sign>0 else q.right)
        if lip-edge<3.5:return None
        side='r' if sign>0 else 'l'
        cmp='>' if sign>0 else '<'
        for hold in (36,24,17,14,10,7):
            ys=landing('jump',hold,round(q.z-self.p.z,5))
            if not ys:continue
            length_x=(len(ys)-1)*DX
            low=max(lip+.003-length_x,edge-.50)
            high=min(edge-.01,low+.185)
            if high-low<DX+.005:continue
            # Every possible origin inside the guard must bring the body onto
            # the destination by the first descending contact, not just its toe.
            if min(q.margin(sign*(x+length_x)) for x in (low,high))<.001:continue
            u=sign*max(lip+.85,high+length_x+.55)
            if q.margin(u)<.50:continue
            centre=(low+high)/2
            path=[(sign*(centre+i*DX),self.p.z+dy) for i,dy in enumerate(ys)]
            path.append((u+sign*.32,q.z))
            xs=[x for x,z in path]
            obstacles=list(self.w.window(min(xs)-.5,min(q.z,self.p.z)-.02,
                                         max(xs)+.5,self.p.z+max(ys)+HEIGHT+.08))
            if hits(path,obstacles,wide=(high-low)/2):continue
            stage=sign*(low-.83)
            if self.p.margin(stage)<STEER_PAD:continue
            if abs(stage-self.x)>.32:
                return self.obstacle((stage,self.p.y)) or self.walk(self.floor_boundary(stage))
            if abs(self.floor_boundary(sign*high)-sign*high)>.04:return None
            threat=self.obstacle((u,q.y),moving=True)
            if threat:return threat
            window=check(sign*centre,self.p.y,self.obs.hp,True,(high-low)/2,(high-low)/2,.25)
            run=math.ceil((sign*u-low)/SPEED*1000)-hold*20+240
            words=[f'320:{side}:x{cmp}{number(sign*low)}',window,
                   f'{hold*20}:{side}j',f'{run}:{side}:x{cmp}{number(u)}',
                   '660:-:control',check(u,q.y,self.obs.hp,True,.36,.36,.28)]
            return self.issue('jump',q.pose(u),words,edge=edge_id(move['start'],move['end']),
                              variant=' '.join(words),support=q.span(),takeoff=self.p.pose(sign*centre))
        return None

    def cross_to_interior(self,move):
        """When even a running jump is too tight, try a deep landing with a learned dash."""
        if self.retry or 'dash' not in self.obs.skills or move['action'] not in ('jump','drop'):
            return None
        deck=self.w.stance(*move['end'])
        if not deck or deck.right-deck.left<2.2:return None
        sign=1 if move['end'][0]>move['start'][0] else -1
        x=deck.inset(self.x+sign*16.4,1.0)
        if x is None or (x-self.x)*sign<12.0:return None
        # Import lazily: motion also reuses navigator's pure observation parser.
        if __package__:
            from . import motion
        else:
            extra_path=_dir not in sys.path
            if extra_path:sys.path.insert(0,_dir)
            try:
                import motion
            finally:
                if extra_path:sys.path.pop(0)
        try:
            trial=motion.Planner(self.obs,(x,deck.y),False,0).solve('platform')
        except Unsafe:
            return None
        if not trial or trial.get('action') not in ('dash','double-dash'):return None
        if trial.get('support')!=deck.span():return None
        response=self.obstacle(trial['end'],moving=True)
        if response:return response
        words=trial['keys'].split()
        return self.issue(trial['action'],trial['end'],words[2:],pre=words[1],
                          edge=edge_id(move['start'],move['end']),variant=' '.join(words[2:]),
                          support=deck.span(),takeoff=self.p.pose(trial['takeoff']))

    def move_words(self,move):
        words=move['keys'].split()[1:]
        if move['action']!='soar':return words
        if 'soar' not in self.obs.skills or self.silk<1:raise Unsafe('缺少原生升腾能力或可用丝')
        trigger=move['soarCancelAt']
        rise=trigger-self.y
        if rise<6.6:raise Unsafe('升腾没有足够取消空间')
        # Bound charge + ascent + explicit native cancel. Never truncate an ascent.
        wait=math.ceil((2.84+rise/33.)*1000)
        words[0]=f'{wait}:%{number(trigger)}'
        words.insert(1,check(move['start'][0],trigger,self.obs.hp,False,.4,.4,1.5))
        words=[('680:-:control' if w=='1550:-:control' else w) for w in words]
        if length(words)>6000:raise Unsafe('该升腾超出六秒可核对窗口')
        return words

    def act(self):
        if self.obs.locked:return self.settle()
        threat=self.enemy_response()
        if threat:return threat
        if not self.obs.grounded:return self.settle()
        if not self.p:raise Unsafe('当前位置的静态碰撞与站立状态不一致')
        if self.p.left<=self.goal[0]<=self.p.right and abs(self.goal[1]-self.p.y)<=self.tolerance:
            fine=abs(self.goal[0]-self.x)<.35
            if fine and abs(self.goal[0]-self.x)>.02:
                return self.walk(self.goal[0],precision=True)
        route=plan(self.w,self.obs.pos,self.goal,self.obs.skills,self.silk,limit=self.limit)
        segments=route['segments']
        if not segments:raise Unsafe(blocked_reason(self.w,self.obs.pos,self.goal))
        first=segments[0]
        paths=[m for m in segments if m['action'] not in ('walk','sprint')]
        if not paths:
            if route['status']=='partial':
                before=math.dist(self.obs.pos,self.goal)
                if before-math.dist(segments[-1]['end'],self.goal)<.4:
                    raise Unsafe('未连通目标平台')
            dest=first['end']
            return self.obstacle(dest) or self.walk(self.floor_boundary(dest[0]))
        original=paths[0]
        move,key,signature=self.choose_variant(original)
        takeoff=move['start']
        if not self.retry and (self.p.margin(takeoff[0])<STEER_PAD or
                               .04<abs(takeoff[0]-self.x)<.36 or move.get('margin',1.)<STEER_PAD):
            adjusted=self.reanchor(move)
            if adjusted:
                move,key,signature=adjusted
                takeoff=move['start']
        if move.get('margin',1.)<STEER_PAD-.001:
            running=self.through_jump(move) or self.cross_to_interior(move)
            if running:return running
            raise Unsafe('落点未留足台沿制动余量')
        dx=takeoff[0]-self.x
        if abs(takeoff[1]-self.y)>.33:raise Unsafe('需先确认起跳台面')
        limits=move.get('offsetTolerance')
        if limits:
            left,right=[max(.035,min(.21,n)) for n in limits]
        else:left=right=.18
        exact=takeoff[0]-left<=self.x<=takeoff[0]+right
        can_link=not exact and .45<abs(dx)<8. and min(left,right)>=.18 and not self.retry
        if not exact:
            response=self.obstacle(takeoff)
            if response:return response
            x=self.floor_boundary(takeoff[0])
            if not can_link or abs(x-takeoff[0])>.05:
                return self.walk(x,precision=abs(dx)<.42,guard=abs(dx)>=7.)
        response=self.obstacle(move['end'],moving=True)
        if response:return response
        words=self.move_words(move)
        permitted=check(*takeoff,self.obs.hp,True,left,right,.34)
        pre=permitted
        if can_link:
            approach=[f'{math.ceil(abs(dx)/SPEED*1250)+330}:~{number(takeoff[0])}',permitted]
            if length(approach+words)>6000:return self.walk(takeoff[0])
            words=approach+words
            pre=stand_check(self.p,self.x,self.y,self.obs.hp)
        return self.issue(move['action'],move['end'],words,pre=pre,
                          edge=key,variant=signature,support=move.get('support'),takeoff=takeoff)



def navigate(s,memory,x,y,*,skills=None,tolerance=1.0,min_hp=3,max_retries=4,
             silk_reserve=0,combat=True,max_steps=90,search_limit=120,expected_scene=None):
    """Return a single bounded Pad input plan, DONE or STOP <reason>.

    No files are opened and no input is sent. Pass consecutive snapshots of one
    objective. Only memory['pilot_nav'] is modified. skills=None uses room.player.
    If skills is supplied it is a whitelist, with explicit unlock=false respected.
    """
    meta=None
    try:
        if not isinstance(s,dict) or not isinstance(memory,dict):raise Unsafe('需要快照字典与局部记忆字典')
        goal=coords((x,y),2)
        tolerance=float(tolerance)
        if not math.isfinite(tolerance) or tolerance<=0:raise Unsafe('容差必须为正数')
        min_hp=max(1,amount(min_hp))
        max_retries=max(1,amount(max_retries))
        obs=observe(s,skills)
        if expected_scene is not None and obs.scene!=expected_scene:raise Unsafe('目标场景不匹配')
        meta=frame_memory(memory,obs,goal,tolerance)
        if obs.hp<min_hp:raise Unsafe('生命值低于导航下限')
        foes=threats(obs)
        world=scene_field(obs,foes)
        if obs.grounded and not obs.locked and math.dist(obs.pos,goal)<=tolerance:
            src=standing(world,obs)
            dest=world.stance(*goal)
            if not dest or abs(src.z-dest.z)>.009 or max(src.left,dest.left)>=min(src.right,dest.right):
                raise Unsafe('目标未在同一已确认站台')
            meta.update(pending=None,phase='done',reason='')
            return 'DONE'
        if meta.get('phase')=='stop':return 'STOP '+meta['reason']
        if meta['steps']>=amount(max_steps):raise Unsafe('达到本段导航步数上限')
        predict_progress(meta,obs,foes,max_retries)
        if meta['damage']>=max(2,obs.hp//2):raise Unsafe('本段累计损伤过高')
        silk=max(0,obs.silk-amount(silk_reserve))
        actor=Decision(obs,meta,world,foes,goal,tolerance,min_hp,min(3,silk),combat,amount(search_limit))
        return actor.act()
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,ZeroDivisionError) as error:
        reason=str(error) if isinstance(error,Unsafe) else '输入快照或路线参数无效'
        if meta is not None:
            meta.update(phase='stop',reason=reason,pending=None)
        return 'STOP '+reason
