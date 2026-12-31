"""Finite native movement models. Positions use world x and the bottom of the solid body."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math

from field import Platform, PAD, FOOT, HEAD, HEIGHT, HALF, FOOT_SKIN

DT=.02
SPEED=8.25
DX=DT*SPEED
G=60.
ACC=G*DT
JUMP=18.6
COSTS={'walk':0.,'jump':.35,'drop':.25,'double':.85,'dash':1.65,'double-dash':2.2,'wall':2.5,'soar':4.,'mantle':1.35}
DIR=lambda sign:'r' if sign>0 else 'l'


@dataclass(frozen=True)
class Move:
    kind:str
    start:tuple
    end:tuple
    ticks:tuple
    seconds:float
    margin:float
    note:str=''
    silk:int=0
    target_y:float=0.
    steer:bool=True
    probes:tuple=()

    def score(self):
        return self.seconds+COSTS[self.kind]+max(0,.65-self.margin)*1.6


def hits(trace,obstacles,wide=0.):
    """20 ms swept bounding boxes. One-way decks block only downward crossing."""
    pad=HALF+.009+wide
    for (x,z),(u,w) in zip(trace,trace[1:]):
        l=min(x,u)-pad
        r=max(x,u)+pad
        b=min(z,w)+FOOT_SKIN
        t=max(z,w)+HEIGHT+.018
        for a,c,d,e,kind,_ in obstacles:
            if l>=d or r<=a:continue
            if kind=='oneway':
                if z+.005>=e>w+.005:return True
            elif c<t and e>b:return True
    return False


def dash_displacement(time):
    # Measured in the saved Bay trials, including the turn/charge before vx=44.
    knots=((0,0),(.06,.32),(.12,.49),(.18,.57),(.24,.64),(.26,1.10),
           (.40,7.23),(.44,8.71),(.48,9.34),(.50,9.68))
    for (a,x),(b,y) in zip(knots,knots[1:]):
        if time<=b:return x+(y-x)*(time-a)/(b-a)
    return knots[-1][1]+SPEED*(time-.50)


@lru_cache(None)
def profile(kind,hold):
    """Normal jump holds use 9 rising resets. A second button edge is required for double."""
    alt=[0.]
    y=vy=0.
    change=None
    dash={'dash':hold,'double-dash':41}.get(kind)
    second=kind.startswith('double')
    for i in range(180):
        if dash is not None and dash<=i<dash+25:
            if i==dash and vy>0:vy*=.5
            vy=vy*.85 if i<dash+12 else 0.
        else:
            if kind!='drop' and i<min(9,hold):vy=JUMP
            if kind not in ('drop','dash') and i==hold and vy>0:vy*=.5
            if second and 26<=i<=29:vy=JUMP*1.1
            if vy<0 and change is None:change=i
            factor=min(1.,.2+.1*(i-change)) if change is not None and i<hold else 1.
            vy=max(-30.,vy-ACC*factor)
        y+=vy*DT
        alt.append(y)
    return tuple(alt)


@lru_cache(None)
def landing(kind,hold,dy):
    ys=profile(kind,hold)
    first={'double':30,'double-dash':66,'dash':hold+25}.get(kind,1)
    for n in range(first,len(ys)):
        if ys[n-1]>=dy and ys[n]<dy:return ys[:n]+(dy,)
    return ()


def trial_anchors(p,side):
    limit=p.right if side>0 else p.left
    vals=[p.limit(limit-side*d) for d in (.38,.12,.035,.9,1.65,2.75,4.5)]
    return list(dict.fromkeys(vals+[(p.left+p.right)/2]))


def gap(p,q):
    return max(q.left-p.right,p.left-q.right)


def subplatforms(p,q):
    if gap(p,q)>0:yield p,q
    elif q.z>p.z:
        for a,b in ((p.left,q.left-2*PAD),(q.right+2*PAD,p.right)):
            if b-a>=.09:yield Platform(a,b,p.z),q
    elif q.z<p.z:
        for a,b in ((q.left,p.left-2*PAD),(p.right+2*PAD,q.right)):
            if b-a>=.09:yield p,Platform(a,b,q.z)


def key_at(kind,hold,i):
    if kind=='drop':return ''
    if kind=='dash':return 'j' if i<hold else 'c' if i<hold+16 else ''
    if kind=='double-dash' and 41<=i<57:return 'c'
    if i<hold or (kind.startswith('double') and 21<=i<41):return 'j'
    return ''


def barriers(ys,base,walls):
    """Precompute no-go x intervals once for all horizontal inputs of this jump."""
    result=[]
    for v,w in zip(ys,ys[1:]):
        low=base+min(v,w)+FOOT_SKIN
        high=base+max(v,w)+HEIGHT+.018
        spans=[]
        for l,b,r,t,kind,_ in walls:
            if kind=='oneway':
                if not base+v+.005>=t>base+w+.005:continue
            elif not (b<high and t>low):continue
            spans.append((l-HALF-.009,r+HALF+.009))
        out=[]
        for l,r in sorted(spans):
            if out and l<=out[-1][1]:out[-1][1]=max(r,out[-1][1])
            else:out.append([l,r])
        result.append(out)
    return result


def flight(field,p,q,kind,hold):
    sign=1 if q.left>p.right else -1
    dy=q.z-p.z
    if kind=='drop' and dy>=-.03:return
    ys=landing(kind,hold,round(dy,5))
    if not ys:return
    n=len(ys)-1
    blast=kind.endswith('dash')
    fall=kind=='drop'
    dash_at=41 if kind=='double-dash' else hold
    reach=n*DX
    if blast:reach=DX*dash_at+dash_displacement((n-dash_at)*DT)
    if gap(p,q)>reach+(.72 if fall else .0):return
    if blast and q.right-q.left<2.7:return
    if blast and gap(p,q)>reach-1.25:return
    boundary=p.right if sign>0 else p.left
    tx=q.left if sign>0 else q.right
    walls=list(field.window(min(tx,boundary)-reach-1,min(p.z,q.z)-.01,
                            max(tx,boundary)+reach+1,p.z+max(ys)+HEIGHT+.05))
    limits=None
    start_pts=trial_anchors(p,sign)
    if fall:start_pts=start_pts[:1]
    if blast:
        ideals=[q.limit(tx+sign*d) for d in (2.2,2.8,1.8,3.5,5.,6.,8.,10.,12.)]
        start_pts=[p.limit(u-sign*(reach-.75)) for u in ideals]+start_pts
    for x in dict.fromkeys(start_pts):
        launch=boundary+sign*(PAD+HALF+.02) if fall else x
        if blast:
            # Air dash cannot stop at the key release. Wait out its fast phase first.
            lower=dash_displacement(.50)+dash_at*DX
            choices=[q.limit(x+sign*min(reach-.45,max(lower+.40,d))) for d in (reach-1.1,lower+.50,reach-.6)]
        else:
            choices=[q.limit(tx+sign*d) for d in (1.35,.75,.44,.20,.06)]
            if q.right-q.left<2.7:choices.insert(0,(q.left+q.right)/2)
        for u in dict.fromkeys(choices):
            d=sign*(u-launch)
            if d<=0 or d>reach+.0001:continue
            if blast and (d<lower-.15 or q.margin(u)<1.15):continue
            if limits is None:limits=barriers(ys,p.z,walls)
            needed=math.ceil(d/DX)
            slack=max(0,n-needed)
            delays=(0,) if fall or blast else tuple(dict.fromkeys((0,slack//2,max(0,slack-3),slack,5,10,16,20)))
            for delay in delays:
                if delay>slack or 0<delay<3:continue
                trace=[(x,p.z)]
                keys=[]
                if fall:
                    pre=math.ceil(abs(launch-x)/DX)
                    keys.extend([DIR(sign)]*pre)
                    trace.append((launch,p.z))
                    if hits(trace,walls):continue
                clear=True
                for tick,y in enumerate(ys[1:],1):
                    if blast and tick>dash_at:
                        moved=dash_at*DX+dash_displacement((tick-dash_at)*DT)
                    else:moved=max(0,tick-delay)*DX
                    old=trace[-1][0]
                    new=launch+sign*min(d,moved)
                    lo,hi=(old,new) if sign>0 else (new,old)
                    for a,b in limits[tick-1]:
                        if a<hi and b>lo:
                            clear=False
                            break
                    if not clear:break
                    keys.append((DIR(sign) if abs(old-new)>.0001 else '')+key_at(kind,hold,tick-1))
                    trace.append((new,p.z+y))
                if not clear:continue
                if abs(trace[-1][0]-u)>.001:continue
                if hits(trace,walls):continue
                # Avoid narrow dash corridors even with an adequate destination.
                if blast:
                    body=[v for v in trace[dash_at+2:dash_at+24]]
                    if hits(body,walls,wide=.15):continue
                margin=q.margin(u)
                note='横冲按已记录的海湾速度曲线估计。核对当前招式、前摇与制动。' if blast else ''
                if margin<.25:note+=' 落点靠近平台边缘，先核对起跳位。'
                return Move(kind,(x,p.y),(u,q.y),tuple(keys),len(keys)*DT,margin,note.strip(),probes=tuple(trace))


def mantle(field,p,q):
    """Ordinary jump ending on a checked native ledge-grab face."""
    sign=1 if q.left>p.right else -1
    if gap(p,q)>5.8 or not 1.5<=q.z-p.z<7.67:return
    edge=q.left-PAD if sign>0 else q.right+PAD
    tx=edge-sign*(HALF+.012)
    origin=p.limit(tx-sign*1.18)
    u=q.limit(edge+sign*.68)
    walls=list(field.window(tx-6,p.z-.01,tx+6,q.z+HEIGHT+3))
    probes=[tx+sign*d for d in (.37,.77)]
    if not all(any(l<x<r and abs(h-q.z)<.06 and kind=='solid' for l,b,r,h,kind,_ in walls) for x in probes):return
    if any(l<max(probes) and r>min(probes) and h>q.z+.1 and b<q.z+2.26
           for l,b,r,h,kind,_ in walls if kind!='oneway'):return
    for i in range(22,34):
        rise=profile('jump',36)
        top=p.z+rise[i]
        if not .12<q.z-top<FOOT+.64:continue
        if abs(tx-origin)>DX*i:continue
        if any(l<tx+HALF and r>tx-HALF and b<top+HEIGHT and t>top for l,b,r,t in field.no_mantle):continue
        if not any(abs((l if sign>0 else r)-edge)<.04 and b<top+HEIGHT*.5 and h>=q.z-.03 and k=='solid'
                   for l,b,r,h,k,_ in walls):continue
        if any(l<tx+1.17 and r>tx-1.17 and b<top+HEIGHT+1.79 and h>top+HEIGHT
               for l,b,r,h,k,_ in walls if k!='oneway'):continue
        trace=[(origin+sign*min(abs(tx-origin),DX*n),p.z+v) for n,v in enumerate(rise[:i+1])]
        trace.extend([(tx,q.z),(u,q.z)])
        if hits(trace,walls):continue
        return Move('mantle',(origin,p.y),(u,q.y),(),i*DT+.39,q.margin(u),
                    '需原生自动翻越台沿。贴墙时保持方向，回控后核对站位。',probes=tuple(trace))


def wall(field,p,q):
    """Controlled repeated kicks against one continuous climbable face."""
    sign=1 if q.left>p.right else -1
    rise=q.z-p.z
    if not 5.4<rise<32 or gap(p,q)>3.2:return
    edge=q.left-PAD if sign>0 else q.right+PAD
    tx=edge-sign*(HALF+.012)
    x=p.limit(tx-sign*1.1)
    if abs(x-tx)>2.85:return
    if any(l-.09<=edge<=r+.09 and t>p.z+2 and b<q.z for l,b,r,t in field.forbid):return
    near=list(field.window(edge-4,p.z-.02,edge+4,q.z+HEIGHT+6))
    spans=sorted((b,t) for l,b,r,t,k,_ in near if k=='solid' and abs((l if sign>0 else r)-edge)<.035)
    high=p.z+1.
    for b,t in spans:
        if b<=high+.05:high=max(high,t)
    if high<q.z-.1:return
    # Keep the jump key up for three fixed steps before each fresh wall jump.
    ys=profile('jump',18)
    trace=[(x,p.z)]
    keys=[]
    for i in range(1,22):
        trace.append((x+sign*min(abs(tx-x),DX*i),p.z+ys[i]))
        keys.append(DIR(sign)+('j' if i<=18 else ''))
    if abs(trace[-1][0]-tx)>.01 or hits(trace,near):return
    for repeat in range(6):
        sx,z=trace[-1]
        if q.z-z<1.1:return
        advance=profile('jump',24)
        final=q.z-z<=max(advance)-.05
        xs=landing('jump',24,round(q.z-z,5)) if final else advance[:27]
        if not xs:return
        u=q.limit(edge+sign*1.05)
        target=u if final else tx
        segment=[(sx,z)]
        for j,v in enumerate(xs[1:]):
            prev=segment[-1][0]
            if j<5:new=prev-sign*DT*(25-j*(25-SPEED)/15)
            else:new=prev+sign*min(DX,abs(target-prev))
            segment.append((new,z+v))
            side=DIR(sign) if abs(new-target)>.0001 or not final else ''
            keys.append(side+('j' if j<(24 if final else 21) else ''))
        if hits(segment,near) or abs(segment[-1][0]-target)>.03:return
        trace.extend(segment[1:])
        if final:
            return Move('wall',(x,p.y),(u,q.y),tuple(keys),DT*len(keys),q.margin(u),
                        f'连续贴同一侧墙弹跳 {repeat+1} 次。实际墙面必须允许攀附，留意碰墙和回控。',probes=tuple(trace))
    return None


def soar(field,p,q,double):
    sign=1 if q.left>p.right else -1
    dy=q.z-p.z
    if not 9<dy<157:return
    # Require horizontal space for a dismount towards a different ledge.
    u=q.limit((q.left+.95) if sign==1 else (q.right-.95))
    reach=6.7 if double else 3.4
    if gap(p,q)>reach:return
    for x in trial_anchors(p,sign)+[p.limit(u-sign*v/4) for v in range(5,28)]:
        d=abs(x-u)
        if d>reach or min(p.margin(x),q.margin(u))<.25:continue
        roof=field.roof(p,x)
        if roof is None:continue
        # The measured native cancellation continues rising for about 0.20 s and
        # roughly 6 world units before normal control. Do not steer through the roof.
        for use_double in ([False,True] if double else [False]):
            if not use_double and d>3.4:continue
            recovery=q.y+(max(2.5,30*((d+.3)/SPEED)**2) if not use_double else 2.8)
            cap=roof-HEAD-.08
            if use_double:recovery=min(cap-.06,max(recovery,q.y+3.4))
            if recovery>cap or recovery<q.y-1.3:continue
            trigger=recovery-5.8
            if trigger-p.y<7.4 or trigger-p.y>148:continue
            base=recovery-FOOT
            y=base
            v=0.
            trace=[(x,base)]
            for i in range(78):
                if use_double and 5<=i<9:v=1.1*JUMP
                v=max(v-ACC,-30.)
                pos=x+sign*min((i+1)*DX,d)
                top=cap-FOOT
                new=y+v*DT
                # If this actual roof still overlaps, cap the motion at the physical ceiling.
                if new>top and any(a<pos+PAD and c>pos-PAD and abs(b-roof)<.03
                                   for a,b,c,t,k,n in field.window(pos-PAD,roof-.05,pos+PAD,roof+.05) if k=='solid'):
                    v=0.
                    new=top
                if v<0 and new<q.z and (not use_double or i>=9):
                    if y>=q.z:trace.append((pos,q.z))
                    break
                y=new
                trace.append((pos,new))
            if abs(trace[-1][0]-u)>.01 or abs(trace[-1][1]-q.z)>.01:continue
            nearby=list(field.window(min(x,u)-1,q.z-.1,max(x,u)+1,max(t for _,t in trace)+HEIGHT+1))
            if hits(trace,nearby):continue
            # First 0.20 s are the native cancellation, before lateral control resumes.
            keys=[DIR(sign)+'j']*6+[DIR(sign)]*4
            for i in range(1,len(trace)):
                keys.append((DIR(sign) if i*DX<=d+.07 else '')+('j' if use_double and i<=22 else ''))
            return Move('soar',(x,p.y),(u,q.y),tuple(keys),2.45+(trigger-p.y)/33+DT*len(keys),q.margin(u),
                        '原生升腾后按跳取消'+('，回控后再次跳' if use_double else '')+
                        '。仅在地面、丝量和挂顶均已确认时采用。取消余升及回控时机有误差。',
                        1,round(trigger,2),True,tuple(trace))


def candidates(field,p,q,skills,can_soar):
    dy=q.z-p.z
    if dy< -32 or gap(p,q)>21:return
    for a,b in subplatforms(p,q):
        if gap(a,b)>21:continue
        if dy<=5.49:
            for kind,hold in ([('drop',0)] if dy<-.03 else [])+[('jump',n) for n in (24,36,14,10,17,7,4)]:
                route=flight(field,a,b,kind,hold)
                if route:
                    yield route
                    return
        if dy<7.67:
            route=mantle(field,a,b)
            if route:
                yield route
                return
        if 'double' in skills and dy<=10.6:
            route=flight(field,a,b,'double',18)
            if route:
                yield route
                return
        if 'wall' in skills and dy>5.3:
            route=wall(field,a,b)
            if route:
                yield route
                return
        if 'dash' in skills and dy<=10.6:
            for kind,hold in [('dash',5),('dash',17)]+([('double-dash',18)] if 'double' in skills else []):
                route=flight(field,a,b,kind,hold)
                if route:
                    yield route
                    return
        if can_soar and 'soar' in skills:
            route=soar(field,a,b,'double' in skills)
            if route:yield route
