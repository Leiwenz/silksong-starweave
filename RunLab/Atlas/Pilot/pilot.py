"""Review-only SilkPad segment planner. No live controller, process or session access."""
from __future__ import annotations

import argparse
import csv
import heapq
import itertools
import json
import math
from pathlib import Path
import re
import sys

from field import Field, NAME, coords, read_json
from arcs import DT, SPEED, candidates, gap, hits

SKILLS=('double','dash','wall','soar')
POINT=re.compile(r'[-+]?\d+(?:\.\d+)?')
KEYS=re.compile(r'[lrjcsd]+|-')
GOAL=re.compile(r'control|land|wall|danger|fall|lock|[xy][<>][-+]?\d+(?:\.\d+)?')


def number(value):
    text=f'{value:.3f}'.rstrip('0').rstrip('.')
    return '0' if text=='-0' else text


def horizontal(x,sprint=False):
    """SilkPad parses the Y field whenever a modifier follows X. ~ ignores Y."""
    return '~'+number(x)+(',0,c' if sprint else '')


def check_line(line,room):
    """Conservative subset of the reviewed SilkPad token grammar."""
    tokens=line.split()
    if not NAME.fullmatch(room) or tokens[:1]!=['here='+room] or len(tokens)<2:
        raise ValueError('缺少安全的场景名')
    total=0
    for token in tokens[1:]:
        parts=token.split(':')
        if len(parts) not in (2,3) or not parts[0].isdecimal() or not 1<=int(parts[0])<=45000:
            raise ValueError('非法的时间步 '+token)
        total+=int(parts[0])
        a=parts[1]
        if a.startswith('~'):
            if not POINT.fullmatch(a[1:].removesuffix(',0,c')):raise ValueError('横向坐标格式错误')
        elif a.startswith('%'):
            if not POINT.fullmatch(a[1:]):raise ValueError('升腾终点高度错误')
        elif not KEYS.fullmatch(a) or ('l' in a and 'r' in a):raise ValueError('非法动作 '+token)
        if len(parts)==3 and not GOAL.fullmatch(parts[2]):raise ValueError('非法停止条件')
    if len(tokens)>120 or total>45000:raise ValueError('单段过长')
    return total


def snapshot_pos(path):
    """Read the last grounded point in a supplied, completed CSV only."""
    with Path(path).open(encoding='utf-8-sig',newline='') as fh:
        row=next(reversed(list(csv.DictReader(fh))),None)
    if not row or 'G' not in row['flags'] or any(t in row['flags'] for t in 'SH!'):
        raise ValueError('记录末行不在稳定站台上，请另给站立坐标')
    return coords((row['x'],row['y']),2)


def room_skills(doc,name,manual):
    """Read declared unlocked actions only. Pad room.json may omit hasSuperJump."""
    if doc.get('scene') and doc['scene']!=name:raise ValueError('能力快照和几何地图的场景不符')
    actor=doc.get('player') or doc
    keys={'double':'hasDoubleJump','dash':'hasDash','wall':'hasWalljump','soar':'hasSuperJump'}
    result=[]
    for ability,field in keys.items():
        if actor.get(field) is False and ability in manual:
            raise ValueError(f'能力快照显示尚未解锁 {ability}')
        if actor.get(field) is True or ability in manual:result.append(ability)
    return result


def door_goal(world,name):
    boxes=[b for n,b in world.gates if n.lower()==name.lower()]
    if len(boxes)!=1:raise ValueError('门名无唯一匹配，请直接指定门内侧站台坐标')
    l,b,r,t=boxes[0]
    pts=[]
    for p in world.platforms:
        if p.y<b-1.0 or p.y>t+1.0:continue
        x=p.limit((l+r)/2)
        if name.lower().startswith('left') and x<r:continue
        if name.lower().startswith('right') and x>l:continue
        if l-2.0<=x<=r+2.0:pts.append((abs(x-(l+r)/2),p.pose(x)))
    if not pts:raise ValueError('找不到门内侧站台，请给出目标站立坐标')
    return min(pts)[1]


def duration_ms(value):
    return min(44000,max(50,round(value*1000)))


