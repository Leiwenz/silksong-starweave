"""Collision and offline audit invariants. No client or live observables."""
from __future__ import annotations

from collections import Counter
import json
import math
import unittest

if __package__:
    from . import region_check as audit
    from .samples import demo,rect
else:
    import region_check as audit
    from samples import demo,rect


nav = audit.nav
reach = audit.reach


def room(*objects):
    return dict(room='SupportLab',rows=list(objects))


class Footing(unittest.TestCase):
    def test_thin_overlap_uses_same_clearance_as_sweep(self):
        for height in (.006,.007,.008,.009,.010):
            doc=room(rect(0,-2,30,0),rect(10,-1,18,height))
            w=nav.Field.snapshot(doc)
            for p in w.platforms:
                for x in (p.left,p.right,(p.left+p.right)/2):
                    self.assertFalse(audit.supported(w,x,p),(height,x,p.span()))
            if height>.006:
                self.assertFalse(any(p.z==0 and p.left<13<p.right for p in w.platforms))

    def test_unconfirmed_air_near_edge(self):
        doc=room(rect(0,-1,5,0))
        for pos in ((5.04,1.56),(5.16,1.56),(2.1,2.15)):
            w=nav.Field.snapshot(doc)
            self.assertIsNotNone(w.snap(*pos))
            self.assertIsNone(w.stance(*pos))
            s=audit.sample(doc,pos,(),1,0)
            self.assertTrue(nav.navigate(s,{},*pos).startswith('STOP'))
            self.assertTrue(reach.plan(s,dict(to=pos)).startswith('STOP'))
            self.assertTrue(reach.plan(s,dict(to=(1.2,1.56))).startswith('STOP'))

    def test_reject_unreachable_goal_even_when_close(self):
        doc=room(rect(0,-1,5,0))
        s=audit.sample(doc,(4.54,1.553),(),1,0)
        for goal in ((5.04,1.56),(4.54,2.11)):
            self.assertTrue(reach.plan(s,dict(to=goal)).startswith('STOP'))
            self.assertTrue(nav.navigate(s,{},*goal).startswith('STOP'))
            direct=nav.plan(nav.Field.snapshot(doc),(4.54,1.553),goal)
            self.assertEqual(direct['status'],'unresolved')
            self.assertEqual(direct['segments'],[])

    def test_missed_ground_ray(self):
        doc,a,b=demo('flat')
        for value in (-1,None,12.25,math.nan):
            s=audit.sample(doc,a,(),1,0)
            s['near']['floor']=[1.89]*33
            s['near']['floor'][16]=value
            self.assertTrue(nav.navigate(s,{},*b).startswith('STOP'))
            self.assertTrue(reach.plan(s,dict(to=b)).startswith('STOP'))
            self.assertEqual(reach.motion.recommend(s,*b)['status'],'stop')

    def test_gate_margin(self):
        doc=room(rect(0,-2,14,0),rect(-1,0,0,4,trigger=True,layer='Transition Gates'))
        w=nav.Field.snapshot(doc)
        p=w.platforms[0]
        self.assertEqual(audit.supported(w,p.left-.18,p),'off')
        s=audit.sample(doc,(9,1.56),(),1,0)
        memory={}
        cmd=nav.navigate(s,memory,p.left,p.y)
        self.assertTrue(cmd.startswith('here=SupportLab check='),cmd)
        end=memory['pilot_nav']['pending']['end']
        self.assertGreaterEqual(p.margin(end[0]),.1799)
        self.assertFalse(audit.supported(w,end[0]-.18,p))

    def test_flattener_preserves_non_floor_obstacles(self):
        w=nav.Field('Example')
        w.add((0,-3,30,0))
        w.add((8,5,20,7),'solid',False,'sloped roof')
        w.add((23,0,26,5),'hazard')
        w.add((28,0,29,5),'gate',False,'right1')
        w.forbid.append([6,2,8,9])
        w.no_soar.append([5,3,7,8])
        w.finish()
        duplicate=nav.Field.snapshot(audit.geometry(w))
        self.assertEqual([p.span() for p in duplicate.platforms],[p.span() for p in w.platforms])
        self.assertIsNone(duplicate.snap(14,8.55))
        self.assertIn((6.,2.,8.,9.),duplicate.forbid)
        self.assertIn((5.,3.,7.,8.),duplicate.no_soar)
        self.assertTrue(nav.hits([(3,4.),(14,4.)],duplicate.objects))

    def test_no_underwater_shortcut(self):
        raw=room(rect(0,-3,28,0))
        w=nav.Field.snapshot(raw)
        dry=nav.Field.snapshot(audit.geometry(w,[(9.,18.,1.55)]))
        self.assertIsNotNone(w.stance(11,1.55))
        self.assertIsNone(dry.stance(11,1.55))
        self.assertIsNotNone(dry.stance(6,1.55))

    def test_distinguish_rejected_walk_reasons(self):
        for item,kind in ((rect(4,0,5,30,trigger=True,hazard=True),'伤害区'),
                          (rect(4,0,5,30,trigger=True,layer='Transition Gates'),'转场区'),
                          (rect(4,0,5,30),'实体')):
            doc=room(rect(0,-3,10,0),item)
            self.assertIn(kind,nav.blocked_reason(nav.Field.snapshot(doc),(2,1.55),(8,1.55)))
            self.assertIn(kind,nav.navigate(audit.sample(doc,(2,1.55),(),1,0),{},8,1.55))
        w=nav.Field.snapshot(room(rect(0,-3,10,0)))
        self.assertIn('台沿',nav.blocked_reason(w,(2,1.55),(10,1.55)))
        self.assertIn('高度',nav.blocked_reason(w,(2,1.55),(8,2.1)))

    def test_running_jump_never_stops_on_first_footfall(self):
        for side in (1,-1):
            deck=rect(0,-2,47,0) if side==1 else rect(-47,-2,0,0)
            high=rect(53,-2,80,3) if side==1 else rect(-80,-2,-53,3)
            doc=room(deck,high)
            w=nav.Field.snapshot(doc)
            m={}
            s=audit.sample(doc,(45.693*side,1.553),(),1,0)
            cmd=nav.navigate(s,m,74*side,4.553)
            words=cmd.split()
            self.assertRegex(cmd,r'320:[lr]:x[<>][-.\d]+ check=[^ ]+,1 720:[lr]j')
            bounds=tuple(map(float,words[3][6:].split(',')))
            self.assertGreaterEqual(bounds[1]-bounds[0],nav.DX)
            ys=nav.landing('jump',36,3)
            landing=w.stance(74*side,4.553)
            stop=m['pilot_nav']['pending']['end'][0]
            self.assertGreater(landing.margin(stop),.5)
            for x in (bounds[0],sum(bounds[:2])/2,bounds[1]):
                trace=[(x+side*i*nav.DX,v) for i,v in enumerate(ys)]
                self.assertGreater(landing.margin(trace[-1][0]),0)
                self.assertFalse(nav.hits(trace+[(stop,3)],w.objects))
            self.assertTrue(words[-1].startswith('check='))
            doc['rows'].append(rect(49,-2,51,14,trigger=True,hazard=True)
                               if side==1 else rect(-51,-2,-49,14,trigger=True,hazard=True))
            self.assertTrue(nav.navigate(s,{},74*side,4.553).startswith('STOP'))

    def test_interior_dash_only_after_unlock(self):
        doc=room(rect(3.087,-1,6.929,0),rect(13,-1,31,3.081))
        a=(5.294,1.553)
        goal=(22,4.634)
        s=audit.sample(doc,a,(),1,0)
        self.assertNotIn(':rc',nav.navigate(s,{},*goal))
        s=audit.sample(doc,a,('dash',),2,0)
        action=nav.navigate(s,{},*goal)
        self.assertIn('392:rj 395:rc',action)
        self.assertIn(':-:control check=',action)

    def test_recheck_mantle_from_observed_position(self):
        doc=room(rect(0,-2,2,0),rect(6.118,-2,8,6.922))
        s=audit.sample(doc,(1.515,1.553),(),1,0)
        command=nav.navigate(s,{},7,8.475)
        self.assertIn('695:rj:lock',command)
        self.assertNotIn(':~1.715',command)


