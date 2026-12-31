"""Offline Silksong movement hints. No runtime, input, save or network integration."""
from __future__ import annotations

import argparse
import collections
import heapq
import itertools
import json
import math
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).resolve().parent
# Hero_Hornet solid BoxCollider2D and Physics2DSettings, revision 33502.
DT, G, RUN, JUMP, TERMINAL = .02, 60., 8.25, 18.6, 30.
HALF, HEIGHT, FOOT = .25, 2.078899, 1.552686
STEP, MARGIN = DT*RUN, .035
PAD = HALF + MARGIN
FULL, DJ = 9, 4
NORMAL = ('jump','drop')
ABILITIES = ('double','dash','wall','soar')
SILK_COST, SOAR_V, CANCEL, CAST_RAY = 1, 33., .2, 350.


def read(path):
    return json.loads(path.read_bytes())


def load_unity():
    from extract import ROOT, UnityPy, rotate, script_map
    folder=ROOT/'aa'/'StandaloneWindows64'
    if not folder.is_dir():
        raise ValueError('请将 SILKSONG_GAME_ROOT 指向含游戏主程序的安装目录。')
    revision=str(read(ROOT/'BuildMetadata.json')['revision'])
    if revision!='33502':
        raise ValueError('当前数据仅核对过 33502，其他版本请重新核实参数。')
    return folder,UnityPy,rotate,script_map(folder)


def native():
    folder,unity,_,scripts=load_unity()
    globals_=unity.load(str(folder.parents[2]/'globalgamemanagers'))
    config={o.type.name:o.read_typetree() for o in globals_.objects if o.type.name in ('TimeManager','Physics2DSettings')}
    step=config['TimeManager']['Fixed Timestep']
    physics=config['Physics2DSettings']
    result={'dt':step['m_Count']*step['m_Rate']['m_Denominator']/step['m_Rate']['m_Numerator'],
            'gravity':physics['m_Gravity']['y'],'contact':physics['m_DefaultContactOffset']}
    env=unity.load(str(folder/'heroloading_assets_all.bundle'))
    f,hero=next((f,o.read_typetree()) for f in env.assets for o in f.objects.values() if o.type.name=='MonoBehaviour'
        and scripts.get(f.script_types[o.serialized_type.script_type_index].local_identifier_in_file)=='HeroController')
    fields=('RUN_SPEED JUMP_SPEED JUMP_STEPS JUMP_STEPS_MIN DOUBLE_JUMP_RISE_STEPS DOUBLE_JUMP_FALL_STEPS '
            'DEFAULT_GRAVITY MAX_FALL_VELOCITY AIR_HANG_ACCEL AIR_HANG_GRAVITY MAX_FALL_VELOCITY_DJUMP '
            'DASH_SPEED DASH_TIME AIR_DASH_TIME WJLOCK_STEPS_SHORT WJLOCK_STEPS_LONG WJ_KICKOFF_SPEED '
            'WALLJUMP_RAY_LENGTH JUMP_SPEED_UPDRAFT_EXIT DOWNSPIKE_REBOUND_SPEED DOWNSPIKE_REBOUND_STEPS')
    result.update({k:hero[k] for k in fields.split()})
    go=f.objects[hero['m_GameObject']['m_PathID']].read_typetree()
    for c in go['m_Component']:
        obj=f.objects[c['component']['m_PathID']]
        if obj.type.name=='BoxCollider2D':
            box=obj.read_typetree()
            if not box['m_IsTrigger']:
                result['width']=box['m_Size']['x']
                result['height']=box['m_Size']['y']
                result['foot']=box['m_Size']['y']/2-box['m_Offset']['y']
    ptr=f.objects[hero['superJumpFSM']['m_PathID']].read_typetree()['fsmTemplate']
    cab=f.externals[ptr['m_FileID']-1].path.split('/')[-1]
    for file in sorted(folder.glob('fsmtemplates*shared.bundle'),key=lambda p:p.name!='fsmtemplates_assets_shared.bundle'):
        env=unity.load(str(file))
        for data in env.assets:
            if data.name!=cab:continue
            m=data.objects[ptr['m_PathID']].read_typetree()['fsm']
            for typ in ('intVariables','floatVariables'):
                for v in m['variables'][typ]:
                    if v['name'] in ('Silk Cost','Jump Speed','Charge Time','Cancelable Time'):result[v['name']]=v['value']
        if 'Silk Cost' in result:break
    expected={'dt':DT,'gravity':-G,'RUN_SPEED':RUN,'JUMP_SPEED':JUMP,'JUMP_STEPS':FULL-1,
              'DOUBLE_JUMP_RISE_STEPS':DJ,'DOUBLE_JUMP_FALL_STEPS':4,'MAX_FALL_VELOCITY':TERMINAL,
              'foot':FOOT,'height':HEIGHT,'width':2*HALF,'Jump Speed':SOAR_V,'Charge Time':.8,
              'Silk Cost':SILK_COST,'Cancelable Time':CANCEL,'DASH_SPEED':28,'AIR_DASH_TIME':.02,
              'WJ_KICKOFF_SPEED':25,'WJLOCK_STEPS_LONG':15,'WJLOCK_STEPS_SHORT':5}
    result['mismatches']=[k for k,v in expected.items() if not math.isclose(result.get(k,math.inf),v,abs_tol=1e-5)]
    return result


