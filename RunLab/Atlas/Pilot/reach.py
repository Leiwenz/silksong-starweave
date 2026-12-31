"""One-room Pilot adapter. Only the CLI reads explicit offline copies. No client import."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys

if __package__:
    from . import navigator as nav, motion
else:
    import navigator as nav
    import motion


OBSERVE = 'room near map read=hasSuperJump status'
_N = r'-?\d+(?:\.\d+)?'
_STATE = re.compile(
    rf'(?P<room>[\w.-]+) (?P<mode>PLAYING|PAUSED/pause|PLAYING/pause) '
    rf'(?P<xy>{_N},{_N}) hp(?P<hp>\d+)/(?P<maximum>\d+) silk(?P<silk>\d+) '
    r'(?:geo\d+ \S+ )?(?P<input>ok|lock) (?P<stance>g|air)[<>](?: .*)?', re.ASCII)
_MENU = re.compile(r'ClearSave|SaveProfile|Delete|OptionsMenu|OptionsScreen|Remap|QuitTo|ExitTo', re.I)
_FAIL = re.compile(r'\b(?:safety|error|disconnect(?:ed)?|manual menu|input timeout|wrong room|route stopped)\b',re.I)
_CONTINUE = '/NewPauseMenuScreen/Container/Controls/ContinueButton'


def _require(value, message):
    if not value:
        raise nav.Unsafe(message)


def _parse(text):
    match = _STATE.fullmatch(text.strip())
    _require(match, '需要包含房间、状态、坐标、生命、丝量和站立标记的状态短串')
    _require(0 < int(match['hp']) <= int(match['maximum']), '当前生命值无效')
    _require(not match['room'].startswith(('Menu_', 'Pre_Menu', 'End_Game')), '当前不在可导航的房间')
    _require(not _MENU.search(text) and not re.search(r'\b(dead|hazard|trans|swim|atk|sprint)\b',text),
             '先确认菜单、转场或当前动作已结束')
    return match


def short_snapshot(text, geometry, skills=(), flags=None):
    """Geometry-only CLI input. Never synthesise an active controller or frame."""
    view = _parse(text)
    scene = view['room']
    _require(view['mode']=='PLAYING' and view['input']=='ok', '短串无法确认自动暂停或回控')
    _require(geometry['room']==scene, '地图与状态短串房间不匹配')
    if not flags and view['stance']=='g':
        flags = 'G'
    _require((flags,view['stance']) in (('G','g'),('WCF','air')), '空中需独立确认贴墙标记 WCF')
    player = {nav.SKILL_FIELDS[key]: True for key in skills}
    state = dict(scene=scene,state=text.strip(),xy=view['xy'],flags=flags)
    return dict(state=state,map=geometry,room=dict(scene=scene,player=player,foes=[]),
                near=dict(scene=scene,here=view['xy'],samples=[]))


def _snapshot(s, options, strict):
    state, room, near = s['state'],s['room'],s['near']
    scene = state['scene']
    _require(scene==room['scene']==near['scene']==s['map']['room'] and s['map']['rows'],
             '地图、附近观测或房间不匹配')
    _require(scene==options.get('scene', scene), '不是指定的目标房间')
    _require(not _FAIL.search(s.get('last','')), '上一段已中断，需检查状态')
    view = _parse(state['state'])
    _require(scene==view['room'] and math.dist(nav.xy(state['xy']),nav.xy(view['xy']))<=.3,
             '状态短串与角色位置不一致')
    paused = view['mode']!='PLAYING'
    if paused:
        _require(state.get('autoPaused') is True and state['state'].rstrip().endswith(_CONTINUE),
                 '手动暂停或不在自动暂停的继续按钮')
    else:
        _require(not state.get('autoPaused') and not state.get('paused') and view['input']=='ok',
                 '未确认角色已恢复控制')
    _require(not state.get('key') and not state.get('current') and not state.get('remaining'),
             '上一段按键仍在进行')
    if strict:
        _require(state['connected'] is True and state['key']==state['current']==''
                 and type(state['remaining']) is int and state['remaining']==0, '控制器未就绪')
        _require(type(state['frame']) is int and state['frame']>0 and isinstance(state['id'],str),
                 '缺少当前观测帧')
        _require(isinstance(near['samples'],list) and isinstance(room['foes'],list) and
                 math.dist(nav.xy(near['here']),nav.xy(state['xy']))<=1.25, '附近观测缺失或已过期')
    _require(room.get('movement','native')=='native', '地图模型只适用于原生移动')
    player = dict(room.get('player') or {})
    soar = (s.get('progress') or {}).get('hasSuperJump')
    if soar is False or (soar is True and 'hasSuperJump' not in player):
        player['hasSuperJump'] = soar
    options_skills = options.get('skills')
    skills = nav.unlocked(player,None) & nav.unlocked(player,options_skills)
    local = dict(s,room=dict(room,player=player))
    obs = nav.observe(local,skills)
    _require(obs.hp==int(view['hp']) and obs.silk==int(view['silk']), '观测资源数值冲突')
    _require(obs.grounded==(view['stance']=='g'), '着地标记与状态冲突')
    _require(not set(obs.flags)&set('!AJ2BPVDRS') and abs(obs.velocity[0])<=.5
             and (abs(obs.velocity[1])<=.55 if obs.grounded else -8.5<=obs.velocity[1]<=2.),
             '角色尚未停稳')
    _require(obs.grounded or ('W' in obs.flags and 'C' in obs.flags and 'wall' in skills),
             '未落地或未稳定贴墙')
    return local,obs


def _direct(solver,goal,target):
    if not solver:
        return None
    if math.dist(solver.obs.pos,goal)>52 and not (
            solver.src and target!='wall' and solver.src==solver.world.stance(*goal)):
        return None
    solver.goal = goal
    return solver.solve(target)


def _stage(solver,goal,trail=()):
    """Check a few nearby intermediate ledges. Reuse geometry for this frame only."""
    if not solver or not solver.src:
        return None
    src = solver.src
    dest = solver.world.stance(*goal)
    if not dest or src==dest:
        return None
    def distance(q):
        return math.hypot(q.limit(goal[0])-goal[0],1.15*(q.y-goal[1]))
    choices = []
    seen = set()
    for p in solver.world.platforms:
        if p==src or p==dest or p.right-p.left<1.2:
            continue
        delta = distance(src)-distance(p)
        gap = max(0.,p.left-src.right,src.left-p.right)
        rise = p.y-src.y
        # Ignore overlapping copies of the current floor and the destination.
        if delta<.8 or gap>22 or not -18<=rise<=30:
            continue
        # Avoid shortcuts which lose the height just gained or re-enter a
        # previous support. Let the complete graph validate any such detour.
        if (goal[1]-src.y)*rise<0 and abs(rise)>1.5:
            continue
        if any(p.margin(x/2)>=-.20 and abs(y/2-p.y)<.35 for x,y,_ in trail):
            continue
        if abs(p.y-dest.y)<.03 and max(p.left,dest.left)<min(p.right,dest.right):
            continue
        marker = tuple(round(n,1) for n in p.span())
        if marker in seen:
            continue
        seen.add(marker)
        margin = min(2.5,(p.right-p.left)/3)
        # For an overhead shelf, aim near the exposed side so the return can
        # settle on it within the segment budget, then walk in a fresh frame.
        if rise>0 and p.left>src.left+.8 and p.right>=src.right-.8:
            u = p.left+margin
        elif rise>0 and p.right<src.right-.8 and p.left<=src.left+.8:
            u = p.right-margin
        else:
            front = solver.x+math.copysign(14,goal[0]-solver.x)
            u = min(p.right-margin,max(p.left+margin,front))
        choices.append((gap+.65*abs(rise)-.25*delta,u,p.y))
    for _,x,y in sorted(choices)[:4]:
        result = _direct(solver,(x,y),'platform')
        if result and result['status']=='candidate' and result['action']!='walk':
            return dict(result,source='motion',partial=True)
    return None


def _candidate(s,obs,goal,target,min_hp,tolerance,meta,options):
    solver = motion.Planner(obs,goal,'/pause' in obs.text,5)
    direct = _direct(solver,goal,target)
    if direct and (direct['status']!='done' or not obs.grounded):
        meta.pop('route',None)
        return dict(direct,source='motion')
    _require(target!='wall' and obs.grounded,'当前站位无法稳妥连接目标墙面或平台')
    _require(solver.world.stance(*goal),'未找到目标站台')
    stage = _stage(solver,goal,meta['trail'])
    if stage:
        meta.pop('route',None)
        return stage
    # The graph finds intermediate decks. Independently simulate long flights
    # before using them, even when the final goal is several platforms away.
    route = meta.setdefault('route',{})
    command = nav.navigate(s,route,*goal,skills=obs.skills,expected_scene=obs.scene,
                           min_hp=min_hp,tolerance=tolerance,silk_reserve=options.get('silk_reserve',0),
                           combat=options.get('combat') is True,search_limit=options.get('search_limit',120))
    if command=='DONE':
        return dict(status='done',keys='',source='navigator')
    if command.startswith('STOP '):
        raise nav.Unsafe(command[5:])
    pending = route['pilot_nav']['pending']
    phase, end = pending['phase'],pending['end']
    if phase in ('dash','double-dash','wall') or (phase=='double' and
            (abs(end[0]-pending['takeoff'][0])>=8 or end[1]-obs.pos[1]>7.5)):
        checked = _direct(solver,end,'platform')
        _require(checked and checked['status']=='candidate', '中间跨台未通过起跳偏差与落点复核')
        meta.pop('route',None)
        return dict(checked,source='navigator+motion',partial=True)
    return dict(status='candidate',keys=command,source='navigator',action=phase,
                end=end,timeoutMs=nav.length(command.split()),partial=math.dist(goal,end)>tolerance)


def decide(s, options, *, strict=True):
    """Return one checked suggestion. Only options['reach'] is used as route memory."""
    meta = None
    try:
        _require(isinstance(options,dict) and 'to' in options,'缺少目标 to=[x,y]')
        goal = nav.xy(options['to'])
        target = options.get('target','auto')
        _require(target in ('auto','platform','wall'), '目标类型无效')
        tolerance = float(options.get('tolerance',.6))
        _require(0<tolerance<=1.5,'目标容差必须大于 0 且不超过 1.5')
        minimum = max(1,nav.amount(options.get('min_hp',3)))
        local,obs = _snapshot(s,options,strict)
        _require(obs.hp>=minimum,'生命值低于导航下限')
        objective = [obs.scene,*goal,target]
        meta = options.setdefault('reach',dict(objective=objective,steps=0,trail=[]))
        _require(isinstance(meta,dict) and meta.get('objective')==objective,'房间或目标已变更，请重新规划')
        if meta.get('stop'):
            raise nav.Unsafe(meta['stop'])
        if strict:
            current = s['state']['frame']
            _require(current>meta.get('frame',-1),'尚未获得新的观测帧')
            meta['frame'] = current
        _require(obs.hp>=meta.get('hp',obs.hp),'上一段受伤，请检查落点')
        meta['hp'] = obs.hp
        if obs.grounded and target!='wall' and math.dist(goal,obs.pos)<=tolerance:
            world=nav.scene_field(obs,[])
            src=nav.standing(world,obs)
            dest=world.stance(*goal)
            _require(dest and abs(src.z-dest.z)<.009 and
                     max(src.left,dest.left)<min(src.right,dest.right),'目标未在同一已确认站台')
            return dict(status='done',keys='')
        _require(meta['steps']<nav.amount(options.get('max_steps',40)),'达到导航步数上限')
        result = _candidate(local,obs,goal,target,minimum,tolerance,meta,options)
        _require(result['status']!='stop',result.get('reason','缺少可用动作'))
        if result['status']=='candidate':
            text = result['keys']
            _require(text.startswith('here='+obs.scene+' check=') and 1000<=nav.length(text.split())<=6000,
                     '动作缺少守卫或超过时长限制')
            _require(',,' not in text and ':%-' not in text,'动作包含运行器不支持的坐标')
            marker = [round(obs.pos[0]*2),round(obs.pos[1]*2),result['action']]
            trail = meta['trail']
            _require(trail.count(marker)<2,'同一位置重复尝试，停止当前路线')
            trail.append(marker)
            del trail[:-8]
            meta['steps'] += 1
        return result
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,ZeroDivisionError) as exc:
        reason = str(exc) if isinstance(exc,nav.Unsafe) else '导航参数或观测字段无效'
        if isinstance(meta,dict):
            meta['stop'] = reason
        return dict(status='stop',reason=reason,keys='')


def plan(s,memory):
    """Auto.runner protocol. Never opens any files or sends the returned text."""
    result = decide(s,memory)
    if result['status']=='done':
        return 'DONE'
    if result['status']=='stop':
        return 'STOP '+result['reason']
    return result['keys']


def main(argv=None):
    parser = argparse.ArgumentParser(description='使用已保存的状态和地图打印单段导航建议，不发送操作。')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--snapshot',type=Path)
    source.add_argument('--state',help='已保存的房间状态短串')
    parser.add_argument('--map',type=Path,help='使用 --state 时指定对应碰撞地图')
    parser.add_argument('--flags',choices=('G','WCF'))
    parser.add_argument('--scene')
    parser.add_argument('--to',type=float,nargs=2,required=True,metavar=('X','Y'))
    parser.add_argument('--target',choices=('auto','platform','wall'),default='auto')
    parser.add_argument('--skills',nargs='*',choices=tuple(nav.SKILL_FIELDS))
    parser.add_argument('--min-hp',type=int,default=3)
    parser.add_argument('--tolerance',type=float,default=.6)
    parser.add_argument('--json',action='store_true')
    args = parser.parse_args(argv)
    opts = dict(to=args.to,target=args.target,skills=args.skills,min_hp=args.min_hp,tolerance=args.tolerance)
    if args.scene:
        opts['scene'] = args.scene
    try:
        if args.snapshot:
            if args.map or args.flags:
                parser.error('完整快照不能覆盖地图或状态标记')
            s = json.loads(args.snapshot.read_text(encoding='utf-8-sig'))
        else:
            if not args.map:
                parser.error('状态短串需要 --map')
            geometry = json.loads(args.map.read_text(encoding='utf-8-sig'))
            s = short_snapshot(args.state,geometry,args.skills or (),args.flags)
        result = decide(s,opts,strict=False)
    except nav.Unsafe as exc:
        result = dict(status='stop',keys='',reason=str(exc))
    except (OSError,ValueError,KeyError,TypeError):
        parser.error('无法读取 JSON 副本，请检查路径和格式')
    if args.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        print(result['keys'] or (result['status'].upper()+' '+result.get('reason','')).rstrip())
    return 2 if result['status']=='stop' else 0


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
