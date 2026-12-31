"""Tests use synthetic observations and optional pre-existing offline Atlas geometry."""
from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path

from navigator import navigate, length
from field import Field
from samples import demo, rect

ALL={'hasDoubleJump':True,'hasDash':True,'hasWalljump':True,'hasSuperJump':True}
HERE=Path(__file__).resolve().parent


def snapshot(doc,at,frame=1,flags='G',hp=8,silk=3,skills=None,velocity=(0,0)):
    scene=doc['room']
    text=f'{scene} PLAYING {at[0]},{at[1]} hp{hp}/10 silk{silk} geo0 Test ok g>'
    return {'state':{'scene':scene,'xy':','.join(map(str,at)),'flags':flags,'state':text,
                     'velocity':','.join(map(str,velocity)),'id':'fixture','frame':frame,
                     'connected':True,'remaining':0,'current':'','autoPaused':False},
            'room':{'scene':scene,'state':text,'foes':[],'enabledStates':[],
                    'player':dict(skills or {},mode='SteelSoul',maxHealth=10,nailDamage=7)},
            'near':{'scene':scene,'here':list(at),'samples':[],'prompt':False},
            'map':doc}


def atlas_snapshot(name):
    # Convert surveyed slabs into the same shape as Pad's map.json.
    field=Field.atlas(name,normal=True)
    rows=[]
    for l,b,r,t,kind,label in field.objects:
        if kind=='hazard':
            l+=.22;b+=.22;r-=.22;t-=.22
        row=rect(l,b,r,t,name=label,hazard=kind=='hazard',trigger=kind in ('hazard','gate'),
                 oneway=kind=='oneway',layer='Transition Gates' if kind=='gate' else 'Terrain')
        rows.append(row)
    return dict(room=name,rows=rows)


def assert_plan(test,cmd,scene):
    test.assertTrue(cmd.startswith('here='+scene+' check='),cmd)
    tokens=cmd.split()[1:]
    test.assertTrue(1000<=length(tokens)<=6000,cmd)
    for token in tokens:
        if token.startswith('check='):
            values=[float(v) for v in token[6:].split(',')]
            test.assertEqual(len(values),6)
            test.assertLessEqual(values[0],values[1])
            test.assertLessEqual(values[2],values[3])
            test.assertGreater(values[4],0)
            test.assertIn(values[5],(0,1))
        else:
            pieces=token.split(':')
            test.assertIn(len(pieces),(2,3))
            test.assertTrue(0<int(pieces[0])<=6000)
            test.assertRegex(pieces[1],r'^(?:[rlujca-]+|~[-.\d]+(?:,0,c)?|@[-.\d]+,[-.\d]+,v|%[-.\d]+)$')
            if pieces[1].startswith(('~','@')):
                fields=pieces[1][1:].split(',')
                for item in fields[:2]:
                    test.assertRegex(item,r'^-?\d+(?:\.\d+)?$')
            if len(pieces)==3:test.assertRegex(pieces[2],r'^(?:land|control|danger|lock|wall|[xy][<>][-.\d]+)$')


