"""Run with python -B -m unittest -v test_platforms.py. No input or runtime dependencies."""
import unittest
import platforms as p


def scene(boxes,spikes=(),**details):
    objects=[dict(id=i,name='platform',shape='box',bounds=b,layer=8,active=True) for i,b in enumerate(boxes)]
    terrain=dict(floors=[],ceilings=[],obstacles=objects,markers=[])
    return p.Geometry(terrain,dict(spikes=list(spikes),**details),dict(gates=[]))


def crossing(x,y,skills=(),**details):
    g=scene([[-5,-2,0,0],[x,-2,x+4,y]],**details)
    a,b=g.ledges[:2]
    return p.edge(a,b,g,skills,False)


class MotionTests(unittest.TestCase):
    def test_jump_steps(self):
        ys=p.motion('jump')
        self.assertAlmostEqual(ys[9],9*(18.6-60*.02)*.02)
        self.assertAlmostEqual(max(ys),5.484)
        self.assertLess(max(p.motion('jump',14)),max(ys))
        self.assertGreater(max(p.motion('double')),10.)

    def test_ordinary_and_mantle(self):
        self.assertEqual(crossing(0,5)['action'],'jump')
        self.assertEqual(crossing(0,7)['action'],'mantle')
        self.assertIsNone(crossing(0,7,noMantle=[[-.7,0,.5,8]]))
        self.assertIsNone(crossing(0,9))

    def test_wall(self):
        self.assertEqual(crossing(0,9,('wall',))['action'],'wall')
        self.assertIsNone(crossing(0,9,('wall',),noCling=[[-1.,0.,1.,9.]]))

    def test_double_and_dash(self):
        self.assertIsNone(crossing(6,8))
        self.assertEqual(crossing(6,8,('double',))['action'],'double')
        self.assertIsNone(crossing(7.6,0))
        self.assertEqual(crossing(7.6,0,('dash',))['action'],'dash')

    def test_hazards_and_sweep(self):
        self.assertIsNone(crossing(4,2,p.ABILITIES,spikes=[[1,-2,1.1,30]]))
        self.assertFalse(p.clear_path([(0,0),(.56,0)],[(.27,.1,.29,1.)]))
        self.assertFalse(p.clear_path([(0,0),(.1,.35)],[(0,2.3,2,3)]))

    def test_insufficient_headroom(self):
        g=scene([[-3,-1,3,0],[-1,1.95,1,5]])
        self.assertIsNone(g.snap((0,p.FOOT),.1,.1))

    def test_require_roof_and_budget(self):
        g=scene([[-4,-1,0,0],[1,18,5,20]])
        self.assertIsNone(g.column(-1,p.FOOT)['roof'])
        self.assertIsNone(p.soar_move(g.ledges[0],g.ledges[1],g))
        h=scene([[-4,-1,0,0],[1,18,5,20],[-5,38,0,40]])
        self.assertFalse(p.solve(h,(-1,p.FOOT),(2,20+p.FOOT),('soar',),0)['reachedSupport'])
        self.assertTrue(p.solve(h,(-1,p.FOOT),(2,20+p.FOOT),('soar',),1)['reachedSupport'])
        h.no_soar=[(-5,12,0,13)]
        self.assertFalse(p.solve(h,(-1,p.FOOT),(2,20+p.FOOT),('soar',),1)['reachedSupport'])

    def test_ledge_gaps(self):
        g=scene([[-4,-1,4,0]],spikes=[[-.01,0,.01,1]])
        self.assertEqual(len(g.ledges),2)
        self.assertLess(g.ledges[0].right,-p.HALF)
        self.assertGreater(g.ledges[1].left,p.HALF)

    def test_no_dead_reckoning(self):
        g=scene([[0,-1,5,0]])
        self.assertEqual(p.solve(g,(0,22),(3,p.FOOT))['status'],'unresolved')


@unittest.skipUnless((p.BASE/'clearance'/'Tut_01.json').exists(),'local room survey unavailable')
class SurveyTests(unittest.TestCase):
    def test_tutorial(self):
        for name,start,gate in [('Tut_01',(48,4.55),'left3'),('Tut_01',(1,32.55),'right2'),
                                ('Tut_01',(79,88.55),'left1'),('Tut_02',(149,11.55),'right1'),
                                ('Tut_01b',(59,35.55),'left1')]:
            with self.subTest(room=name,gate=gate):
                _,g=p.load_room(name,normal_world=True)
                route=p.solve(g,start,p.gate_target(g,gate))
                self.assertEqual(route['status'],'candidate')
                self.assertTrue(all(s['action'] in ('walk','jump','drop','mantle') for s in route['steps']))

    def test_vine_closed(self):
        _,g=p.load_room('Tut_02')
        route=p.solve(g,(149,11.55),p.gate_target(g,'right1'))
        self.assertEqual(route['status'],'partial')
        self.assertEqual(route['stop']['name'],'One Way VineWall')

    def test_short_jump_under_low_roof(self):
        _,g=p.load_room('Tut_01b')
        route=p.solve(g,(59,35.55),(146,40.55))
        self.assertEqual(route['status'],'candidate')
        self.assertTrue(any(s.get('jumpHoldMs') for s in route['steps']))

    def test_clam(self):
        _,g=p.load_room('Bay_Island_Clam')
        self.assertIsNone(g.column(292.65,7.67)['roof'])
        self.assertIn('尖刺',g.column(290,7)['blocked'])
        self.assertAlmostEqual(g.column(281.42,147.827)['roof'],181.88)
        route=p.solve(g,(290,7),(290,184),p.ABILITIES,1)
        self.assertEqual(route['status'],'partial')
        self.assertFalse(route['reachedSupport'])
        self.assertEqual(route['stop']['name'],'上升气流')
        p.clam_segments(route,g,p.ABILITIES,1)
        self.assertTrue(route['gap'])
        upper=route['separateUpperSegment']
        self.assertEqual(upper['status'],'candidate')
        self.assertEqual(upper['end'],[290.,184.433])
        self.assertTrue(any(x['action']=='soar-double' for x in upper['steps']))
        self.assertEqual(sum(x.get('silk',0) for x in upper['steps']),1)


if __name__=='__main__':
    unittest.main()