def packet(room,kind,start,end,words,seconds,note='',**details):
    command='here='+room+' '+' '.join(words)
    timeout=check_line(command,room)
    return dict(action=kind,start=[round(v,3) for v in start],end=[round(v,3) for v in end],
                estimatedSeconds=round(seconds,3),timeoutMs=timeout,keys=command,note=note,**details)


def approach(world,p,x,u,sprint=True,guard=True):
    """Stop on the same ledge before the next irreversible input."""
    if abs(u-x)<.18:return []
    sign=1 if u>x else -1
    legs=[]
    while abs(u-x)>.18:
        limit=x+sign*min(120,abs(u-x))
        fast=sprint and abs(limit-x)>22.
        # Stop sustaining the sprint in advance of a drop or the next takeoff.
        if fast and (p.margin(limit)<3.1 or abs(limit-u)<.02):
            limit-=sign*3.4
        d=abs(limit-x)
        ms=duration_ms(d/SPEED*1.2+.65)
        word=f'{ms}:{horizontal(limit,fast)}'
        use_guard=guard and d>=12
        if use_guard:word+=':danger'
        notes=[]
        if fast:notes.append('长平地段，距目标 8 单位内停止持续按冲刺。')
        if use_guard:notes.append('附近检测到危险会提前停。')
        legs.append(packet(world.name,'sprint' if fast else 'walk',p.pose(x),p.pose(limit),[word,'100:-'],
                           d/(13. if fast else SPEED),' '.join(notes),support=p.span()))
        x=limit
    return legs


def offset_review(field,m,origin,dest):
    """Test the effect of rigid x shifts, not a statistical claim about success."""
    if not m.probes or m.kind in ('mantle','wall'):return None
    l=min(x for x,_ in m.probes)-1
    r=max(x for x,_ in m.probes)+1
    bottom=min(z for _,z in m.probes)-.01
    top=max(z for _,z in m.probes)+2.15
    walls=list(field.window(l,bottom,r,top))
    original=field.roof(origin,m.start[0]) if m.kind=='soar' else None
    room=[]
    for sign in (-1,1):
        margin=0.
        for dx in (.05,.10,.18,.25,.35):
            offset=dx*sign
            if min(origin.margin(m.start[0]+offset),dest.margin(m.end[0]+offset))<0:break
            if m.kind=='soar' and field.roof(origin,m.start[0]+offset)!=original:break
            if hits([(x+offset,z) for x,z in m.probes],walls):break
            margin=dx
        room.append(margin)
    return room


def compile_move(field,m,origin,dest):
    """Explicit x feedback is limited to the final steering phase of each jump."""
    room=field.name
    ticks=list(m.ticks)
    while ticks and not ticks[-1]:ticks.pop()
    groups=[(key,len(list(g))) for key,g in itertools.groupby(ticks)]
    u=m.end[0]
    side='r' if u>m.start[0] else 'l'
    number_x=number(u)
    words=[]
    if m.kind=='mantle':
        return packet(room,m.kind,m.start,m.end,[f'695:{side}j:lock','1100:-:control','100:-'],
                      m.seconds,m.note,support=dest.span(),margin=round(m.margin,3))
    if m.kind=='soar':
        # Drive.% stops holding the charge at the requested altitude. Jump explicitly
        # cancels the native ascent. The following commands stay in this same segment.
        words.append(f'8500:%{number(m.target_y)}')
    active=0
    for index,(key,n) in enumerate(groups):
        ms=round(n*DT*1000)
        if not key:key='-'
        if ms<35 and key=='-':ms=40
        # Ensure a distinct native Jump edge between two holds.
        if 'j' not in key and index>0 and index+1<len(groups) and 'j' in groups[index-1][0] and 'j' in groups[index+1][0]:
            ms=max(ms,60)
        # Don't truncate a charged jump, kick or dash when steering to the target.
        final_run=key==side and index==len(groups)-1
        if final_run and ms>=80:
            words.append(f'{ms+70}:{side}:x{">" if side=="r" else "<"}{number_x}')
        else:words.append(f'{max(20,ms)}:{key}')
        active+=ms
    if m.margin>=.4 and m.kind not in ('wall','drop') and m.steer:
        # Short correction only. Never issue another jump solely on a timeout.
        words.append(f'170:~{number_x}:land')
    wait=max(490,min(3200,round(1000*m.seconds)-active+470))
    if m.kind=='soar':wait=1550
    words.extend([f'{wait}:-:control','85:-'])
    margin=offset_review(field,m,origin,dest)
    note=m.note
    if margin is not None and min(margin)<.18:
        note+=f' 起跳敏感，已检验的横向偏差为左 {margin[0]}、右 {margin[1]}。先核对实际站位。'
    return packet(room,m.kind,m.start,m.end,words,m.seconds,note.strip(),
                  support=dest.span(),margin=round(m.margin,3),
                  offsetTolerance=margin,silk=m.silk,soarCancelAt=m.target_y or None)