class Replay(unittest.TestCase):
    def test_unstable_anchors_are_not_replaced(self):
        doc=room(rect(0,-1,5,0),rect(9,-2,10,4))
        w=nav.Field.snapshot(doc)
        for a,b,code in [((5.04,1.55),(1.6,1.55),'start'),
                         ((1.6,1.55),(5.04,1.55),'goal'),
                         ((1.6,1.55),(8,5.55),'goal')]:
            self.assertEqual(audit.trace(w,doc,a,b,(),.6,0.),(code,0,None))

    def test_continuous_replay_with_two_offsets(self):
        doc,a,b=demo('steps')
        world=nav.Field.snapshot(doc)
        visit=audit.Visit('test','test',doc['room'],(a,(29.5,4.55),b),(audit.FULL,audit.FULL))
        outcomes=audit.simulate(visit,world,doc)
        self.assertEqual([code for code,n in outcomes],['ok','ok'])
        metrics=Counter()
        row=audit._record(visit,outcomes,metrics)
        self.assertEqual(metrics['complete'],1)
        self.assertEqual(metrics['longestChain'],sum(row[3]))

    def test_separate_sections_do_not_imply_continuity(self):
        metrics=Counter()
        visit=audit.Visit('test','test','example',(),())
        row=audit._record(visit,[('ok',4),('water',0),('ok',2),('ok',1)],metrics)
        self.assertEqual(metrics['complete'],0)
        self.assertEqual(metrics['longestChain'],4)
        self.assertEqual(row[3],[4,'water',2,1])

    @unittest.skipUnless(audit.REPORT.is_file(),'No precomputed regional report')
    def test_report_counts(self):
        data=json.loads(audit.REPORT.read_text(encoding='utf-8'))
        terrain=data['geometry']
        self.assertEqual(terrain['rooms']+terrain['invalidName'],terrain['registered'])
        self.assertEqual(terrain['poses'],terrain['platforms']*3)
        self.assertEqual(terrain['air']+terrain['hit'],0)
        self.assertTrue(data['policy']['noLiveExecution'])
        for group,stats in data['groups'].items():
            rows=[r for r in data['records'] if r[0]==group]
            legs=[x for row in rows for x in row[3]]
            self.assertEqual(len(rows),stats['visits'])
            self.assertEqual(len(legs),stats['legs'])
            self.assertEqual(sum(type(x) is int for x in legs),stats.get('ok',0))
            self.assertEqual(sum(bool(r[3]) and all(type(x) is int for x in r[3]) for r in rows),stats['complete'])
            for key,count in Counter(x for x in legs if type(x) is str).items():
                self.assertEqual(count,stats[key])

    @unittest.skipUnless(audit.REPORT.is_file() and (audit.ATLAS/'rooms.json').is_file()
                         and (audit.LAB/'Routes'/'Guide'/'bells.json').is_file(),
                         'Local route tables not installed')
    def test_report_matches_current_references(self):
        data=json.loads(audit.REPORT.read_text(encoding='utf-8'))
        self.assertEqual(data['routeSHA256'],audit.fingerprint(audit.routes()))


if __name__=='__main__':
    unittest.main()
