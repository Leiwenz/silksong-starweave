"""Run a bounded trial. Plans can only use movement, attack, bind and tools.
Uses SilkPad snapshots. Never changes an FSM, inventory, health or game position.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import sys
import time

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import sea_trial as ai
from Auto.guard import StopInput, check_plan
import controller as pad

SCENE = ai.ROOM
INFO = 'room scan near read=HeroCorpse,bayFort08_battleCompleted,Seafarer status'
QUICK = INFO.replace('scan ', '')
TOKENS = re.compile(r'([1-9]\d{0,3}):(-|[lrudjacbsf]+|\*[lrudjc]*)(?::(?:wall|land|air|hit|[xy][<>]\d+(?:\.\d+)?))?')
GUARD = 'check=41.7,72,3.4,23,1,0'

def snapshot(reply, stamp, *, local=False):
    q = pad.data('status', since_ns=stamp)
    if q.get('scene') != SCENE or q.get('id') != reply.split(' ')[0]:
        raise StopInput("stale or different room")
    row = {k:pad.data(k, since_ns=stamp) for k in ('room','near','progress')}
    if any(row[k].get('scene') != SCENE for k in ('room','near')):
        raise StopInput('mismatched scene')
    row.update(state=q, fsms='' if local else pad.read('fsms.txt', since_ns=stamp))
    return row

def validate(cmd):
    steps = []
    total = 0
    for token in cmd.split():
        if token in ('here='+SCENE, GUARD):
            continue
        m = TOKENS.fullmatch(token)
        if not m or int(m[1]) > 1750:
            raise StopInput('not a trial action: '+token)
        total += int(m[1])
        steps += [GUARD, token]
    if not 0 < total <= 3400 or len(steps) > 28:
        raise StopInput('unbounded trial input')
    return ' '.join(steps)

def decide(s, m):
    q = s['state']
    check_plan(q, q)
    if ' Seafarer ' not in q['state'] or s['room']['player'].get('mode') != 'Off':
        return 'STOP character or game mode changed'
    if s['progress'].get('completedMemory_seafarer') is not True:
        return 'STOP missing memory'
    return ai.plan(s, m)

def summary(s):
    q = s['state']
    enemies, cocoon = ai.recognize(s)
    return dict(time=q['time'],frame=q['frame'],xy=q['xy'],v=q['velocity'],flags=q['flags'],
                hero=q['state'].split(' _UIManager')[0],timer=s['room']['timer'],
                foes=[(e.wave,e.name,e.action,e.x,e.y,e.hp) for e in enemies],cocoon=cocoon,
                pool=s['progress'].get('HeroCorpseMoneyPool'),
                done=s['progress'].get('bayFort08_battleCompleted'),
                hazards=[(a.get('name'), a.get('xy'), a.get('vel')) for a in s['near'].get('samples',[])
                        if a.get('risk') and a.get('layer')!=2])

def run(limit, seconds, *, simulated=False, until_wave=0, tag=None, resume_at=None):
    if not (1<=limit<=360 and 1<=seconds<=150):
        raise ValueError('trial bounds')
    epoch = pad.session_epoch()
    stop = time.monotonic()+seconds
    q = pad.data()
    if resume_at and not simulated:
        if q['xy'] != resume_at or q['scene'] != SCENE or ' Seafarer ' not in q['state']:
            raise StopInput('not the verified pause')
        pad.play('menu 82:p 490:- normal', expect=SCENE, epoch=epoch, resume_at=resume_at)
        time.sleep(.15)
        q=pad.data()
    check_plan(q,q)
    if q['scene']!=SCENE or not re.match(r'Bay_Fort_08 .+ Seafarer ', q['state']):
        raise StopInput('outside trial')
    with pad.request(INFO,expect=SCENE,epoch=epoch) as ack:
        s = snapshot(*ack)
    m = {}
    dest = LAB/'proof'/'routes'/((tag or dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))+'-trial.jsonl')
    dest.parent.mkdir(exist_ok=True,parents=True)
    if simulated:
        print(json.dumps(summary(s),ensure_ascii=False))
        return decide(s,m)
    print(dest.name,flush=True)
    with dest.open('x',encoding='utf8') as log:
        for i in range(limit+1):
            row = summary(s)
            result = decide(s,m)
            if row['foes'] and until_wave and row['foes'][0][0]>=until_wave:
                result='STOP reached wave'
            if i==limit or time.monotonic()+8.5>=stop:
                result='STOP limit'
            row.update(action=result,step=i,reason=m.get('sea_trial',{}).get('reason'))
            print(i,row['hero'].split(' ',2)[-1].split(' geo')[0],';'.join('%s:%s %s'%(e[2],e[5],e[3]) for e in row['foes']),row['reason'],flush=True)
            print(json.dumps(row,ensure_ascii=False,separators=(',',':')),file=log,flush=True)
            if result=='DONE' or result.startswith('STOP'):
                return result
            line = validate(result)
            try:
                local = bool(row['foes']) or row['pool'] > 0
                with pad.request(line+' '+(QUICK if local else INFO),expect=SCENE,observed=s['state'],
                                 epoch=epoch,deadline=stop,follow_status=True) as ack:
                    s=snapshot(*ack,local=local)
            except (StopInput,OSError,TimeoutError) as exc:
                print(json.dumps(dict(stop=str(exc).split(' _UIManager')[0]), ensure_ascii=False),file=log)
                if str(exc)=='position changed':
                    # Discard the stale plan. The hero can move >2.5 units between
                    # periodic samples while falling. Start with a fresh pose.
                    with pad.request(QUICK,expect=SCENE,epoch=epoch,deadline=stop) as ack:
                        s=snapshot(*ack,local=True)
                    check_plan(s['state'],s['state'])
                    continue
                raise
        return 'STOP end'

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--play',action='store_true')
    p.add_argument('--steps',type=int,default=50)
    p.add_argument('--seconds',type=int,default=38)
    p.add_argument('--until-wave',type=int,default=0)
    p.add_argument('--resume-at')
    args=p.parse_args()
    try:
        print(run(args.steps,args.seconds,simulated=not args.play,until_wave=args.until_wave,resume_at=args.resume_at))
    except (StopInput,ValueError,OSError,TimeoutError) as exc:
        print('STOP',str(exc).split(' _UIManager')[0])
        sys.exit(2)