class Decisions(unittest.TestCase):
    def test_acknowledged_endpoints(self):
        # Endpoint acknowledgements test the state machine, not real-game execution.
        for name in ('flat','steps','double','gap','low','wall','tower','soar','hazard'):
            with self.subTest(name=name):
                doc,here,goal=demo(name)
                mem={'other':{'untouched':True}}
                for frame in range(1,24):
                    s=snapshot(doc,here,frame,skills=ALL)
                    before=copy.deepcopy(s)
                    result=navigate(s,mem,*goal)
                    self.assertEqual(s,before)
                    self.assertTrue(mem['other']['untouched'])
                    mem=json.loads(json.dumps(mem,allow_nan=False))
                    if result=='DONE':break
                    assert_plan(self,result,doc['room'])
                    here=mem['pilot_nav']['pending']['end']
                self.assertEqual(result,'DONE',name)

    def test_already_there(self):
        doc,a,b=demo('steps')
        self.assertEqual(navigate(snapshot(doc,b),{},b[0]-.2,b[1]+.3),'DONE')
        self.assertNotEqual(navigate(snapshot(doc,b,flags='F'),{},*b),'DONE')

    def test_unlocks(self):
        doc,a,b=demo('gap')
        s=snapshot(doc,a,skills={'hasDash':False,'hasDoubleJump':True})
        self.assertTrue(navigate(s,{},*b,skills=['double','dash']).startswith('STOP'))
        s['room']['player']['hasDash']=True
        self.assertTrue(navigate(s,{},*b,skills=[]).startswith('STOP'))
        assert_plan(self,navigate(s,{},*b),doc['room'])
        self.assertTrue(navigate(s,{},*b,skills={'dash':False,'double':True}).startswith('STOP'))

    def test_superjump_requires_resources(self):
        doc,a,b=demo('soar')
        self.assertTrue(navigate(snapshot(doc,a,skills={'hasHarpoonDash':True}),{},*b).startswith('STOP'))
        self.assertTrue(navigate(snapshot(doc,a,silk=0,skills=ALL),{},*b).startswith('STOP'))
        self.assertTrue(navigate(snapshot(doc,a,silk=1,skills=ALL),{},*b,silk_reserve=1).startswith('STOP'))
        assert_plan(self,navigate(snapshot(doc,a),{},*b,skills=['soar']),doc['room'])

    def test_native_soar_has_ascent_check(self):
        doc,a,b=demo('soar')
        s=snapshot(doc,(7.335,1.57),skills=ALL)
        cmd=navigate(s,{},*b)
        assert_plan(self,cmd,doc['room'])
        self.assertRegex(cmd,r':%[0-9.]+ check=[^ ]+,0 [0-9]+:rj')
        self.assertNotIn('8500:',cmd)
        unroofed,_,_=demo('open')
        self.assertTrue(navigate(snapshot(unroofed,a,skills=ALL),{},*b).startswith('STOP'))

    def test_manual_pause_and_automatic_pause(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a)
        s['state']['state']+=' /pause /NewPauseMenuScreen/Container/Controls/ContinueButton'
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))
        s['state']['autoPaused']=True
        cmd=navigate(s,{},*b)
        assert_plan(self,cmd,doc['room'])
        self.assertNotIn(':p',cmd)
        s['state']['state']=s['state']['state'].replace('ContinueButton','OptionsButton')
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))
        s['state']['state']=s['state']['state'].replace('OptionsButton','ContinueButton')
        s['state']['state']=s['state']['state'].replace('ContinueButton','QuitButton')
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))

    def test_not_idle_or_unconfirmed_pause(self):
        doc,a,b=demo('flat')
        for changes in (dict(key='p'),dict(key='r'),dict(state='PAUSED hp8/10'),
                        dict(autoPaused=True,state='PAUSED/pause hp8/10')):
            s=snapshot(doc,a)
            s['state'].update(changes)
            self.assertTrue(navigate(s,{},*b).startswith('STOP'))

    def test_stale_and_replan(self):
        doc,a,b=demo('steps')
        for where in ('map','near','room'):
            with self.subTest(source=where):
                s=snapshot(copy.deepcopy(doc),a)
                s[where]['room' if where=='map' else 'scene']='Other'
                self.assertTrue(navigate(s,{},*b).startswith('STOP'))
        s=snapshot(doc,a)
        self.assertTrue(navigate(s,{},*b,expected_scene='Other').startswith('STOP'))
        mem={}
        navigate(s,mem,*b)
        self.assertTrue(navigate(s,mem,*b).startswith('STOP'))
        self.assertEqual(navigate(s,mem,*a),'DONE')

    def test_invalid_inputs(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a)
        for bad in (None,{}, {'state':'text'},dict(s,map={'room':doc['room'],'rows':None})):
            self.assertTrue(navigate(bad,{},*b).startswith('STOP'))
        self.assertTrue(navigate(s,{},float('nan'),0).startswith('STOP'))
        self.assertTrue(navigate(s,{},*b,tolerance=0).startswith('STOP'))
        self.assertTrue(navigate(s,{},*b,max_steps=0).startswith('STOP'))
        doc['room']='Room 500:j'
        self.assertTrue(navigate(snapshot(doc,a),{},*b).startswith('STOP'))

    def test_no_progress_retries_then_stops(self):
        doc,a,b=demo('flat')
        mem={}
        commands=[navigate(snapshot(doc,a,i,skills=ALL),mem,*b,max_retries=4) for i in range(6)]
        self.assertIn(',0,c',commands[0])
        self.assertNotIn(',0,c',commands[1])
        self.assertGreaterEqual(len(set(commands[:4])),3)
        self.assertTrue(commands[4].startswith('STOP'))
        self.assertEqual(commands[5],commands[4])

    def test_jump_retry_is_new_trajectory(self):
        doc,_,b=demo('steps')
        a=(23.335,1.55)
        mem={}
        commands=[navigate(snapshot(doc,a,i,skills=ALL),mem,*b) for i in range(5)]
        self.assertIn('480:rj',commands[0])
        self.assertIn('360:rj 60:r',commands[1])
        self.assertTrue(commands[-1].startswith('STOP'))
        self.assertEqual(len(set(commands[:4])),4)

    def test_wall_retry_repositions(self):
        doc,_,b=demo('wall')
        a=(11.638,1.55)
        mem={}
        cmd=navigate(snapshot(doc,a,1,skills=ALL),mem,*b)
        self.assertIn(':rj',cmd)
        retry=navigate(snapshot(doc,a,2,skills=ALL),mem,*b)
        assert_plan(self,retry,doc['room'])
        self.assertNotEqual(cmd,retry)
        self.assertGreater(mem['pilot_nav']['pending']['end'][0],a[0])

    def test_actual_wall_slide(self):
        doc,_,b=demo('wall')
        s=snapshot(doc,(12.73,7.),flags='WCF',skills=ALL,velocity=(0,-1))
        result=navigate(s,{},*b)
        assert_plan(self,result,doc['room'])
        self.assertIn(',0 390:rj',result)
        s['room']['player']['hasWalljump']=False
        self.assertNotIn(':rj',navigate(s,{},*b))

    def test_live_floor_disagrees(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a)
        floor=[1.9]*33
        floor[19]=-1
        s['near']['floor']=floor
        mem={}
        assert_plan(self,navigate(s,mem,*b),doc['room'])
        self.assertLess(mem['pilot_nav']['pending']['end'][0],7.)
        floor[17]=-1
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))

    def test_ground_air_and_damage(self):
        doc,a,b=demo('flat')
        for flags in ('S','H','V'):
            self.assertTrue(navigate(snapshot(doc,a,flags=flags),{},*b).startswith('STOP'))
        self.assertTrue(navigate(snapshot(doc,a,hp=2),{},*b).startswith('STOP'))
        s=snapshot(doc,(5.,4.),flags='F',velocity=(0,-3))
        assert_plan(self,navigate(s,{},*b),doc['room'])
        mem={}
        for frame in (1,2,3):
            result=navigate(snapshot(doc,(a[0]+frame,a[1]),frame,hp=10-frame),mem,*b)
        self.assertTrue(result.startswith('STOP'))

    def test_enemy_and_prompt(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a)
        s['near']['samples']=[dict(xy='6.8,1.57',size='1,2',vel='0,0',layer=11,risk=1,hp=5,name='Crawler')]
        result=navigate(s,{},*b)
        assert_plan(self,result,doc['room'])
        self.assertIn(':a',result)
        self.assertTrue(navigate(s,{},*b,combat=False).startswith('STOP'))
        s['near']['prompt']=True
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))

    def test_enemy_before_flat_crossing(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a,skills=ALL)
        s['room']['foes']=[dict(live=True,hp=8,xy='15,1.55',name='Crawler')]
        mem={}
        cmd=navigate(s,mem,*b)
        assert_plan(self,cmd,doc['room'])
        self.assertLess(mem['pilot_nav']['pending']['end'][0],13)
        self.assertNotIn(',0,c',cmd)

    def test_guarded_join(self):
        doc,a,b=demo('low')
        cmd=navigate(snapshot(doc,a),{},*b)
        self.assertGreaterEqual(cmd.count('check='),2)
        self.assertIn(':~',cmd)
        self.assertIn(':rj',cmd)

    def test_hazard_stop(self):
        doc,a,b=demo('trap')
        self.assertTrue(navigate(snapshot(doc,a,skills=ALL),{},*b).startswith('STOP'))

    def test_new_spikes_veto_old_flat_geometry(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a,skills=ALL)
        s['near']['samples']=[dict(xy='8,6',size='2,32',name='Spike Collider',layer=17,hp=0,risk=1)]
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))

    def test_no_attack_at_chime(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a,skills=ALL)
        s['near']['samples']=[dict(xy='6,2',name='Crawler',hp=5,risk=1,layer=11),
                              dict(xy='4,2',name='chime B',hp=0,risk=0,layer=19)]
        self.assertTrue(navigate(s,{},*b).startswith('STOP'))

    def test_response_to_incoming_projectile(self):
        doc,a,b=demo('flat')
        s=snapshot(doc,a,skills=ALL)
        s['near']['samples']=[dict(xy='6.7,1.6',size='.5,.5',name='arrow',layer=12,hp=0,risk=1,vel='-9,0')]
        mem={}
        cmd=navigate(s,mem,*b)
        assert_plan(self,cmd,doc['room'])
        self.assertEqual(mem['pilot_nav']['phase'],'evade')
        self.assertLess(mem['pilot_nav']['pending']['end'][0],a[0])

    def test_retry_hop_is_bounded(self):
        doc,a,b=demo('flat')
        m={}
        for frame in range(4):
            cmd=navigate(snapshot(doc,a,frame,skills=ALL),m,*b)
        self.assertIn('100:rj',cmd)
        self.assertNotIn('@',cmd)
        self.assertLessEqual(abs(m['pilot_nav']['pending']['end'][0]-a[0]),3.)


@unittest.skipUnless((HERE.parent/'clearance'/'Tut_01.json').is_file(),'Local survey not present')
class LocalSurvey(unittest.TestCase):
    def test_tutorial(self):
        doc=atlas_snapshot('Tut_01')
        mem={}
        for i,at in enumerate([(48,4.55),(23.665,4.55),(21.4,7.55),(15.66,7.55),(.4,11.55)]):
            cmd=navigate(snapshot(doc,at,i),mem,.4,11.55)
            if i==4:
                self.assertEqual(cmd,'DONE')
            else:
                assert_plan(self,cmd,doc['room'])
                self.assertNotIn(':lc',cmd)
                self.assertNotIn(':%',cmd)

    def test_clam_from_saved_ledge(self):
        doc=atlas_snapshot('Bay_Island_Clam')
        actual=snapshot(doc,(281.52,147.84),1,skills=ALL)
        cmd=navigate(actual,{},275.58,177.36)
        assert_plan(self,cmd,doc['room'])
        y=float(re.search(r':%(\d+\.\d+)',cmd)[1])
        self.assertLess(abs(y-175.27),1.5)
        self.assertIn(':lj',cmd)


if __name__=='__main__':
    unittest.main()