def plan(world,start,goal,skills=(),silk=0,guard=True,limit=150):
    start=coords(start,2)
    goal=coords(goal,2)
    abilities=frozenset(skills)
    if not abilities.issubset(SKILLS) or not 0<=silk<=99:raise ValueError('能力或预算不合法')
    if limit<1:raise ValueError('搜索上限须为正数')
    source=world.stance(*start)
    target=world.stance(*goal)
    result=dict(room=world.name,status='unresolved',start=start,goal=goal,
                skills=sorted(abilities),silkBudget=silk,notes=list(world.notes),segments=[])
    if not source:
        result['notes'].append('未在起点附近找到安全支撑。请给出角色落地后的中心坐标。')
        return result
    if not target:
        result['notes'].append('目标中心没有可靠支撑。请核对角色站立高度与台沿，不使用门或物件中心。')
        return result
    x=source.limit(start[0])
    if abs(x-start[0])>.18:
        result['notes'].append('起点接近台沿，先核对脚下支撑和站位。')
    if 'soar' in abilities and not silk:result['notes'].append('预算为零，未加入灵丝升腾。')
    graph=world.platforms
    next_id=itertools.count()
    queue=[(0.,next(next_id),0.,source,x,silk,())]
    reached=set()
    cache={}
    best=None
    while queue and len(reached)<limit:
        _,_,cost,p,at,left,path=heapq.heappop(queue)
        if (p,left) in reached:continue
        reached.add((p,left))
        dist=math.hypot(p.limit(goal[0])-goal[0],p.y-goal[1])
        if best is None or dist<best[0]:best=dist,p,path
        if p==target:
            best=dist,p,path
            break
        for q in graph:
            if p==q or (q,left) in reached:continue
            if gap(p,q)>21 or q.z-p.z< -32:continue
            if q.z-p.z>32 and not (left and 'soar' in abilities):continue
            key=(p,q,bool(left))
            if key not in cache:
                cache[key]=next(candidates(world,p,q,abilities,bool(left)),None)
            move=cache[key]
            if move is None or move.silk>left:continue
            extra=move.score()+abs(move.start[0]-at)/SPEED
            estimate=abs(move.end[0]-goal[0])/16+abs(q.y-goal[1])/18
            heapq.heappush(queue,(cost+extra+estimate,next(next_id),cost+extra,
                                  q,move.end[0],left-move.silk,path+((move,q),)))
    _,last,path=best
    reached_target=last==target
    result['status']='candidate' if reached_target else 'partial'
    result['explored']=len(reached)
    if not reached_target:
        result['notes'].append('未算通全程。末点只表示当前模型能接近的位置。')
        if len(reached)>=limit:result['notes'].append('已到搜索上限。')
    segments=result['segments']
    platform=source
    for move,landing in path:
        segments.extend(approach(world,platform,x,move.start[0],'dash' in abilities,guard))
        segments.append(compile_move(world,move,platform,landing))
        x=move.end[0]
        platform=landing
    u=last.inset(goal[0])
    if u is None:
        u=x
        result['notes'].append('末台过窄，不再横向微调。')
    if reached_target or path:
        segments.extend(approach(world,platform,x,u,'dash' in abilities,guard))
    result['end']=segments[-1]['end'] if segments else source.pose(x)
    result['silkUsed']=sum(m.silk for m,_ in path)
    result['reviewAt']=[i for i,s in enumerate(segments,1) if s['action'] not in ('walk','sprint')]
    return result


