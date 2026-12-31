"""Single-worker offline checks of Atlas support, room visits and short Pilot sequences.

Only reads existing local surveys. Does not open any game, account or session data.
The optional --write output is a small summary without terrain or input recordings.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__:
    from . import navigator as nav, reach
    from .field import HAZARD_PAD
else:
    import navigator as nav
    import reach
    from field import HAZARD_PAD


HERE = Path(__file__).resolve().parent
ATLAS = HERE.parent
LAB = ATLAS.parent
REPORT = HERE/'region-sim.json'
FULL = ('double','wall','dash','soar')
NOISE = .14
MARGIN = .18
LIMIT = 20


@dataclass(frozen=True)
class Visit:
    group: str
    label: str
    scene: str
    points: tuple
    skills: tuple
    special: tuple = ()
    radii: tuple = ()
    water: tuple = ()
    exit: tuple = ()


def references():
    # Load offline rules and waypoint tables only. Keep normal test imports
    # usable without the private Atlas or the optional guidance package.
    sys.path.insert(0,str(LAB))
    try:
        from Auto import deepcave, manor
        from Routes.Guide import steel_chapter_data
    finally:
        sys.path.pop(0)
    return deepcave,manor,steel_chapter_data


def routes():
    cave,manor,data = references()
    for n,row in enumerate(data.g.ROUTE[1:],1):
        name = row['scene']
        group = 'bells' if n<=data.LAST else 'citadel'
        if n<=data.LAST:
            points = tuple(data.targets(n))
        elif n in (179,180,184):
            # Dynamic transport or an ending. No pair of static standing anchors.
            points = ()
        else:
            via = (data.c.SHRINES[n][2],) if n in data.c.SHRINES else ()
            points = (data.endpoint(n,True),*via,data.endpoint(n))
        skills = tuple(('dash',)*(n>30 or (n==30 and i>=1)) +
                       ('wall',)*(n>82 or (n==82 and i>=1)) for i in range(len(points)-1))
        yield Visit(group,str(n),name,points,skills,exit=(row['exit'],row['to'],row['gate']))
    for direction,table in (('out',cave.OUT),('back',cave.BACK)):
        for name,seq in table.items():
            if name==cave.SUB:
                continue
            points = tuple(v.xy for i,v in enumerate(seq) if not i or v.xy!=seq[i-1].xy)
            labels, radii = [],[]
            for a,b in zip(seq,seq[1:]):
                if a.xy==b.xy:
                    continue
                labels.append('water' if b.task=='water' else
                              a.task if a.task in ('launch','reverse','overhang','shaft') else '')
                radii.append(b.radius)
            gate = cave.GATES[name,seq[-1].task] if (name,seq[-1].task) in cave.GATES else None
            yield Visit('cave',direction,name,points,(FULL,)*(len(points)-1),tuple(labels),
                        tuple(radii),cave.SURFACE.get(name,()),(seq[-1].task,*gate[:2]) if gate else ())
    # Stand positions from MANOR.md and the existing room strategy. Disconnected
    # sections stay separate. A lock, paddle, water gap or object is never removed.
    for label,name,pts in (
        ('dock',manor.OUT,((308.78,10.11),(316.64,8.55),(335.75,9.3))),
        ('eaves',manor.OUT,((310.3,54.57),(316.04,56.55),(330.34,56.55),(332.64,57.55),(338.35,57.55))),
        ('east',manor.OUT,((402,57.55),(415.6,56.57))),
        ('shore',manor.OUT,((408,15.55),(411.6,26.9),(392.2,26.9))),
        ('bench',manor.UPPER,((328,66.55),(350.34,66.55),(352.64,67.55),(358.08,67.55),
                             (390.2,66.55),(416.5,66.55))),
        ('suite',manor.UPPER,((358.08,67.55),(362.51,67.55),(360.4,76.92),(361.49,76.92),
                             (363.90,83.55),(389.5,83.55),(394,83.55),(410.44,83.55))),
        ('hall',manor.MAIN,((404.5,26.97),(388.91,26.97),(391.03,34.32),(390.66,34.32),
                           (387.06,40.55),(361.08,40.55),(338.95,40.55),(330,40.55))),
        ('shaft',manor.MAIN,((387.08,40.55),(391.39,34.32),(393.31,34.32),(395.43,40.47),
                            (395.18,40.47),(390.64,46.92),(389.1,46.92),(393.18,53.77))),
        ('lower',manor.MAIN,((404.5,26.97),(376.6,26.97),(374.31,8.55),(350.57,8.55),(347.74,9.16))),
        ('orders',manor.MAIN,((374.31,8.55),(363,14.39),(360.81,21.55))),
        ('cellar',manor.CELLAR,((97,45.03),(84,45.03),(78,20.58),(50.50,20.58),(113.41,20.58))),
    ):
        yield Visit('manor',label,name,pts,(FULL,)*(len(pts)-1))


def geometry(world, water=()):
    """Preserve non-standable solids, clipped spikes, gates and no-cling strips."""
    rows = []
    for l,b,r,t,kind,label in world.objects:
        solid = kind in ('solid','oneway')
        surface = solid and (l,r) in world.tops.get(round(t,3),())
        if kind=='hazard':
            l,b,r,t = l+HAZARD_PAD,b+HAZARD_PAD,r-HAZARD_PAD,t-HAZARD_PAD
        rows.append(dict(name=label,layer='Terrain' if solid else
                         'Hazard' if kind=='hazard' else 'Transition Gates',
                         hazard=kind=='hazard',trigger=not solid,oneway=kind=='oneway',
                         surface=surface,bounds=[l,b,r,t]))
    for label,rects in (('Non Slider',world.forbid),('NoClamber',world.no_mantle),('NoSuperJump',world.no_soar)):
        rows.extend(dict(name=label,trigger=True,layer='Hero Detector',bounds=box) for box in rects)
    rows.extend(dict(name='water',layer='Hazard',hazard=True,trigger=True,
                     bounds=[a,z-.18,b,z+.08]) for a,b,z in water)
    return dict(room=world.name,rows=rows)


def supported(world, x, p):
    """A pose needs actual top coverage as well as space for the body."""
    if p is None or p.margin(x)<-.002:
        return 'off'
    active = list(world.window(x-.30,p.z-.015,x+.30,p.z+nav.HEIGHT+.04))
    if not any(k in ('solid','oneway') and l<=x<=r and abs(t-p.z)<.005
               for l,b,r,t,k,_ in active):
        return 'air'
    if nav.hits([(x,p.z)]*2,active):
        return 'hit'
    return ''


def survey(world, totals):
    totals['rooms']+=1
    totals['empty']+=not world.platforms
    totals['clearance']+=(ATLAS/'clearance'/(world.name+'.json')).is_file()
    for p in world.platforms:
        totals['platforms']+=1
        totals['narrow']+=p.right-p.left<2*MARGIN
        for i,x in enumerate((p.left,(p.left+p.right)/2,p.right)):
            totals['poses']+=1
            issue=supported(world,x,p)
            if issue:
                totals[issue]+=1
            if i==1:
                continue
            u=x+(-MARGIN if i==0 else MARGIN)
            if nav.hits([(x,p.z),(u,p.z)],list(world.window(
                    min(x,u)-.3,p.z-.01,max(x,u)+.3,p.z+nav.HEIGHT+.04))):
                totals['edgeCollision']+=1


def sample(doc,point,skills,frame,silk):
    scene = doc['room']
    xy = ','.join(map(nav.number,point))
    text = f'{scene} PLAYING {xy} hp8/10 silk{silk} ok g>'
    player = {field:name in skills for name,field in nav.SKILL_FIELDS.items()}
    return dict(map=doc,
                state=dict(scene=scene,state=text,xy=xy,hp=8,silk=silk,flags='G',velocity='0,0',
                           connected=True,current='',remaining=0,key='',frame=frame,id=f'check{frame}'),
                room=dict(scene=scene,state=text,player=player,foes=[],movement='native'),
                near=dict(scene=scene,here=xy,status=text,samples=[]))


def _same_floor(a,b):
    return bool(a and b and abs(a.y-b.y)<.009 and max(a.left,b.left)<min(a.right,b.right))


def trace(world,doc,start,goal,skills,radius,drift,carry=None):
    """Return an outcome, step count and last supported centre. No real fields change."""
    src = world.stance(*start)
    dest = world.stance(*goal)
    if src is None or supported(world,start[0],src):
        return 'start',0,None
    if dest is None or supported(world,goal[0],dest):
        return 'goal',0,None
    if min(src.right-src.left,dest.right-dest.left)<2*MARGIN:
        return 'narrow',0,None
    if carry:
        pos,silk=carry
        if not _same_floor(src,world.snap(*pos)):
            return 'change',0,None
    else:
        # Move the *simulated* entry towards the inside of its own verified
        # deck. The raw x/y must already have passed the stance check.
        x=max(src.left+.19,min(src.right-.19,start[0]))
        pos=(x+drift,src.y)
        silk=3
    opts=dict(to=goal,scene=world.name,tolerance=radius,max_steps=LIMIT,search_limit=LIMIT)
    for i in range(LIMIT+1):
        before=world.stance(*pos)
        if supported(world,pos[0],before):
            return 'air',i,None
        choice=reach.decide(sample(doc,pos,skills,i+1,silk),opts)
        if choice['status']=='done':
            if not _same_floor(dest,before) or math.dist(goal,pos)>radius+.01:
                return 'change',i,None
            return 'ok',i,(pos,silk)
        if choice['status']!='candidate':
            reason=choice.get('reason','')
            code='stop'
            if '水平路径遇到' in reason:
                code='gate' if '转场区' in reason else 'hazard' if '伤害区' in reason else 'solid'
            elif '重复' in reason or '进展' in reason or '往返' in reason:
                code='loop'
            elif '继续接近' in reason:
                code='align'
            elif '偏差' in reason:
                code='flight'
            elif '制动余量' in reason:
                code='edge_stop'
            elif '步数' in reason:
                code='limit'
            elif '参数' in reason or '无效' in reason:
                code='input'
            return code,i,None
        if isinstance(choice.get('support'),dict):
            return 'cling',i,None
        if choice['action']=='soar':
            silk-=1
            if silk<0:
                return 'silk',i,None
        u,v=choice['end']
        p=world.snap(u,v,max_dx=.02,max_dy=.04)
        issue=supported(world,u,p)
        if issue:
            return issue,i+1,None
        if p.margin(u)<MARGIN-.002:
            return 'edge',i+1,None
        if choice['action'] in ('walk','sprint','align') and not _same_floor(before,p):
            return 'change',i+1,None
        for dx in (-MARGIN,MARGIN):
            if supported(world,u+dx,p):
                return 'edge',i+1,None
        pos=(u+drift,p.y)
    return 'limit',LIMIT,None


def _special(world,start,task):
    """Check the room-specific contours separately from generic Pilot reach."""
    if task=='water':
        return 'water'
    cave,_,_=references()
    try:
        if task in ('launch','reverse'):
            cave.dash_trace(world,start,task=='reverse')
        else:
            for delta in (-.4,0,.25):
                cave.fall_trace(world,start,task,offset=delta)
    except cave.Stop:
        return 'special_blocked'
    return 'special_clear'


def simulate(visit,world,doc):
    carried=[None,None,None]
    outcomes=[]
    for i,(a,b) in enumerate(zip(visit.points,visit.points[1:])):
        if visit.special and visit.special[i]:
            outcomes.append((_special(world,a,visit.special[i]),0))
            carried=[None,None,None]
            continue
        radius=visit.radii[i] if visit.radii else .60
        for j,d in enumerate((0.,-NOISE,NOISE)):
            code,n,last=trace(world,doc,a,b,visit.skills[i],radius,d,carried[j])
            if not j:
                count=n
            if code!='ok':
                if j:
                    code='drift'
                carried=[None,None,None]
                break
            carried[j]=last
        outcomes.append((code,count))
    return outcomes


def _record(visit,outcomes,total):
    stable=bool(outcomes) and all(code=='ok' for code,n in outcomes)
    total['visits']+=1
    total['complete']+=stable
    total['no_pair']+=not outcomes
    total['legs']+=len(outcomes)
    streak=0
    for code,n in outcomes:
        total[code]+=1
        total['steps']+=n
        streak=streak+n if code=='ok' else 0
        total['longestChain']=max(total['longestChain'],streak)
    return [visit.group,visit.label,visit.scene,[n if code=='ok' else code for code,n in outcomes]]


def fingerprint(visits):
    encoded=json.dumps([asdict(v) for v in visits],separators=(',',':'),sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def run(*,progress=False,groups=None,full=True):
    catalog=json.loads((ATLAS/'rooms.json').read_text(encoding='utf-8-sig'))
    visits=[v for v in routes() if not groups or v.group in groups]
    order={v.scene for v in visits if v.group in ('bells','citadel')}
    totals=Counter(registered=len(catalog),hit=0,air=0)
    groups_stats=defaultdict(Counter)
    records=[]
    cache={}
    wanted={v.scene for v in visits}
    for name in catalog:
        if not full and name not in wanted:
            continue
        if not nav.NAME.fullmatch(name):
            totals['invalidName']+=1
            continue
        w=nav.Field.atlas(name,name in order,catalog=catalog)
        survey(w,totals)
        if name in wanted:
            cache[name]=w
    if progress:
        print('geometry',dict(totals),file=sys.stderr,flush=True)
    docs={}
    for index,visit in enumerate(visits,1):
        name=visit.scene
        w=cache[name]
        if name not in docs:
            doc=geometry(w,visit.water)
            test=nav.Field.snapshot(doc)
            if not visit.water and [p.span() for p in w.platforms]!=[p.span() for p in test.platforms]:
                raise RuntimeError(f'{name}: terrain projection changed the supports')
            docs[name]=(doc,test)
        doc,test=docs[name]
        outcomes=simulate(visit,test,doc)
        stats=groups_stats[visit.group]
        for x,y in visit.points:
            platform=test.stance(x,y)
            stats['references']+=1
            stats['unsupported']+=platform is None
            stats['nearEdge']+=bool(platform and platform.margin(x)<MARGIN)
        if visit.exit and visit.exit[0]!='variable':
            _gate(catalog,stats,visit.scene,*visit.exit)
        records.append(_record(visit,outcomes,stats))
        if progress and index%10==0:
            print(index,visit.group,name,dict(stats),file=sys.stderr,flush=True)
    if 'manor' in groups_stats:
        _,manor,_=references()
        for (name,gate),(_,_,target,entry) in manor.GATES.items():
            if name.startswith('Bay_Mansion'):
                _gate(catalog,groups_stats['manor'],name,gate,target,entry)
    return dict(schema=1,source='Atlas 33502 / offline only',geometry=dict(totals),
                routeSHA256=fingerprint(visits),
                groups={k:dict(v) for k,v in groups_stats.items()},
                policy=dict(feedbackDeltas=[0,-NOISE,NOISE],endMargin=MARGIN,stepLimit=LIMIT,
                            normalWorldRooms=len(order),simulatedSilk=3,
                            noDoorCrossing=True,noLiveExecution=True),
                columns=['group','visit','scene','legs: integer = stable nominal steps, string = unresolved reason'],
                records=records)


def _gate(catalog,stats,name,gate,target,entry):
    """A directed reference and a matching arrival name, not an open-state claim."""
    stats['gates']+=1
    stats['matched']+=any(g['name']==gate and g['target']==target and g['entry']==entry
                         for g in catalog[name]['gates'])
    stats['arrivals']+=any(g['name']==entry for g in catalog.get(target,{}).get('gates',[]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    parser.add_argument('--progress',action='store_true')
    parser.add_argument('--groups',nargs='+',choices=('bells','citadel','manor','cave'))
    args=parser.parse_args()
    if args.write and args.groups:
        parser.error('局部模拟不能覆盖全区报告')
    result=run(progress=args.progress,groups=args.groups,full=not args.groups)
    if args.write:
        REPORT.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='records'},ensure_ascii=False))


if __name__=='__main__':
    main()
