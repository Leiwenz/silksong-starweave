"""Synthetic collision trials plus optional local Atlas and previously saved CSV checks."""
import math
import contextlib
import io
import json
from unittest.mock import patch
import unittest
from pathlib import Path

from arcs import candidates, dash_displacement, hits, profile
from calibrate import calibrate
from field import Field, FOOT, sliced_path
from pilot import SKILLS, check_line, door_goal, main, plan, room_skills, snapshot_pos
from samples import demo, rect, spike

HERE=Path(__file__).resolve().parent
ATLAS=HERE.parent
PROOF=ATLAS.parent/'proof'/'live'


def run_demo(name,skills=(),silk=0):
    doc,start,goal=demo(name)
    return plan(Field.snapshot(doc),start,goal,skills,silk)


def actions(result):
    return [s['action'] for s in result['segments']]


class Boundaries(unittest.TestCase):
    def test_concave(self):
        shape=[[0,0],[16,0],[16,7],[8,7],[8,3],[0,3]]
        shapes=[rect(0,0,16,7)]
        shapes[0]['paths']=[shape]
        field=Field.snapshot(dict(room='Demo',rows=shapes))
        self.assertIsNotNone(field.snap(2,3+FOOT))
        self.assertIsNone(field.snap(2,7+FOOT))
        self.assertIsNotNone(field.snap(12,7+FOOT))
        self.assertEqual(list(sliced_path(shape)),list(sliced_path(shape[::-1])))

    def test_thin_hazard(self):
        self.assertTrue(hits([(0,0),(.88,0)],[(.41,.5,.42,1,'hazard','spike')]))
        self.assertFalse(hits([(0,0),(.88,0)],[(.41,3,.42,4,'solid','roof')]))

    def test_one_way(self):
        one=[(0,2.99,6,3,'oneway','step')]
        self.assertFalse(hits([(3,1),(3,3.1)],one))
        self.assertTrue(hits([(3,3.5),(3,1)],one))
        self.assertFalse(hits([(3,3.5),(3,3)],one))

    def test_hazard_cut(self):
        d,a,b=demo('hazard')
        w=Field.snapshot(d)
        self.assertEqual(len(w.platforms),2)
        self.assertLess(w.platforms[0].right,14)
        self.assertGreater(w.platforms[1].left,17)
        self.assertIn('jump',actions(plan(w,a,b)))

    def test_head_clearance(self):
        field=Field.snapshot(dict(room='short',rows=[rect(0,-1,8,0),rect(0,2,8,3)]))
        self.assertIsNone(field.snap(2,FOOT))
        self.assertEqual(run_demo('clamp',SKILLS,2)['status'],'partial')

    def test_unreachable(self):
        r=run_demo('trap',SKILLS,9)
        self.assertEqual(r['status'],'partial')
        self.assertEqual(r['segments'],[])

    def test_input_validation(self):
        with self.assertRaises(ValueError):Field.snapshot(dict(room='Demo 200:j',rows=[]))
        with self.assertRaises(ValueError):Field.snapshot(dict(room='A',rows=[rect(5,5,1,2)]))
        with self.assertRaises(ValueError):Field.snapshot(dict(room='A',rows=[rect(0,0,math.nan,2)]))

    def test_skills(self):
        doc=dict(scene='Demo',player=dict(hasDash=True,hasDoubleJump=False,hasWalljump=True))
        self.assertEqual(set(room_skills(doc,'Demo',['soar'])),{'dash','wall','soar'})
        with self.assertRaises(ValueError):room_skills(doc,'Other',[])
        with self.assertRaises(ValueError):room_skills(doc,'Demo',['double'])

    def test_grammar(self):
        for line in ('here=Demo 45001:j','here=Demo 10:lr','here=Demo 120:r:foo',
                     'here=Demo 100:~_','here=Other 50:j','here=Demo 10:p','here=Demo menu',
                     'here=Demo 3000:~23,,c:danger','here=Demo 3000:~23,',
                     'here=Demo 3000:~23,0,','here=Demo 3000:~23,NaN,c'):
            with self.assertRaises(ValueError):check_line(line,'Demo')
        self.assertEqual(check_line('here=Demo 250:rj 60:r 320:rc 700:~34.2:land','Demo'),1330)
        self.assertEqual(check_line('here=Demo 3000:~-23.5,0,c:danger','Demo'),3000)


