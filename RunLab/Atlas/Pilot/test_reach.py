"""Offline runner contract tests. No controller import or command delivery."""
from __future__ import annotations

import ast
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

if __package__:
    from . import calibrate, motion, reach
    from .samples import demo,rect
else:
    import calibrate
    import motion
    import reach
    from samples import demo,rect


LAB = Path(__file__).resolve().parents[2]
LIVE = LAB/'proof'/'live'
FULL = ('double','dash','wall')


def snapshot(doc, pos, *, frame=1, hp=8, skills=FULL, flags='G', auto=False):
    room = doc['room']
    mode = 'PAUSED/pause' if auto else 'PLAYING'
    stance = 'g>' if 'G' in flags else 'air<'
    x,y = pos
    xy = f'{x},{y}'
    text = f"{room} {mode} {xy} hp{hp}/10 silk11 geo0 Example {'lock' if auto else 'ok'} {stance}"
    if auto:
        text += ' /NewPauseMenuScreen/Container/Controls/ContinueButton'
    state = dict(scene=room,xy=xy,state=text,connected=True,frame=frame,id=f'copy{frame}',
                 velocity='0,0',flags=flags,autoPaused=auto,key='',current='',remaining=0)
    player = {k:a in skills for a,k in reach.nav.SKILL_FIELDS.items() if a!='soar'}
    return dict(state=state, map=doc, progress={'hasSuperJump':False},
                room=dict(scene=room,state=text,player=player,foes=[],movement='native'),
                near=dict(scene=room,here=xy,status=text,samples=[]))


def assert_command(test, keys, room):
    test.assertTrue(keys.startswith('here='+room+' check='),keys)
    test.assertTrue(1000<=reach.nav.length(keys.split())<=6000)
    test.assertNotIn(',,',keys)
    for word in keys.split()[1:]:
        if word.startswith('check='):
            parts = word[6:].split(',')
            test.assertEqual(len(parts),6)
            test.assertGreater(int(parts[-2]),0)
            test.assertIn(parts[-1],('0','1'))
            continue
        pieces=word.split(':')
        test.assertRegex(pieces[1],r'^(?:[lrjca-]+|~[-.\d]+(?:,0,c)?|%[.\d]+)$')
        if pieces[1].startswith('~'):
            for coord in pieces[1][1:].split(',')[:2]:
                test.assertRegex(coord,r'^-?\d+(?:\.\d+)?$')


def confirm_segments(test,doc,start,goal,limit=12):
    """Predicted endpoints only exercise control flow. No claim of real execution."""
    pos = start
    memory = dict(scene=doc['room'],to=goal,unrelated='unchanged')
    steps = []
    for frame in range(1,limit+1):
        s = snapshot(doc,pos,frame=frame)
        before = copy.deepcopy(s)
        result = reach.decide(s,memory)
        test.assertEqual(s,before)
        test.assertEqual(memory['unrelated'],'unchanged')
        test.assertNotEqual(result['status'],'stop',result)
        if result['status']=='done':
            return steps
        assert_command(test,result['keys'],doc['room'])
        test.assertNotIsInstance(result.get('support'),dict)
        steps.append(result)
        pos=result['end']
        memory=json.loads(json.dumps(memory,allow_nan=False))
    test.fail('未能在段数预算内确认模拟终点')