def survey(room):
    """Store only derived hazard bounds and interaction hints. Never writes to the install."""
    folder,unity,rotate,scripts=load_unity()
    path=folder/'scenes_scenes_scenes'/(room.lower()+'.bundle')
    env=unity.load(str(path))
    result=dict(spikes=[],winds=[],pods=[],noSoar=[],noCling=[],noMantle=[],doors=[],curves={},
                normalObjects=[],normalSpikes=[],revision='33502')
    for f in env.assets:
        if f.name.endswith('.sharedAssets'):continue
        objects=f.objects
        types={i:scripts.get(f.script_types[t.script_type_index].local_identifier_in_file)
               for i,t in enumerate(f.types) if t.class_id==114 and t.script_type_index>=0}
        @lru_cache(None)
        def tree(i):return objects[i].read_typetree()
        @lru_cache(None)
        def chain(gid):
            t=tree(tree(gid)['m_Component'][0]['component']['m_PathID'])
            pid=t['m_Father']['m_PathID']
            return [(t,gid)]+(chain(tree(pid)['m_GameObject']['m_PathID']) if pid else [])
        def world(gid,x=0,y=0):
            p=(x,y,0.)
            for t,_ in chain(gid):p=rotate(p,t)
            return [round(v,3) for v in p[:2]]
        def components(gid):
            return [objects[c['component']['m_PathID']] for c in tree(gid)['m_Component']]
        def strips(gid,b):
            # Bound each vertical cross-section separately. A single large polygon AABB
            # would close e.g. the entire lower tunnel left of the starting room.
            ox,oy=(b['m_Offset'][k] for k in 'xy')
            for loop in b['m_Points']['m_Paths']:
                pts=[world(gid,p['x']+ox,p['y']+oy) for p in loop]
                if not pts:continue
                ux={x for x,_ in pts}
                xx=sorted(ux | {n/4 for n in range(math.floor(min(ux)*4)+1,math.ceil(max(ux)*4))})
                for a,c in zip(xx,xx[1:]):
                    edges=[]
                    for (x,y),(u,v) in zip(pts,pts[1:]+pts[:1]):
                        if min(x,u)<(a+c)/2<max(x,u):
                            slope=(v-y)/(u-x)
                            edges.append((y+((a+c)/2-x)*slope,y+(a-x)*slope,y+(c-x)*slope))
                    edges.sort()
                    for left,right in zip(edges[::2],edges[1::2]):
                        yield [a,round(min(left[1:]),3),c,round(max(right[1:]),3)]
        def bounds(gid,b,kind):
            x,y=(b['m_Offset'][k] for k in 'xy')
            if 'm_Size' in b or 'm_Radius' in b:
                sx,sy=([b['m_Size'][k]/2 for k in 'xy'] if 'm_Size' in b else [b['m_Radius']]*2)
                points=[world(gid,x+i,y+j) for i in (-sx,sx) for j in (-sy,sy)]
            elif 'm_Points' in b:
                paths=b['m_Points']['m_Paths'] if kind=='PolygonCollider2D' else [b['m_Points']]
                points=[world(gid,x+p['x'],y+p['y']) for path in paths for p in path]
            else:return None
            if not points:return None
            xx,yy=zip(*points)
            return [min(xx),min(yy),max(xx),max(yy)]
        normal=set()
        for obj in objects.values():
            if types.get(obj.type_id)!='TestGameObjectActivator':continue
            ctrl=tree(obj.path_id)
            groups=ctrl.get('playerDataTest',{}).get('TestGroups') or []
            tests=[test for group in groups for test in group.get('Tests',[])]
            if len(tests)!=1 or tests[0].get('FieldName')!='blackThreadWorld' or tests[0].get('Type')!=0:continue
            key='deactivateGameObject' if tests[0].get('BoolValue') else 'activateGameObject'
            dest=ctrl.get(key,{}).get('m_PathID')
            if dest and ctrl.get('m_Enabled') and tree(dest)['m_Name']=='Normal World':
                normal.add(dest)
        for obj in objects.values():
            kind=types.get(obj.type_id)
            if kind=='BouncePod':
                gid=tree(obj.path_id)['m_GameObject']['m_PathID']
                if gid and all(tree(i)['m_IsActive'] for _,i in chain(gid)):result['pods'].append(world(gid))
            if not obj.type.name.endswith('Collider2D'):continue
            b=tree(obj.path_id)
            if not b['m_Enabled']:continue
            gid=b['m_GameObject']['m_PathID']
            if not gid:continue
            inactive={i for _,i in chain(gid) if not tree(i)['m_IsActive']}
            if inactive-normal:continue
            g=tree(gid)
            bound=bounds(gid,b,obj.type.name)
            if not bound:continue
            comps=components(gid)
            assigned={types.get(c.type_id):c for c in comps if c.type.name=='MonoBehaviour'}
            if inactive:
                if not b['m_IsTrigger'] and g['m_Layer'] in (8,25,28):
                    result['normalObjects'].append(gid)
                if 'DamageHero' in assigned:
                    damage=tree(assigned['DamageHero'].path_id)
                    if damage['m_Enabled'] and damage.get('hazardType')==2:result['normalSpikes'].append(bound)
                continue
            if 'DamageHero' in assigned:
                damage=tree(assigned['DamageHero'].path_id)
                if damage['m_Enabled'] and (damage.get('hazardType')==2 or 'spike' in g['m_Name'].lower()):
                    result['spikes'].extend(strips(gid,b) if obj.type.name=='PolygonCollider2D' else [bound])
            if obj.type.name=='PolygonCollider2D' and g['m_Layer'] in (8,25,28) and not b['m_IsTrigger']:
                result['curves'].setdefault(str(gid),[]).extend(strips(gid,b))
            if 'NoSuperJumpCollider' in assigned:result['noSoar'].append(bound)
            if 'NonSlider' in assigned:result['noCling'].append(bound)
            if 'NoClamberRegion' in assigned:result['noMantle'].append(bound)
            if g['m_Name']=='Enter Region' and len(chain(gid))>1:
                parent=chain(gid)[1][1]
                if 'updraft' in tree(parent)['m_Name'].lower():
                    for c in components(parent):
                        if types.get(c.type_id)!='PlayMakerFSM':continue
                        v=tree(c.path_id)['fsm']['variables']
                        values={x['name']:x['value'] for typ in ('boolVariables','floatVariables') for x in v[typ]}
                        result['winds'].append(dict(box=bound,speed=values.get('Speed'),conditional=bool(values.get('Start Inactive'))))
            if 'TransitionPoint' in assigned and not tree(assigned['TransitionPoint'].path_id)['isADoor']:
                result['doors'].append(bound)
        tree.cache_clear()
        chain.cache_clear()
    out=BASE/'clearance'
    out.mkdir(exist_ok=True)
    (out/(room+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf-8')
    return result


@dataclass(frozen=True)
class Ledge:
    left: float
    right: float
    floor: float

    def at(self,x):
        return min(max(x,self.left),self.right)

    def point(self,x):
        return [round(x,3),round(self.floor+FOOT,3)]


def cut(parts,a,b):
    result=[]
    for l,r in parts:
        if a>=r or b<=l:result.append((l,r))
        else:
            if l<a:result.append((l,a))
            if b<r:result.append((b,r))
    return result


def slabs(t):
    """Reassemble vertical solids only between observed floor and ceiling edges."""
    events=collections.defaultdict(list)
    for key,sign in [('ceilings',1),('floors',-1)]:
        for l,r,y in t[key]:
            events[l].append((y,sign))
            events[r].append((y,-sign))
    active=collections.Counter()
    last=None
    for x,changes in sorted(events.items()):
        depth=0
        if last is not None:
            for y,delta in sorted(active.items()):
                if not delta:continue
                if depth==0 and delta>0:base=y
                if depth>0 and depth+delta==0:yield (last,base,x,y)
                depth=max(depth+delta,0)
        for y,delta in changes:active[y]+=delta
        last=x


def rect_hit(box,rect):
    a,b,c,d=box
    l,y,r,h=rect
    return a<r and c>l and b<h and y<d


def swept(x,y,u,v):
    # Bounding both poses covers the entire 20 ms displacement, including diagonal corners.
    return (min(x,u)-HALF-.008,min(y,v)+.001,max(x,u)+HALF+.008,max(y,v)+HEIGHT+.015)


def clear_path(samples,walls):
    for (x,y),(u,v) in zip(samples,samples[1:]):
        a,b,c,d=swept(x,y,u,v)
        for l,t,r,h in walls:
            if a<r and c>l and b<h and d>t:return False
    return True


class Geometry:
    def __init__(self,terrain,details,room,normal_world=False):
        self.terrain=terrain
        self.details=details
        self.room=room
        self.uncertain=not details
        self.normal=normal_world
        self.solid=list(slabs(terrain))
        self.roofs=list(self.solid)
        self.avoid=[]
        self.rough=[]
        self.forbid=list(details.get('noCling',[]))
        self.no_soar=details.get('noSoar',[])
        self.gates=details.get('doors',[]) or [g['box'] for g in room['gates'] if g.get('box') and g.get('active') and not g.get('door')]
        tops=list(terrain['floors'])
        for obj in terrain['obstacles']:
            if not obj['active'] and not (self.normal and obj['id'] in details.get('normalObjects',[])):continue
            box=obj['bounds']
            l,b,r,h=box
            if obj['shape']=='box':
                self.solid.append(box)
                if obj['layer']==8:self.roofs.append(box)
                tops.append((l,r,h))
            else:self.rough.extend(details.get('curves',{}).get(str(obj['id']),[box]))
            if 'non slider' in obj['name'].lower():self.forbid.append(box)
        if details:
            self.avoid.extend(details['spikes'])
            if self.normal:self.avoid.extend(details.get('normalSpikes',[]))
        else:
            for m in terrain['markers']:
                if m['kind']=='damage' and m['active'] and m.get('hazardType')==2:
                    x,y=m['x'],m['y']
                    self.avoid.append((x-1,y-1,x+1,y+1))
        self.blockers=self.solid+self.avoid+self.rough+self.gates
        ranges=collections.defaultdict(list)
        for l,r,y in tops:
            if r-l<2*PAD:continue
            allowed=[(l+PAD,r-PAD)]
            for a,b,c,d in self.blockers:
                if d>y+.001 and b<y+HEIGHT+MARGIN and a<r and c>l:
                    allowed=cut(allowed,a-PAD,c+PAD)
                    if not allowed:break
            ranges[y].extend(allowed)
        self.ledges=[]
        for y,parts in sorted(ranges.items()):
            united=[]
            for l,r in sorted(parts):
                if r-l<.04:continue
                if united and l<=united[-1][1]+.001:united[-1][1]=max(r,united[-1][1])
                else:united.append([l,r])
            self.ledges.extend(Ledge(l,r,y) for l,r in united)

    def snap(self,point,horizon=1.65,vertical=1.45):
        x,y=point
        options=[]
        for p in self.ledges:
            dx,dy=p.at(x)-x,p.floor+FOOT-y
            if abs(dx)<=horizon and abs(dy)<=vertical:
                options.append((dx*dx+dy*dy,p))
        return min(options,key=lambda z:z[0])[1] if options else None

    def column(self,x,y):
        """The unmodified ability requires an actual roof. Never infer one from empty sky."""
        foot=y-FOOT
        roof=min((b for a,b,c,d in self.roofs if a<x<c and b>foot+HEIGHT),default=None)
        end=foot+HEIGHT+CAST_RAY if roof is None else roof
        cast=(x-HALF,foot+.01,x+HALF,end-.01)
        reasons=[]
        if not any(p.left<=x<=p.right and abs(p.floor-foot)<.14 for p in self.ledges):
            reasons.append('起点无已核对的站立支撑')
        if self.uncertain:reasons.append('未补充尖刺与禁止升腾区')
        if roof is None or roof-(foot+HEIGHT)>CAST_RAY:reasons.append('未找到射程内挂顶')
        elif not all(any(a<=px<=c and abs(b-roof)<.05 for a,b,c,d in self.roofs)
                     for px in (x-.35,x+.35)):reasons.append('挂顶边缘容错不足')
        for label,items in [('尖刺',self.avoid),('门或过场',self.gates),('禁止升腾区',self.no_soar),
                            ('斜面或异形碰撞框待核',self.rough),('身体侧面受阻',self.solid)]:
            if any(rect_hit(cast,r) for r in items):reasons.append(label)
        if roof and any(a<=x<=c and b-.08<=roof<=d+.08 for a,b,c,d in self.no_soar):
            reasons.append('挂顶禁止升腾')
        return dict(x=round(x,3),standingY=round(y,3),roof=roof,blocked=reasons)


@lru_cache(None)
def motion(kind,hold=FULL):
    """Vertical displacement of feet at each fixed step, unmodified ground movement only."""
    y=0.
    v=0.
    out=[0.]
    hang=None
    double='double' in kind
    dash='dash' in kind
    dash_at=43 if double else 23
    for i in range(175):
        if kind=='drop':
            v=max(-TERMINAL,v-G*DT)
        elif dash and i==dash_at:
            # One nominal AIR_DASH_TIME, no extra horizontal sprint assumed.
            v=0.
        else:
            if i<min(hold,FULL):v=JUMP
            elif i==hold and hold!=FULL and v>0:v*=.5
            if double and 25<=i<25+DJ:v=1.1*JUMP
            if v<0 and hang is None and hold==FULL:
                hang=0
            scale=1.
            if hang is not None:
                hang+=1
                scale=min(1.,.1+5*DT*hang)
            v=max(-TERMINAL,v-G*scale*DT)
        y+=v*DT
        out.append(y)
    return tuple(out)


@lru_cache(None)
def descending(kind,hold,dy):
    ys=motion(kind,hold)
    minimum=29 if 'double' in kind else 1
    if 'dash' in kind:minimum=max(minimum,44 if 'double' in kind else 24)
    for i in range(minimum,len(ys)):
        if ys[i-1]>=dy and ys[i]<dy:
            return ys[:i]+(dy,)
    return ()


def trial_points(ledge,right):
    l,r=ledge.left,ledge.right
    offsets=(.22,.04,.6,1.25,2.25,3.75)
    values=[ledge.at(r-d if right else l+d) for d in offsets]
    return list(dict.fromkeys(values+[(l+r)/2]))


def hint(kind,src,dst,x,u,steps,delay=0,hold=FULL,**extra):
    direction='右' if u>x else '左'
    seconds=round(DT*steps,3)
    lateral=round(abs(u-x)/RUN,3)
    if kind=='drop':
        line=f'向{direction}离开台边，下落后对准落点。'
    elif kind=='wall':
        line=f'贴{direction}墙跳，短暂向外蹬，再压回{direction}。'
    elif kind=='soar':
        line=f'站稳后只按下并按住 SuperDash 约 1 秒，蓄满后松开。到建议高度按跳取消，回控后往{direction}落台。'
    else:
        line='长按跳' if hold==FULL else f'轻跳约 {hold*20} ms'
        if delay:line+=f'，起跳约 {delay*20} ms 后再向{direction}'
        else:line+=f'，同时向{direction}'
        if 'double' in kind:line+='，接近最高点松开再按跳'
        if 'dash' in kind:line+='，最高点向目标短按冲刺'
        line+='，落点上方松方向。'
    return dict(action=kind,takeoff=src.point(x),land=dst.point(u),duration=seconds,
                horizontalSeconds=lateral if kind in NORMAL+('double',) else None,keys=line,**extra)


def horizontal(src,dst,geo,kind,hold):
    sign=1 if dst.left>src.right else -1 if dst.right<src.left else 0
    if not sign:return None
    dy=dst.floor-src.floor
    drop=kind=='drop'
    if drop and dy>=-.01:return None
    ys=descending(kind,hold,round(dy,6))
    if not ys:return None
    ticks=len(ys)-1
    dash='dash' in kind
    dash_tick=43 if 'double' in kind else 23
    max_dx=STEP*ticks+(.02*28-STEP if dash else 0.)
    gap=dst.left-src.right if sign==1 else src.left-dst.right
    if gap>max_dx+.65*drop:return None
    source_samples=trial_points(src,sign==1)
    dest_samples=trial_points(dst,sign!=1)
    # Prefer a landing away from the edge to leave some input tolerance.
    inner=dst.at(dst.left+1.1 if sign==1 else dst.right-1.1)
    if min(dst.right-inner,inner-dst.left)>.3:dest_samples.insert(0,inner)
    if drop:source_samples=source_samples[:1]
    for x in source_samples:
        launch=x
        if drop:
            launch=(src.right+PAD+HALF+.02) if sign>0 else (src.left-PAD-HALF-.02)
        for u in dest_samples:
            dx=sign*(u-launch)
            if dx<=0 or dx>max_dx:continue
            needed=max(1,math.ceil((dx-(.02*28-STEP if dash else 0.))/STEP))
            last=ticks-needed
            if last<0:continue
            rect=(min(x,u)-PAD,min(src.floor,dst.floor),max(x,u)+PAD,src.floor+max(ys)+HEIGHT+.05)
            walls=[w for w in geo.blockers if rect_hit(rect,w)]
            timing=[0] if drop else list(dict.fromkeys([0,last//2,max(0,last-2),last,*(range(2,last,3))]))
            for delay in timing:
                if dash and not (delay<=dash_tick<delay+needed):continue
                samples=[(x,src.floor)]
                if drop:samples.append((launch,src.floor))
                for n,v in enumerate(ys[1:],1):
                    distance=STEP*max(n-delay,0)
                    if dash and n>dash_tick:distance+=.02*28-STEP
                    samples.append((launch+sign*min(dx,distance),src.floor+v))
                if clear_path(samples,walls):
                    return hint(kind,src,dst,x,u,ticks+(math.ceil(abs(launch-x)/STEP) if drop else 0),delay,hold,
                                margin=round(min(dst.right-u,u-dst.left),2),delayMs=delay*20,
                                jumpHoldMs=hold*20 if hold!=FULL and not drop else None)
    return None


def mantle(src,dst,geo):
    """Automatic ledge grab with a normal jump, no wall-climb unlock required."""
    sign=1 if dst.left>src.right else -1 if dst.right<src.left else 0
    if not sign or not 1.5<=dst.floor-src.floor<=7.68:return None
    wall=dst.left-PAD if sign==1 else dst.right+PAD
    touch=wall-sign*(HALF+.012)
    u=dst.at(wall+sign*.7)
    probes=[touch+sign*d for d in (.37,.77)]
    if not all(any(l<px<r and abs(h-dst.floor)<.05 for l,b,r,h in geo.solid) for px in probes):return None
    if any(rect_hit((min(probes),dst.floor+.1,max(probes),dst.floor+2.26),r) for r in geo.blockers):return None
    ys=motion('jump')
    for tick in range(22,35):
        y=src.floor+ys[tick]
        if not .08<dst.floor-y<FOOT+.67-.03:continue
        if not any(abs((l if sign>0 else r)-wall)<.045 and b<y+HEIGHT*.5 and h>=dst.floor-.02
                   for l,b,r,h in geo.solid):continue
        body=(touch-HALF,y,touch+HALF,y+HEIGHT)
        if any(rect_hit(body,b) for b in geo.details.get('noMantle',[])):continue
        ray_y=y+FOOT+.67
        rays=[(min(touch,touch+sign*.75),ray_y-.001,max(touch,touch+sign*.75),ray_y+.001)]
        for facing in (1,-1):
            for distance in (.25,.5,.75,1.,1.25,1.5,1.78):
                px=touch+facing*(HALF+.5*distance)
                rays.append((px-.05,y+HEIGHT+distance-.13,px+.05,y+HEIGHT+distance+.13))
            px=touch+facing*HALF/2
            rays.append((px-.005,y+HEIGHT,px+.005,y+HEIGHT+1.))
        if any(rect_hit(ray,b) for b in geo.blockers for ray in rays):continue
        x=src.at(touch-sign*1.2)
        if abs(x-touch)>STEP*tick:continue
        approach=[(x+sign*min(abs(touch-x),i*STEP),src.floor+v) for i,v in enumerate(ys[:tick+1])]
        approach.extend([(touch,dst.floor),(u,dst.floor)])
        if not clear_path(approach,geo.blockers):continue
        return dict(action='mantle',takeoff=src.point(x),land=dst.point(u),duration=round(tick*DT+.35,2),
                    keys=f'长按跳并持续压{"右" if sign==1 else "左"}贴台壁，等原生自动翻上再松方向。',
                    warning='按台沿两条探测射线估算，翻越动作及回控时间待实测。')
    return None


def wall_move(src,dst,geo):
    """One repeated-side wall jump, with actual short horizontal lockout."""
    sign=1 if dst.left>src.right else -1 if dst.right<src.left else 0
    if not sign or not 5.2<dst.floor-src.floor<10.9:return None
    wall=dst.left-PAD if sign==1 else dst.right+PAD
    touch=wall-sign*(HALF+.012)
    x=src.at(touch-sign*.22)
    if abs(touch-x)>3.3:return None
    # Require a continuous exposed face where wall contact is predicted.
    for tick in (22,19,16,13):
        arc=motion('jump')
        y=src.floor+arc[tick]
        if not any(abs((a if sign>0 else c)-wall)<.04 and b<=y+.15 and d>=y+1.2
                   for a,b,c,d in geo.solid):continue
        if any(rect_hit((wall-.06,y,wall+.06,y+HEIGHT),r) for r in geo.forbid):continue
        if abs(touch-x)>STEP*tick:continue
        samples=[(x+(touch-x)*min(i*STEP/max(abs(touch-x),.001),1),src.floor+arc[i])
                 for i in range(tick+1)]
        if not clear_path(samples,geo.blockers):continue
        ys=descending('jump',FULL,round(dst.floor-y,5))
        if not ys:continue
        speed=[25.-i*(25.-RUN)/15 for i in range(5)]
        for u in trial_points(dst,sign<0):
            trace=[(touch,y)]
            for j,v in enumerate(ys[1:]):
                prev=trace[-1][0]
                current=prev-sign*speed[j]*DT if j<5 else prev+sign*min(STEP,abs(u-prev))
                trace.append((current,y+v))
            if abs(trace[-1][0]-u)<.005 and clear_path(trace,geo.blockers):
                return hint('wall',src,dst,x,u,tick+len(ys)-1,
                            contact=[round(touch,2),round(y+FOOT,2)],wallAtMs=tick*20,
                            warning='须确认为可粘墙面。反向蹬出约 100 ms 后需压回。')
    return None


def soar_move(src,dst,geo,allow_double=False):
    """Allow only a native straight cast into a static roof, then a short dismount."""
    dy=dst.floor-src.floor
    if not 5.<dy<CAST_RAY-8 or geo.uncertain:return None
    sign=1 if dst.left>src.right else -1 if dst.right<src.left else 0
    if not sign:return None
    for x in trial_points(src,sign==1):
        u=dst.at((dst.left+.25) if sign==1 else (dst.right-.25))
        if abs(u-x)>3.3:continue
        c=geo.column(x,src.floor+FOOT)
        if c['blocked']:continue
        # Cancel high enough for ordinary lateral drift. Reserve braking space above it.
        extra=max(2.2,.5*G*((abs(u-x)+.25)/RUN)**2)
        rise=math.ceil((dy+extra)/(DT*SOAR_V))
        cancel=src.floor+rise*DT*SOAR_V
        if rise*DT<CANCEL or cancel+HEIGHT+6.>c['roof']:continue
        tail=descending('drop',FULL,round(dst.floor-cancel,5))
        if not tail:continue
        trace=[(x+sign*min(STEP*i,abs(u-x)),cancel+v) for i,v in enumerate(tail)]
        if abs(trace[-1][0]-u)>.001 or not clear_path(trace,geo.blockers):continue
        return hint('soar',src,dst,x,u,rise+len(tail)-1,roof=c['roof'],silk=SILK_COST,
                    cancelStandingY=round(cancel+FOOT,3),riseSeconds=round(rise*DT,2),
                    warning='仅计算原生挂顶和取消后零初速下落的几何候选。取消惯性、回控和丝量须实测。')
    if not allow_double:return None
    # No control during the ascent. Test a second jump only after the cancel animation
    # returns control. The quoted elevation is at recovery, not a precise cancel command.
    u=dst.at((dst.left+.22) if sign==1 else (dst.right-.22))
    step=.12*sign
    edge=src.right if sign==1 else src.left
    for i in range(46):
        x=edge-i*step
        if not src.left<=x<=src.right or abs(u-x)>6.5:break
        c=geo.column(x,src.floor+FOOT)
        if c['blocked']:continue
        for advance in (3.0,2.4,1.5,.75):
            recovery=dst.floor-advance
            if recovery-src.floor<CANCEL*SOAR_V or recovery+HEIGHT+5.>c['roof']:continue
            altitude=recovery
            trace=[(x,recovery)]
            speed=0.
            for n in range(50):
                if 5<=n<5+DJ:speed=JUMP*1.1
                speed-=G*DT
                altitude+=speed*DT
                px=x+sign*min(abs(u-x),(n+1)*STEP)
                if n>=9 and speed<0 and altitude<dst.floor:
                    if trace[-1][1]>=dst.floor:trace.append((px,dst.floor))
                    break
                trace.append((px,altitude))
            if trace[-1][1]!=dst.floor or abs(trace[-1][0]-u)>.01:continue
            if not clear_path(trace,geo.blockers):continue
            side='右' if sign>0 else '左'
            return dict(action='soar-double',takeoff=src.point(x),land=dst.point(u),silk=SILK_COST,
                        roof=c['roof'],recoveryY=round(recovery+FOOT,3),duration=None,
                        keys=f'站稳，按下并按住 SuperDash 至蓄满后松开，升起后按跳取消。恢复操控时若高度接近 {recovery+FOOT:.2f}，松开再按跳并向{side}压约 {(len(trace)-1)*DT:.2f} 秒。',
                        warning='高不确定性。回控后的垂直速度按零估算，须现场确认还能二段跳。恢复高度不等于按取消的高度。')
    return None


def edge(src,dst,world,abilities,allow_soar):
    gap=max(src.left-dst.right,dst.left-src.right)
    if gap<=0:
        # A floating platform above a wider floor can be approached from either edge.
        if src.floor>=dst.floor:return None
        for l,r in ((src.left,min(src.right,dst.left-2*PAD)),
                    (max(src.left,dst.right+2*PAD),src.right)):
            if r-l<.06:continue
            move=edge(Ledge(l,r,src.floor),dst,world,abilities,allow_soar)
            if move:return move
        return None
    if gap>18.:return None
    dy=dst.floor-src.floor
    if dy< -24:return None
    if dy<=5.4841:
        candidates=[('jump',i) for i in (FULL,14,11,17,8,6,4,2)]
        if dy<0:candidates.insert(0,('drop',0))
        for kind,hold in candidates:
            path=horizontal(src,dst,world,kind,hold)
            if path:return path
    if 1.5<=dy<=7.68:
        path=mantle(src,dst,world)
        if path:return path
    if 'double' in abilities and dy<10.324:
        path=horizontal(src,dst,world,'double',FULL)
        if path:return path
    if 'dash' in abilities:
        for kind in (('dash','double-dash') if 'double' in abilities else ('dash',)):
            if dy>max(motion(kind)):continue
            path=horizontal(src,dst,world,kind,FULL)
            if path:return path
    if 'wall' in abilities:
        path=wall_move(src,dst,world)
        if path:return path
    if allow_soar and 'soar' in abilities:return soar_move(src,dst,world,'double' in abilities)
    return None


def solve(world,start,goal,abilities=(),silk=0):
    source=world.snap(start)
    target=world.snap(goal)
    start_note=None
    if source is None and world.room.get('shipStart') and abs(start[0]-290.)<1.5 and abs(start[1]-7)<1.6:
        # A moving boat and the parked submersible overlap in the serialized alternatives.
        source=world.snap((292.65,7.67))
        if source:start_note='船和潜艇有重叠的静态分支。请先在游戏中走至船头 (292.65,7.67) 站稳，再核对下列路线。'
    result=dict(start=list(start),goal=list(goal),mode=list(abilities),silkBudget=silk,
                normalWorld=world.normal,status='unresolved',steps=[],notes=[])
    if world.normal:result['notes'].append('按首幕 Normal World 的平台分支估算，请以实际可见平台为准。')
    if world.uncertain:result['notes'].append('缺少精确尖刺范围，按位置周围一单位粗估，未启用升腾。可用 --survey 只读补齐。')
    if start_note:result['notes'].append(start_note)
    if not source:
        result['notes'].append('起点附近无可确认的站台。请检查是否处于斜坡、移动物、空中或其他剧情分支。')
        return result
    if not target:result['notes'].append('目标站台无法定位。仅展示可接近的站点。')
    result['snappedStart']=source.point(292.65 if start_note else source.at(start[0]))
    if target:result['snappedGoal']=target.point(target.at(goal[0]))
    start_x=result['snappedStart'][0]
    serial=itertools.count()
    heap=[(0.,next(serial),source,start_x,silk,[])]
    done=set()
    best=None
    reached={}
    cache={}
    while heap:
        cost,_,p,x,remaining,path=heapq.heappop(heap)
        if (p,remaining) in done:continue
        done.add((p,remaining))
        reached.setdefault(p,(x,path))
        nearest=p.at(goal[0])
        dist=math.dist((nearest,p.floor+FOOT),goal)
        if best is None or dist<best[0]:best=dist,p,x,path
        if p==target:
            best=dist,p,x,path
            break
        for dest in sorted(world.ledges,key=lambda q:abs(q.floor+FOOT-goal[1])):
            if dest==p or (dest,remaining) in done:continue
            key=(p,dest,remaining>0)
            if key not in cache:cache[key]=edge(p,dest,world,abilities,remaining>0)
            action=cache[key]
            if not action:continue
            u=action['land'][0]
            budget=remaining-action.get('silk',0)
            cost2=cost+abs(x-action['takeoff'][0])/RUN+(action['duration'] or 5.)+1
            if action['action'] in ('soar','wall'):cost2+=3
            if 'double' in action['action'] or 'dash' in action['action']:cost2+=.4
            heapq.heappush(heap,(cost2,next(serial),dest,u,budget,path+[action]))
    _,last,x,path=best
    end_x=last.at(goal[0])
    if last!=target and goal[1]>start[1]+8:
        # Pick an actionable stopping point, never an assumed traversal of a gate.
        anchors=[]
        for item in world.room.get('special',[]):
            if item['kind']=='object' and item.get('active') and any(k in item['name'].lower() for k in ('vinewall','breakable wall','one way wall')):
                anchors.append((item['x'],item['y'],item['name']))
        for w in world.details.get('winds',[]):
            l,b,r,_=w['box']
            anchors.append(((l+r)/2,b+FOOT,'上升气流'))
        for px,py,label in sorted(anchors,key=lambda q:-q[1]):
            point=world.snap((px,py))
            if point not in reached or py>goal[1]:continue
            last=point
            x,path=reached[last]
            end_x=last.at(px-(1.8 if x<=px else -1.8)) if label=='上升气流' else last.at(px)
            result['stop']=dict(name=label,x=round(px,3),y=round(py,3))
            result['notes'].append(f'分段停在 {label} 附近，需在现场处理。')
            break
    result['explored']=len(done)
    result['status']='candidate' if last==target and start_note is None else 'partial'
    if last!=target:result['notes'].append('没有找到连续的无碰撞路线。仅列模型可到达的部分，不代表游戏中无法通过。')
    x=start_x
    for move in path:
        tx,ty=move['takeoff']
        if abs(x-tx)>.12:result['steps'].append(walk(x,tx,ty))
        result['steps'].append(move)
        x=move['land'][0]
    if abs(end_x-x)>.12:result['steps'].append(walk(x,end_x,last.floor+FOOT))
    result['end']=last.point(end_x)
    result['reachedSupport']=last==target
    return result


def walk(x,u,y):
    return dict(action='walk',takeoff=[round(x,3),round(y,3)],land=[round(u,3),round(y,3)],
                duration=round(abs(x-u)/RUN,3),keys='向'+('右' if u>x else '左')+'跑到目标横坐标后松方向。')


def gate_target(world,name):
    choices=[g for g in world.room['gates'] if g['name'].lower()==name.lower()]
    if len(choices)!=1:raise ValueError('门名不存在或有多个剧情分支，请直接给出站立坐标。')
    gate=choices[0]
    if gate['door']:return (gate['x'],gate['y'])
    if 'box' not in gate:raise ValueError('门没有静态触发框，请提供附近站台坐标。')
    l,b,r,t=gate['box']
    preferred=[]
    for p in world.ledges:
        tx=p.at(gate['x'])
        if name.lower().startswith('left') and tx<r:continue
        if name.lower().startswith('right') and tx>l:continue
        if not b<p.floor+HEIGHT or not p.floor<t:continue
        if l-1.6<=tx<=r+1.6:preferred.append((abs(tx-gate['x']),p.point(tx)))
    if not preferred:raise ValueError('未在门边找到稳固站台。可改用附近实际站立坐标。')
    return min(preferred)[1]


def load_room(name,refresh=False,normal_world=False):
    rooms=read(BASE/'rooms.json')
    key={k.lower():k for k in rooms}.get(name.lower())
    if key is None:raise ValueError('未知房间，请使用 rooms.json 原场景名。')
    path=BASE/'clearance'/(key+'.json')
    details=survey(key) if refresh else read(path) if path.exists() else {}
    specials=read(BASE/'special.json') if (BASE/'special.json').exists() else {}
    room=dict(rooms[key],shipStart=key=='Bay_Island_Clam',special=specials.get(key,[]))
    return key,Geometry(read(BASE/'terrain'/(key+'.json')),details,room,normal_world)


def diagnostics(world):
    return dict(platforms=[[round(p.left,3),round(p.right,3),round(p.floor+FOOT,3)] for p in world.ledges],
                winds=sorted(world.details.get('winds',[]),key=lambda w:w['box'][1]),
                pods=sorted(world.details.get('pods',[]),key=lambda pt:pt[1]),
                measuredSpikes=bool(world.details),gates=world.room['gates'])


def clam_segments(result,world,abilities,silk):
    """Separate the surveyed endpoints from the unverified interactive middle section."""
    if result.get('reachedSupport') or result['goal'][1]<180 or result['start'][1]>20:return
    if result.get('stop',{}).get('name')!='上升气流':return
    if len(world.details.get('winds',[]))!=10:return
    result['fieldChecks']=[
        '第一只地蛤蜊在 (358.80,7.03)。击壳或演奏触发开壳，使用原生开伞进入风柱，观察是否能在出风时向左接到 (355.8,37.98)。',
        '左侧约 x348.54 和 346.43 有可受击的硬壳墙，需按游戏机制处理。其后再观察 (335.44,30.47) 的空中蛤蜊与左侧 y52.68 平台。',
        '其余风柱按高度列出。开壳、命中反弹、离风速度和敌人干扰尚未验证，不能依列表推定相邻两点互通。',
    ]
    result['gap']='从首次开壳到 (282,147.83) 高台之间，尚无连续验证路线。'
    if 'double' in abilities and 'soar' in abilities and silk:
        tail=solve(world,(282.,147.83),result['goal'],abilities,silk)
        if tail.get('reachedSupport'):result['separateUpperSegment']=tail


def render(result):
    print('静态几何候选，按实际落地、头顶净空和可用能力复核。')
    print('状态',result['status'],'起点',result.get('snappedStart'), '目标',result.get('snappedGoal'), '末点',result.get('end'))
    for note in result['notes']:print('提醒',note)
    for i,m in enumerate(result['steps'],1):
        timing=f" 预计 {m['duration']} 秒。" if m.get('duration') else ''
        print(f"{i}. {m['takeoff']} → {m['land']} {m['keys']}"+timing)
        if m.get('horizontalSeconds') is not None:print(f"   压方向约 {m['horizontalSeconds']} 秒。")
        if m.get('cancelStandingY'):print('   取消参考高度',m['cancelStandingY'],'起升后秒数',m['riseSeconds'])
        if m.get('warning'):print('   ',m['warning'])
    if result.get('gate') and result.get('reachedSupport'):print('抵达接近点后，按实际通行条件进入',result['gate'])
    if result.get('winds'):
        print('气流需要先触发，以下按高度列出，不代表可连续抵达。')
        for w in result['winds']:
            l,b,r,t=w['box']
            print(f'   x={(l+r)/2:.2f}  y={b:.2f}～{t:.2f}  速度 {w["speed"]}')
    if result.get('pods'):print('反弹荚中心',result['pods'])
    for clue in result.get('fieldChecks',[]):print('现场核对',clue)
    if result.get('gap'):print('未连通',result['gap'])
    if result.get('separateUpperSegment'):
        print('独立的顶部候选段，仅在实际到达该平台并仍有可用丝时参考。')
        render(result['separateUpperSegment'])


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='只读离线跳台查询。使用角色站立 Transform 的世界坐标。')
    parser.add_argument('room',nargs='?')
    parser.add_argument('--from',dest='start',nargs=2,type=float,metavar=('X','Y'))
    parser.add_argument('--to',dest='target',nargs=2,type=float,metavar=('X','Y'))
    parser.add_argument('--gate',help='以出口门内侧的可站立位置为目标')
    parser.add_argument('--skills',nargs='+',choices=ABILITIES,default=[],help='额外已解锁能力，默认只计算普通跳')
    parser.add_argument('--silk',type=int,default=0,choices=range(10),help='本次愿意用于原生升腾的丝量')
    parser.add_argument('--column',action='store_true',help='只检查起点上方的挂顶和障碍')
    parser.add_argument('--survey',action='store_true',help='从本机游戏只读补充尖刺和气流数据')
    parser.add_argument('--normal-world',action='store_true',help='离线纳入经单条件核实的首幕 Normal World 平台')
    parser.add_argument('--native',action='store_true',help='核对当前安装的 33502 物理参数')
    parser.add_argument('--list',action='store_true',help='列出考虑体型后的平台、门点、气流、反弹荚')
    parser.add_argument('--json',action='store_true')
    args=parser.parse_args()
    if args.native:
        data=native()
        print(json.dumps(data,ensure_ascii=False,indent=2))
        return int(bool(data['mismatches']))
    if not args.room:parser.error('需要场景名')
    key,world=load_room(args.room,args.survey,args.normal_world)
    if args.list or (args.survey and not args.start):
        print(json.dumps(diagnostics(world),ensure_ascii=False,indent=2))
        return 0
    if not args.start:parser.error('需要 --from X Y')
    if args.column:
        col=world.column(*args.start)
        print(json.dumps(col,ensure_ascii=False,indent=2))
        return 0
    if bool(args.gate)==bool(args.target):parser.error('指定 --to X Y 或 --gate 门名 中的一项')
    goal=gate_target(world,args.gate) if args.gate else args.target
    result=solve(world,args.start,goal,args.skills,args.silk)
    result.update(room=key,gate=args.gate)
    if result['status']!='candidate':
        data=diagnostics(world)
        result.update(winds=data['winds'],pods=data['pods'])
        if key=='Bay_Island_Clam':clam_segments(result,world,args.skills,args.silk)
    if args.json:print(json.dumps(result,ensure_ascii=False))
    else:render(result)
    return 0 if result['status']=='candidate' else 2


if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,FileNotFoundError,ImportError) as err:
        print(str(err),file=sys.stderr)
        raise SystemExit(1)
