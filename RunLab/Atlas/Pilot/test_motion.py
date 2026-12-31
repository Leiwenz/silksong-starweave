"""Offline tests, including optional checks against previously copied field observations."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import math
import re
import unittest
from pathlib import Path

if __package__:
    from . import calibrate, motion
    from .samples import demo, rect
else:
    import calibrate
    import motion
    from samples import demo, rect


DATA = Path(__file__).resolve().parents[2]/'proof'/'live'
SKILLS = dict(hasDash=True,hasDoubleJump=True,hasWalljump=True)
WALL = dict(hasWalljump=True)


def snapshot(doc,at,flags='G',skills=None):
    room = doc['room']
    return dict(map=doc,
                state=dict(scene=room,state='PLAYING',flags=flags,xy=at,velocity='0,0',
                           hp=8,connected=True,current='',remaining=0),
                room=dict(scene=room,player=SKILLS.copy() if skills is None else skills.copy()),
                near=dict(scene=room,here=at,samples=[]))


def scene(*boxes):
    return dict(room='Example_01',rows=list(boxes))


def mirror(doc):
    mirrored = copy.deepcopy(doc)
    for row in mirrored['rows']:
        l,b,r,t = row['bounds']
        row['bounds'] = [-r,b,-l,t]
    return mirrored


class Checks(unittest.TestCase):
    def candidate(self, s, goal, **kw):
        before = copy.deepcopy(s)
        r = motion.recommend(s,*goal,**kw)
        self.assertEqual(s,before)
        self.assertEqual(r['status'],'candidate',r)
        self.assertTrue(r['keys'].startswith('here='+s['state']['scene']+' check='))
        self.assertEqual(r['timeoutMs'],motion.nav.length(r['keys'].split()))
        self.assertTrue(1000<=r['timeoutMs']<=6000)
        for token in r['keys'].split()[1:]:
            if token.startswith('check='):
                l,u,b,t,h,g = map(float,token[6:].split(','))
                self.assertTrue(l<=u and b<=t and h==s['state']['hp'] and g in (0,1))
            else:
                self.assertRegex(token,r'^[1-9]\d*:(?:[lr]?[jc]|[lr-]|~[-.\d]+(?:,0,c)?)(?::(?:danger|wall|control|lock))?$')
        if r['action']!='walk':
            self.assertEqual(r['trials'],9)
        json.dumps(r,allow_nan=False)
        return r

    def stop(self, s, goal, **kw):
        r = motion.recommend(s,*goal,**kw)
        self.assertEqual(r['status'],'stop',r)
        self.assertFalse(r['keys'])
        self.assertTrue(r['reason'])


class Transfers(Checks):
    def test_ordinary_jump_both_directions(self):
        doc = scene(rect(0,-2,8,0),rect(11,-2,19,2))
        for d in (1,-1):
            s = snapshot(doc if d>0 else mirror(doc),(6.5*d,1.57),skills={})
            r = self.candidate(s,(14*d,3.55))
            self.assertEqual(r['action'],'jump')
            self.assertIn(':rj' if d>0 else ':lj',r['keys'])
            self.assertGreaterEqual(r['landingX'][0],r['support'][0])
            self.assertLessEqual(r['landingX'][1],r['support'][1])

    def test_low_roof_changes_hold(self):
        doc = scene(rect(0,-2,8,0),rect(9,-2,19,2),rect(0,6.38,19,9))
        r = self.candidate(snapshot(doc,(6.5,1.57),skills={}),(12,3.55))
        self.assertIn('175:rj',r['keys'])
        self.assertLess(r['apex'][1]+.53,6.38)

    def test_low_tunnel_requires_measured_dash_height(self):
        for roof,rise,hold in ((4.5,0,80),(7.4,3,230),(3.65,0,None)):
            doc=scene(rect(0,-2,8,0),rect(16,-2,30,rise),rect(0,roof,32,roof+3))
            s=snapshot(doc,(6.5,1.55),skills={'hasDash':True})
            goal=(22.4,rise+1.55)
            if hold:
                r=self.candidate(s,goal)
                self.assertIn(f'{hold}:rj 395:rc',r['keys'])
                self.assertLess(r['apex'][1]+.53,roof)
                self.stop(s,goal,skills=[])
            else:
                self.stop(s,goal)

    def test_double_landing_and_locked_skill(self):
        doc,a,b = demo('double')
        s = snapshot(doc,a)
        r = self.candidate(s,b)
        self.assertEqual(r['action'],'double')
        self.assertGreaterEqual(r['keys'].count('check='),3)
        self.assertIn('65:r',r['keys'])
        s['room']['player'].update(hasDoubleJump=False,hasWalljump=False)
        self.stop(s,b,skills=['double','wall'])

    def test_dash_and_double_dash(self):
        doc,a,b = demo('gap')
        r = self.candidate(snapshot(doc,a),b)
        self.assertEqual(r['action'],'dash')
        self.assertIn('395:rc',r['keys'])
        self.stop(snapshot(doc,a),b,skills=['double'])
        wide = scene(rect(0,-2,16,0),rect(34,-2,49,0))
        r = self.candidate(snapshot(wide,(15.1,1.57)),(37,1.57))
        self.assertEqual(r['action'],'double-dash')
        self.stop(snapshot(wide,(15.1,1.57)),(37,1.57),skills=['dash'])

    def test_does_not_brake_dash_on_narrow_deck(self):
        doc = scene(rect(0,-2,7,0),rect(20,-2,21.1,0))
        self.stop(snapshot(doc,(6.2,1.57)),(20.51,1.57))

    def test_forbidden_walls_and_gates(self):
        doc,a,b = demo('tower')
        doc['rows'].append(rect(12.9,0,13.8,21,name='Non Slider',trigger=True))
        self.stop(snapshot(doc,a),b)
        for row in (rect(10,-2,12,30,trigger=True,hazard=True),
                    rect(10,-2,12,30,trigger=True,layer='Transition Gates')):
            doc,a,b = demo('tower')
            doc['rows'].append(row)
            self.stop(snapshot(doc,a),b)

    def test_wall_target_both_directions(self):
        doc,_,_ = demo('tower')
        for d in (1,-1):
            s = snapshot(doc if d>0 else mirror(doc),(3*d,1.57),skills=WALL)
            goal = (12.735*d,11.8)
            r = self.candidate(s,goal,target='wall')
            self.assertEqual(r['action'],'climb')
            self.assertIn(':wall',r['keys'])
            self.assertIn('105:r' if d>0 else '105:l',r['keys'])
            self.assertLess(math.dist(r['end'],goal),.45)
            self.stop(s,goal,target='platform')

    def test_wall_kicks_are_guarded(self):
        doc,a,b = demo('tower')
        s = snapshot(doc,a,skills=WALL)
        r = self.candidate(s,b)
        self.assertEqual(r['action'],'vault')
        self.assertGreaterEqual(r['kicks'],2)
        self.assertEqual(len(re.findall(r'check=[^ ]+,0 380:rj',r['keys'])),r['kicks'])
        self.assertTrue(r['partial'])
        self.assertIn(':lock',r['keys'])
        self.stop(s,b,max_kicks=1)
        self.stop(s,b,skills=[])

    def test_clinging_kick_and_turn(self):
        doc,_,b = demo('tower')
        s = snapshot(doc,(12.735,7.12),'WCF',WALL)
        r = self.candidate(s,b)
        self.assertEqual(r['entry'],'cling')
        self.assertIn(',0 380:rj',r['keys'])
        self.stop(snapshot(doc,(12.735,7.12),'F'),b)
        self.stop(snapshot(doc,(12.735,7.12),'C'),b)
        self.stop(snapshot(doc,(11.5,7.12),'WCF'),b)
        self.stop(s,b,skills=[])

    def test_discontinuous_wall(self):
        doc = scene(rect(0,-2,10,0),rect(10,0,12,9),rect(10,15,12,26))
        self.stop(snapshot(doc,(9.735,6.55),'WCF'),(9.735,22.45),target='wall')

    def test_wall_millimetric_seam_is_not_a_step(self):
        rows = [rect(10.002,0,13,6),rect(10,6,13,14)]
        w = motion.nav.Field.snapshot(scene(*rows))
        aligned = motion.faces(w,9.735,6.1,.1)
        self.assertEqual(len(aligned),1)
        self.assertEqual((aligned[0].low, aligned[0].high),(0,14))
        rows[0] = rect(10.12,0,13,6)
        w = motion.nav.Field.snapshot(scene(*rows))
        self.assertEqual(len(motion.faces(w,9.735,6.1,.2)),2)
        rows[0] = rect(10,0,13,5.85)
        w = motion.nav.Field.snapshot(scene(*rows))
        self.assertEqual(len(motion.faces(w,9.735,6.1,.2)),2)

    def test_reverse_around_shelf_both_sides(self):
        doc = scene(rect(9.73,-2,17,0),rect(10,8.27,14,16.19),rect(7.58,15.72,18,16.95))
        for d in (1,-1):
            s = snapshot(doc if d>0 else mirror(doc),(11*d,1.57))
            goal = (9*d,18.52)
            r = self.candidate(s,goal)
            self.assertEqual(r['action'],'turn-vault')
            self.assertEqual(r['entry'],'turn-double')
            self.assertGreaterEqual(r['returnTrials'],r['trials'])
            self.assertRegex(r['keys'],r':wall 105:[lr] check=[^ ]+,0 \d+:[lr]j')
            self.assertAlmostEqual(r['contactX'],9.735*d)
            self.stop(s,goal,max_kicks=0)
            self.stop(s,goal,skills=['double'])
        doc['rows'].append(rect(5,11,6.8,15,trigger=True,hazard=True))
        self.stop(snapshot(doc,(11,1.57)),(9,18.52))

    def test_one_way_lets_hero_jump_through(self):
        doc = scene(rect(0,-2,5,0),rect(-2,3.8,9,4,oneway=True))
        r = self.candidate(snapshot(doc,(3,1.57),skills={}),(6.5,5.55))
        self.assertEqual(r['action'],'jump')
        doc['rows'][1]['oneway']=False
        self.stop(snapshot(doc,(3,1.57),skills={}),(6.5,5.55))

    def test_vertical_launch_around_an_overhang(self):
        doc = scene(rect(0,-2,5,0),rect(2.5,3.8,9,4))
        r = self.candidate(snapshot(doc,(3,1.57),skills={}),(6.5,5.55))
        self.assertLess(r['takeoff'],2.)
        self.assertRegex(r['keys'],r'\d+:j \d+:rj')

    def test_flat_walk_and_confirmation(self):
        doc,a,_ = demo('flat')
        r = self.candidate(snapshot(doc,a),(37,1.57))
        self.assertTrue(r['partial'])
        self.assertIn(',0,c:danger',r['keys'])
        self.assertEqual(motion.recommend(snapshot(doc,a),*a)['status'],'done')
        self.assertTrue(self.candidate(snapshot(doc,a),(100,1.57))['partial'])
        self.stop(snapshot(doc,a),(200,1.57))

    def test_no_movement_on_stale_or_unsafe_input(self):
        doc,a,b = demo('gap')
        for change in (dict(hp=1),dict(connected=False),dict(remaining=1),dict(current='busy'),
                       dict(state='PAUSED/pause'),dict(state='PLAYING lock'),dict(velocity='8.25,0'),
                       dict(state='MAIN_MENU'),dict(flags='WCF',velocity='0,-18'),
                       dict(state='PAUSED/pause /OptionsButton',autoPaused=True),
                       *(dict(flags=f) for f in ('G!','H','GFJ','A','S','P','W','V','D'))):
            s = snapshot(doc,a)
            s['state'].update(change)
            self.stop(s,b)
        self.stop(snapshot(doc,a),b,expected_scene='Other')
        s = snapshot(doc,a)
        s['near']['here'] = (25,1.57)
        self.stop(s,b)
        self.stop(None,b)
        self.stop(snapshot(doc,a),(math.nan,b[1]))

    def test_auto_pause_requires_continue(self):
        doc,a,b = demo('gap')
        s = snapshot(doc,a)
        s['state'].update(state='PAUSED/pause lock /NewPauseMenuScreen/Container/Controls/ContinueButton')
        self.stop(s,b)
        s['state']['autoPaused'] = True
        r = self.candidate(s,b)
        self.assertNotIn(':p',r['keys'])

    def test_live_floor_and_moving_threat_veto(self):
        doc,a,_ = demo('flat')
        s = snapshot(doc,a)
        s['near']['floor'] = [1.89]*33
        s['near']['floor'][18] = -1
        self.stop(s,(18,1.55))
        s = snapshot(doc,a)
        s['near']['samples'] = [dict(name='Arrow',risk=1,hp=0,xy='15,8',
                                      size='1,1',vel='0,-9',layer=12)]
        self.stop(s,(18,1.55))


class Physics(unittest.TestCase):
    def test_swept_area_includes_lowest_point(self):
        doc = scene(rect(3,.1,4,1.,hazard=True))
        world = motion.nav.Field.snapshot(doc)
        self.assertTrue(motion._blocked([(1,12),(3.5,2.),(7,11)],world))
        self.assertFalse(motion._blocked([(1,12),(3.5,3.),(7,11)],world))

    def test_dash_accelerates_after_windup(self):
        self.assertLess(motion.dash_distance(.20),1.)
        self.assertAlmostEqual(motion.dash_distance(.36)-motion.dash_distance(.30),2.64,delta=.10)
        self.assertAlmostEqual(motion.dash_distance(.60)-motion.dash_distance(.50),.825)
        self.assertAlmostEqual(motion.kick_distance(.40),5.5,delta=.10)
        self.assertLess(motion.kick_distance(.40,True),.10)

    def test_double_has_a_second_impulse_after_descent(self):
        y = motion.vertical(motion.Arc(double=True))
        self.assertGreater(y[21],y[28])
        self.assertGreater(y[32],y[28])
        self.assertAlmostEqual(max(y),8.9,delta=.1)


@unittest.skipUnless((DATA/'fort02-map.json').is_file(),'Saved map is optional')
class SavedExamples(Checks):
    @classmethod
    def setUpClass(cls):
        cls.doc = motion._read(DATA/'fort02-map.json')

    def test_five_transfers(self):
        cases = [((26.49,75.57),(30.52,83.09),'G','double'),
                 ((30.45,83.09),(20.92,104.92),'G','climb'),
                 ((20.92,104.12),(31.12,109.29),'WCF','kick-double'),
                 ((31.05,109.29),(38.65,129.57),'G','vault'),
                 ((38.65,129.57),(40.70,137.57),'G','double')]
        for a,b,flags,action in cases:
            with self.subTest(a=a):
                r = self.candidate(snapshot(self.doc,a,flags),b)
                self.assertEqual(r['action'],action)
                self.assertLess(math.dist(b,r['end']),.4)
                if action=='climb':
                    self.assertEqual(r['entry'],'double')
                    self.assertEqual(r['kicks'],3)
                if a[1]>128:
                    self.assertTrue(43.<r['takeoff']<47)
                    self.assertRegex(r['keys'],r'392:j 65:- \d+:j \d+:lj')

    def test_paused_wall_allows_for_slide(self):
        s = snapshot(self.doc,(20.92,104.72),'WCF')
        s['state'].update(autoPaused=True,state='PAUSED/pause lock /NewPauseMenuScreen/Container/Controls/ContinueButton')
        r = self.candidate(s,(31.12,109.29))
        self.assertIn('392:rj 65:- 426:rj',r['keys'])

    def test_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = motion.main(['--map',str(DATA/'fort02-map.json'),'--from','30.45','83.09',
                                '--to','20.92','104.92','--target','wall','--hp','10',
                                '--skills','wall','double','dash','--json'])
        self.assertEqual(code,0)
        self.assertEqual(json.loads(out.getvalue())['action'],'climb')


class SavedMeasurements(unittest.TestCase):
    def trace(self,name):
        path = DATA/(name+'.csv')
        if not path.is_file():
            self.skipTest('Saved trace is optional')
        return calibrate.load(path)

    def test_apices_and_kick_outward_displacement(self):
        pred = max(motion.vertical(motion.Arc(double=True)))
        for name in ('fort02-small','fort02-middle','fort02-right','fort02-left'):
            rows = self.trace(name)
            apex = max(row['y'] for row in rows if row['ms']<=960) - rows[0]['y']
            self.assertAlmostEqual(apex,pred,delta=.31,msg=name)
        rows = self.trace('fort02-middle')
        actual = calibrate.interpolate(rows,0,'x',400)-rows[0]['x']
        self.assertAlmostEqual(motion.kick_distance(.40),actual,delta=.21)

    def test_wall_contact_progression(self):
        for name in ('fort02-left','reef-wall2'):
            rows = self.trace(name)
            # Collapsed same-side contacts, excluding the first slide to rest.
            grips = []
            for row in rows:
                if 'WC' not in row['flags'] or abs(row['vy'])>.2 or row['key']!='l':
                    continue
                if not grips or row['ms']-grips[-1]['ms']>240:
                    grips.append(row)
            self.assertGreaterEqual(len(grips),3,name)
            for prev,now in zip(grips,grips[1:]):
                self.assertAlmostEqual(now['y']-prev['y'],motion.KICK_HEIGHT,delta=.15)
                self.assertAlmostEqual(now['ms']-prev['ms'],motion.KICK_PERIOD*1000,delta=60)

    def test_unobstructed_air_dash(self):
        for name in ('reef-wall','reef-wall2','reef-b1','gamorga-wall','gamorga-return'):
            rows = self.trace(name)
            i = next(i for i,v in enumerate(rows) if 'c' in v['key'])
            window = [v for v in rows[i:] if v['ms']-rows[i]['ms']<=480]
            self.assertFalse(any('C' in v['flags'] for v in window))
            self.assertEqual(max(abs(v['vx']) for v in window),44.)
            dx = abs(calibrate.interpolate(rows,i,'x',480)-rows[i]['x'])
            self.assertAlmostEqual(motion.dash_distance(.48),dx,delta=.6,msg=name)

    def test_later_running_and_stationary_dashes(self):
        # The stationary version is a deliberate counterexample. A single
        # displacement constant cannot cover both initial velocity conditions.
        for name in ('fort01-cannon','fort01-cannon2','fort01-cannon4'):
            rows = self.trace(name)
            i = next(i for i,v in enumerate(rows) if 'c' in v['key'])
            dx = abs(calibrate.interpolate(rows,i,'x',480)-rows[i]['x'])
            if abs(rows[i]['vx'])<.1:
                self.assertLess(dx,motion.dash_distance(.48)-.6)
            else:
                self.assertAlmostEqual(dx,motion.dash_distance(.48),delta=.6)

    def test_low_dash_vertical_shape(self):
        for name,at,hold in (('clam-third-landing',318,80),('fort08-shrine',4149,230)):
            rows=self.trace(name)
            i=next(i for i,v in enumerate(rows) if v['ms']>=at)
            self.assertIn('G',rows[i-1]['flags'])
            model=motion.vertical(motion.Arc(hold,dash=True))
            observed=[v for v in rows[i:] if 0<=v['ms']-at<=hold+430]
            self.assertEqual(max(abs(v['vx']) for v in observed),44.)
            for v in observed:
                tick=round((v['ms']-at)/20)
                self.assertAlmostEqual(v['y']-rows[i]['y'],model[tick],delta=.28,msg=(name,v['ms']))

    @unittest.skipUnless((DATA/'fort01-exit-map.json').is_file(),'Saved map is optional')
    def test_later_room_two_kicks_and_gate_stop(self):
        doc = motion._read(DATA/'fort01-exit-map.json')
        grips = [v for v in self.trace('fort01-up') if v['key']=='r' and 'WC' in v['flags'] and abs(v['vy'])<.2]
        start = (grips[0]['x'],grips[0]['y'])
        end = (grips[-1]['x'],grips[-1]['y'])
        s = snapshot(doc,start,'WCF')
        r = motion.recommend(s,321.18,52.,target='wall')
        self.assertEqual(r['action'],'climb')
        self.assertEqual(r['kicks'],2)
        self.assertLess(math.dist(r['end'],end),.1)
        self.assertEqual(motion.recommend(s,321.18,57.76,target='wall')['status'],'stop')

    @unittest.skipUnless((DATA/'fort06-map.json').is_file(),'Saved map is optional')
    def test_shelf_contact_and_landing(self):
        doc = motion._read(DATA/'fort06-map.json')
        rows = self.trace('fort06-cliff')
        contact = next(v for v in rows if 'WC' in v['flags'])
        landed = next(v for v in rows if v['ms']>contact['ms'] and 'G' in v['flags'])
        s = snapshot(doc,(rows[0]['x'],rows[0]['y']))
        r = motion.recommend(s,325.32,21.57)
        self.assertEqual(r['action'],'turn-vault')
        self.assertAlmostEqual(r['contactX'],contact['x'],delta=.05)
        self.assertTrue(r['attachY'][0] <= contact['y'] <= r['attachY'][1])
        self.assertTrue(r['landingX'][0] <= landed['x'] <= r['landingX'][1])
        self.assertAlmostEqual(r['end'][1],rows[-1]['y'],delta=.04)
        at_wall = snapshot(doc,(contact['x'],contact['y']),'WCF')
        self.assertEqual(motion.recommend(at_wall,320.15,21.57)['action'],'kick-turn-double')


if __name__=='__main__':
    unittest.main()