class Contract(unittest.TestCase):
    def test_short_state(self):
        doc,a,b=demo('flat')
        s=reach.short_snapshot('Demo_flat PLAYING 4,1.57 hp8/10 silk11 ok g>',doc)
        self.assertNotIn('connected',s['state'])
        self.assertNotIn('frame',s['state'])
        self.assertTrue(reach.plan(s,{'to':b}).startswith('STOP'))
        r=reach.decide(s,{'to':b},strict=False)
        assert_command(self,r['keys'],doc['room'])
        self.assertNotIn(',0,c',r['keys'])
        self.assertEqual(reach.plan(snapshot(doc,a),{'to':a}),'DONE')

    def test_short_state_cli(self):
        doc,a,b=demo('gap')
        raw=snapshot(doc,a)['state']['state']
        args=['--map','unused.json','--state',raw,'--to',*map(str,b),'--skills',*FULL,'--json']
        out=io.StringIO()
        with patch.object(Path,'read_text',return_value=json.dumps(doc)),contextlib.redirect_stdout(out):
            self.assertEqual(reach.main(args),0)
        r=json.loads(out.getvalue())
        self.assertEqual(r['action'],'dash')
        self.assertEqual(r['trials'],9)
        self.assertIn('395:rc',r['keys'])
        self.assertEqual(r['keys'],reach.plan(snapshot(doc,a),{'to':b}))

    def test_short_state_rejects_uncertain_poses(self):
        doc,a,_=demo('flat')
        text=snapshot(doc,a)['state']['state']
        for raw in (text.replace('Demo_flat','Other'),text.replace('ok','lock'),
                    text.replace('g>','air>'),text+' dead',text+' swim',
                    text.replace('PLAYING','PAUSED/pause'),text.replace('hp8','hp11'),
                    text+' _UIManager/OptionsMenu/',text.replace('PLAYING','LOADING')):
            with self.assertRaises(reach.nav.Unsafe):
                reach.short_snapshot(raw,doc)
        with self.assertRaises(reach.nav.Unsafe):
            reach.short_snapshot(text,doc,flags='WCF')

    def test_scene_and_freshness_guards(self):
        doc,a,b=demo('flat')
        for kwargs in (dict(frame=0),dict(current='100:r'),dict(key='r'),dict(remaining=1),
                       dict(connected=False),dict(velocity='5,0'),dict(flags='S'),
                       dict(velocity='0,-7'),dict(hp=2),dict(xy='50,1.57')):
            s=snapshot(doc,a)
            s['state'].update(kwargs)
            self.assertTrue(reach.plan(s,dict(to=b)).startswith('STOP'),kwargs)
        for key in ('map','room','near'):
            s=snapshot(copy.deepcopy(doc),a)
            s[key]['room' if key=='map' else 'scene']='Other'
            self.assertTrue(reach.plan(s,dict(to=b)).startswith('STOP'))
        self.assertTrue(reach.plan(snapshot(doc,a),dict(to=b,scene='Other')).startswith('STOP'))
        self.assertTrue(reach.plan(snapshot(doc,a),dict()).startswith('STOP'))

    def test_last_result_and_damage(self):
        doc,a,b=demo('flat')
        for last in ('route stopped','safety','manual menu','input timeout','wrong room','disconnected'):
            self.assertTrue(reach.plan(dict(snapshot(doc,a),last=last),dict(to=b)).startswith('STOP'))
        options=dict(to=b)
        cmd=reach.plan(snapshot(doc,a),options)
        assert_command(self,cmd,doc['room'])
        self.assertTrue(reach.plan(snapshot(doc,(30,1.57),hp=7,frame=2),options).startswith('STOP'))

    def test_pause_labels(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a,auto=True)
        assert_command(self,reach.plan(s,dict(to=b)),doc['room'])
        s['state']['autoPaused']=False
        self.assertTrue(reach.plan(s,dict(to=b)).startswith('STOP'))
        s['state']['autoPaused']=True
        s['state']['state']=s['state']['state'].replace('ContinueButton','OptionsButton')
        self.assertTrue(reach.plan(s,dict(to=b)).startswith('STOP'))

    def test_steps_and_no_motion(self):
        doc,a,b=demo('flat')
        for test_poses in ((1,1),(1,2,3)):
            memory=dict(to=b)
            for i in test_poses:
                result=reach.plan(snapshot(doc,a,frame=i),memory)
            self.assertTrue(result.startswith('STOP'),result)
        memory=dict(to=b,max_steps=1)
        assert_command(self,reach.plan(snapshot(doc,a),memory),doc['room'])
        self.assertTrue(reach.plan(snapshot(doc,(30,1.57),frame=2),memory).startswith('STOP'))

    def test_unlocked_only(self):
        doc,a,b=demo('gap')
        s=snapshot(doc,a,skills=['double'])
        self.assertTrue(reach.plan(s,dict(to=b,skills=FULL)).startswith('STOP'))
        s['room']['player'].pop('hasDash')
        self.assertTrue(reach.plan(s,dict(to=b,skills=FULL)).startswith('STOP'))
        self.assertTrue(reach.plan(snapshot(doc,a),dict(to=b,skills=['double'])).startswith('STOP'))

    def test_sprint_and_mirrored_long_flight(self):
        doc,a,b=demo('flat')
        results=confirm_segments(self,doc,a,b)
        self.assertIn(',0,c:danger',results[0]['keys'])
        self.assertNotIn(',0,c',results[-1]['keys'])
        doc,a,b=demo('gap')
        for start,end,side in ((a,b,'r'),(b,a,'l')):
            r=reach.decide(snapshot(doc,start),dict(to=end))
            self.assertEqual(r['status'],'candidate',r)
            self.assertIn('395:'+side+'c',r['keys'])
            self.assertGreater(r['landingX'][0],r['support'][0])
            self.assertLess(r['landingX'][1],r['support'][1])

    def test_intermediate_decks(self):
        results=confirm_segments(self,*demo('steps'))
        self.assertTrue(results[0]['partial'])
        self.assertGreaterEqual(len(results),3)
        self.assertIn('double-dash',[v['action'] for v in results])
        doc,a,b=demo('low')
        low=confirm_segments(self,doc,a,b)[0]
        self.assertEqual(low['source'],'motion')
        self.assertIn('80:rj 395:rc',low['keys'])
        ordinary=reach.decide(snapshot(doc,a,skills=()),dict(to=b))
        self.assertEqual(ordinary['source'],'navigator')
        self.assertEqual(ordinary['action'],'jump')
        self.assertNotIn(':rc',ordinary['keys'])

    def test_no_unverified_long_flight(self):
        doc,a,b=demo('gap')
        s=snapshot(doc,(12.17,1.57))
        with patch.object(reach,'_direct',return_value=None):
            out=reach.plan(s,dict(to=b))
        self.assertIn('STOP 中间跨台',out)
        doc,a,b=demo('trap')
        self.assertTrue(reach.plan(snapshot(doc,a),dict(to=b)).startswith('STOP'))

    def test_no_crossing_gate_or_through_actor(self):
        doc,a,b=demo('gap')
        doc['rows'].append(rect(16,0,19,30,layer='Transition Gates',trigger=True))
        self.assertTrue(reach.plan(snapshot(doc,a),dict(to=b)).startswith('STOP'))
        doc,a,b=demo('flat')
        s=snapshot(doc,a)
        s['near']['samples']=[dict(name='Threat',layer=11,hp=200,risk=2,xy='5,1.57',size='2,2',vel='0,0')]
        self.assertTrue(reach.plan(s,dict(to=b)).startswith('STOP'))

    @unittest.skipUnless((LAB/'Auto'/'runner.py').is_file(),'Runner source not present')
    def test_registry(self):
        # Read the allowlist only. The runner imports a controller and is not loaded.
        root=ast.parse((LAB/'Auto'/'runner.py').read_text(encoding='utf-8-sig'))
        allow=next(stmt for stmt in root.body if isinstance(stmt,ast.Assign)
                   and any(isinstance(t,ast.Name) and t.id=='ALLOW' for t in stmt.targets))
        self.assertIn('reach',ast.literal_eval(allow.value))
        self.assertEqual(reach.OBSERVE.split(),['room','near','map','read=hasSuperJump','status'])

    @unittest.skipUnless((LAB/'Auto'/'guard.py').is_file(),'Pure preflight module not present')
    def test_preflight_grammar(self):
        spec=importlib.util.spec_from_file_location('offline_guard',LAB/'Auto'/'guard.py')
        guard=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        for name in ('flat','low','gap','steps','tower'):
            doc,a,b=demo(name)
            for result in confirm_segments(self,doc,a,b):
                self.assertEqual(guard._kind(result['keys'],doc['room']),'action')
        with self.assertRaises(guard.StopInput):
            guard._kind('here=Demo 3000:~34,,c:danger','Demo')