def show(result,first=None):
    print(f"{result['room']}  {result['status']}  {len(result['segments'])} 段  预算 {result['silkBudget']} 丝")
    print('只读推算。每次单独审查一段。前一段停早、受击、未落稳或位置不符时，按新坐标重算。')
    for s in result['notes']:print('提醒',s)
    for i,m in enumerate(result['segments'][:first],1):
        print(f"{i}. {m['action']}  {m['start']} → {m['end']}")
        if m['note']:print('   '+m['note'])
        print('   '+m['keys'])


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='离线推算 SilkPad 按键。只输出建议，不连接游戏。')
    inputs=parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--map',type=Path,help='已保存的 Geometry JSON 副本')
    inputs.add_argument('--atlas',help='本地 Atlas 场景名')
    inputs.add_argument('--demo',help='内置合成图名称')
    starts=parser.add_mutually_exclusive_group()
    starts.add_argument('--from',nargs=2,type=float,dest='start',metavar=('X','Y'))
    starts.add_argument('--trace',type=Path,help='已保存 CSV 的末行站立坐标')
    ends=parser.add_mutually_exclusive_group()
    ends.add_argument('--to',nargs=2,type=float,dest='goal',metavar=('X','Y'))
    ends.add_argument('--gate',help='走到该门内侧，仍需确认通行条件')
    parser.add_argument('--skills',nargs='+',choices=SKILLS,default=[])
    parser.add_argument('--abilities-json',type=Path,help='已保存的同场景 room.json 副本，读取已解锁能力')
    parser.add_argument('--silk',type=int,default=0,help='仅用于本次路线的丝量预算')
    parser.add_argument('--normal-world',action='store_true',help='仅 Atlas 已调查的首幕条件平台')
    parser.add_argument('--list',action='store_true',help='只列扣除体型和伤害区后的站台')
    parser.add_argument('--json',action='store_true')
    parser.add_argument('--first',type=int,help='只输出前若干段')
    parser.add_argument('--limit',type=int,default=150)
    args=parser.parse_args()
    if args.first is not None and args.first<1:parser.error('--first 须为正数')
    if args.map:
        doc=json.loads(sys.stdin.read().lstrip('\ufeff')) if str(args.map)=='-' else read_json(args.map)
        world=Field.snapshot(doc)
    elif args.atlas:
        world=Field.atlas(args.atlas,args.normal_world)
    else:
        from samples import demo
        doc,a,b=demo(args.demo)
        world=Field.snapshot(doc)
        if args.start is None and args.trace is None:args.start=a
        if args.goal is None and args.gate is None:args.goal=b
    if args.list:
        print(json.dumps(dict(room=world.name,platforms=[p.span() for p in world.platforms],
                              gates=world.gates,notes=world.notes),ensure_ascii=False))
        return 0
    if args.trace:args.start=snapshot_pos(args.trace)
    if args.abilities_json:args.skills=room_skills(read_json(args.abilities_json),world.name,args.skills)
    if args.gate:args.goal=door_goal(world,args.gate)
    if args.start is None or args.goal is None:parser.error('需要 --from 或 --trace，以及 --to 或 --gate')
    result=plan(world,args.start,args.goal,args.skills,args.silk,limit=args.limit)
    if args.json:
        if args.first:
            result['totalSegments']=len(result['segments'])
            result['fullPlanEnd']=result.get('end')
            result['segments']=result['segments'][:args.first]
            result['reviewAt']=[i for i in result.get('reviewAt',[]) if i<=args.first]
            if result['segments']:result['end']=result['segments'][-1]['end']
            result['silkUsed']=sum(s.get('silk',0) for s in result['segments'])
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:show(result,args.first)
    return 0 if result['status']=='candidate' else 2


if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print(f'无法规划 {exc}',file=sys.stderr)
        raise SystemExit(1)