class Routes(unittest.TestCase):
    def test_offline_map_interface(self):
        doc,start,goal=demo('steps')
        args=['pilot.py','--map','-','--from',*map(str,start),'--to',*map(str,goal),
              '--skills','double','dash','--first','2','--json']
        text=io.StringIO()
        with patch('sys.argv',args),patch('sys.stdin',io.StringIO(json.dumps(doc))),contextlib.redirect_stdout(text):
            self.assertEqual(main(),0)
        data=json.loads(text.getvalue())
        self.assertEqual(len(data['segments']),2)
        self.assertGreater(data['totalSegments'],2)
        self.assertEqual(data['end'],data['segments'][-1]['end'])
        self.assertEqual(data['reviewAt'],[2])

    def test_wide_map_chunks(self):
        world=Field.snapshot(dict(room='Long',rows=[rect(0,0,1000,1)]))
        r=plan(world,(4,2.57),(890,2.57),('dash',))
        self.assertEqual(r['status'],'candidate')
        self.assertLess(max(s['timeoutMs'] for s in r['segments']),45000)
        self.assertEqual(r['end'][0],890.)

    def test_early_landing_advisory(self):
        r=run_demo('steps')
        for s in r['segments']:
            if s['action']=='jump':
                self.assertEqual(len(s['offsetTolerance']),2)
                self.assertTrue(all(0<=n<=.35 for n in s['offsetTolerance']))

    def test_flat(self):
        r=run_demo('flat',['dash'])
        self.assertEqual(actions(r),['sprint','walk'])
        self.assertIn(',0,c:danger',r['segments'][0]['keys'])
        self.assertIn('~101 ',r['segments'][1]['keys'])
        self.assertNotIn('sprint',actions(run_demo('flat')))

    def test_staircase(self):
        r=run_demo('steps')
        self.assertEqual(r['status'],'candidate')
        self.assertEqual(actions(r).count('jump'),4)
        for s in r['segments']:
            self.assertEqual(check_line(s['keys'],r['room']),s['timeoutMs'])
            if s['action']=='jump':self.assertIn(':-:control',s['keys'])

    def test_low_roof(self):
        r=run_demo('low')
        self.assertEqual(r['status'],'candidate')
        self.assertNotIn('480:rj',r['segments'][1]['keys'])

    def test_double_and_dash(self):
        self.assertEqual(run_demo('double')['status'],'partial')
        self.assertIn('double',actions(run_demo('double',['double'])))
        self.assertEqual(run_demo('gap',['double'])['status'],'partial')
        route=run_demo('gap',['double','dash'])
        self.assertIn('double-dash',actions(route))
        self.assertIn(':rc',route['segments'][1]['keys'])

    def test_inverted_direction(self):
        d,a,b=demo('gap')
        route=plan(Field.snapshot(d),b,a,['double','dash'])
        self.assertEqual(route['status'],'candidate')
        self.assertIn(':lc',next(s['keys'] for s in route['segments'] if s['action']=='double-dash'))

    def test_wall(self):
        self.assertEqual(run_demo('wall')['status'],'partial')
        self.assertIn('wall',actions(run_demo('wall',['wall'])))
        tower=run_demo('tower',['wall'])
        self.assertIn('wall',actions(tower))
        self.assertGreaterEqual(tower['segments'][1]['keys'].count('rj'),3)
        d,a,b=demo('wall')
        d['rows'][1]['name']='Terrain NonSlider'
        self.assertEqual(plan(Field.snapshot(d),a,b,['wall'])['status'],'partial')

    def test_soar(self):
        self.assertEqual(run_demo('open',['soar'],1)['status'],'partial')
        self.assertEqual(run_demo('soar',['soar'],0)['status'],'partial')
        self.assertEqual(run_demo('soar',[],2)['status'],'partial')
        r=run_demo('soar',['soar'],1)
        self.assertEqual(r['silkUsed'],1)
        self.assertIn(':%',r['segments'][1]['keys'])
        self.assertIn('120:rj',r['segments'][1]['keys'])
        doc,start,goal=demo('soar')
        doc['rows'].append(rect(0,15,9,16,hazard=True,trigger=True))
        self.assertNotEqual(plan(Field.snapshot(doc),start,goal,['soar'],1)['status'],'candidate')

    def test_replan_at_goal(self):
        d,a,b=demo('flat')
        r=plan(Field.snapshot(d),b,b)
        self.assertEqual(r['status'],'candidate')
        self.assertFalse(r['segments'])


@unittest.skipUnless((ATLAS/'clearance'/'Tut_01.json').is_file(),'Local Atlas files not present')
class LocalFixtures(unittest.TestCase):
    def test_first_rooms(self):
        for key,start,gate in [('Tut_01',(48,4.55),'left3'),('Tut_01',(1,32.55),'right2'),
                               ('Tut_01',(79,88.55),'left1'),('Tut_01b',(59,35.55),'left1'),
                               ('Tut_02',(149,11.55),'right1')]:
            with self.subTest(room=key,gate=gate):
                w=Field.atlas(key,True)
                r=plan(w,start,door_goal(w,gate))
                self.assertEqual(r['status'],'candidate')
                self.assertTrue(set(actions(r))<={'walk','jump','drop','mantle'})

    def test_clam_upper(self):
        w=Field.atlas('Bay_Island_Clam')
        r=plan(w,(281.52,147.84),(275.58,177.36),SKILLS,1)
        self.assertEqual(r['status'],'candidate')
        soar=next(s for s in r['segments'] if s['action']=='soar')
        self.assertLess(abs(soar['soarCancelAt']-175.27),1.5)
        self.assertLess(math.dist(soar['end'],(275.58,177.36)),1.)
        self.assertIn(':lj',soar['keys'])
        self.assertIsNone(w.roof(w.snap(292.65,7.67),292.65))


@unittest.skipUnless((PROOF/'soar-upper.csv').is_file(),'Saved traces not present')
class RecordedFixtures(unittest.TestCase):
    def test_curve_fit(self):
        files=[PROOF/(n+'.csv') for n in ('clam-to-109','clam-to-133','clam-third-landing','gamorga-first-shaft','soar-upper','tavern-soar')]
        if not all(p.is_file() for p in files):self.skipTest('Incomplete saved traces')
        stats=calibrate(files)
        self.assertEqual(stats['dashPeak']['median'],44.)
        self.assertEqual(stats['soarVelocity']['median'],33.)
        self.assertLess(abs(stats['dashDistance480ms']['median']-dash_displacement(.48)),.65)
        self.assertLess(abs(stats['cancelExtraRise200ms']['median']-5.8),.4)
        self.assertEqual(snapshot_pos(PROOF/'soar-upper.csv'),(275.58,177.36))


if __name__=='__main__':unittest.main()