class SavedRooms(unittest.TestCase):
    def test_recorded_clear_and_blocked_dashes(self):
        files=['fort06-map.json','fort06-cross1.csv','fort06-platform.csv','fort06-east.csv']
        if not all((LIVE/name).is_file() for name in files):
            self.skipTest('Saved examples not present')
        world=motion.nav.Field.snapshot(json.loads((LIVE/files[0]).read_text(encoding='utf-8-sig')))
        for name in files[1:]:
            rows=calibrate.load(LIVE/name)
            i=next(n for n,v in enumerate(rows) if v['key']=='rc')
            x,y=rows[i]['x'],rows[i]['y']
            self.assertGreater(rows[i]['vx'],5.)
            measured=calibrate.interpolate(rows,i,'x',480)-x
            run=motion.dash_distance(.48)
            points=[(x+motion.dash_distance(n*.02),y) for n in range(25)]
            contact=motion._blocked(points,world)
            self.assertEqual(contact,name=='fort06-east.csv')
            if contact:
                walls=world.window(x,y-motion.nav.FOOT,x+run,y+.53)
                edge=min(l for l,_,_,_,kind,_ in walls if kind=='solid' and l>x)
                self.assertAlmostEqual(edge-motion.CONTACT-x,measured,delta=.03)
                self.assertLess(measured,run-3)
            else:
                self.assertAlmostEqual(run,measured,delta=.6)

    def test_four_saved_terrain_sequences(self):
        for name,a,b in (('fort01-exit',(332.81,10.3),(397,11.57)),
                         ('fort06',(365.32,153.61),(396,159.55)),
                         ('fort08-reenter',(4.,48.57),(57,38.57)),
                         ('fort12',(44.04,54.57),(61.2,82.57))):
            with self.subTest(room=name):
                path=LIVE/(name+'-map.json')
                if not path.is_file():
                    self.skipTest('Saved room not present')
                doc=json.loads(path.read_text(encoding='utf-8-sig'))
                results=confirm_segments(self,doc,a,b,limit=9)
                self.assertLessEqual(len(results),6)
                for item in results:
                    if 'dash' in item['action']:
                        self.assertEqual(item['trials'],9)
                        self.assertGreater(item['landingX'][0]-item['support'][0],.44)
                        self.assertGreater(item['support'][1]-item['landingX'][1],.44)

    def test_recorded_wall_and_double(self):
        names=['fort12-map.json','fort12-wall1.csv','fort12-wall2.csv','fort08.csv']
        if not all((LIVE/name).is_file() for name in names):
            self.skipTest('Saved examples not present')
        doc=json.loads((LIVE/names[0]).read_text(encoding='utf-8-sig'))
        first,second,upper=[calibrate.load(LIVE/name) for name in names[1:]]
        for rows in (first,upper):
            i=next(i for i,q in enumerate(rows) if 'j' in q['key'])
            peak=max(q['y'] for q in rows[i:] if q['ms']-rows[i]['ms']<1050)
            self.assertAlmostEqual(peak-rows[i]['y'],max(motion.vertical(motion.Arc(420,True))),delta=.08)
        q=second[0]
        r=reach.decide(snapshot(doc,(q['x'],q['y']),flags=q['flags']),dict(to=(35.21,69.57)))
        self.assertEqual(r['action'],'vault')
        self.assertAlmostEqual(r['end'][1],second[-1]['y'],delta=.04)
        self.assertTrue(r['partial'])


if __name__=='__main__':
    unittest.main()
