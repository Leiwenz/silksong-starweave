"""Synthetic snapshots only. No controller, session, game or filesystem output."""
from pathlib import Path
import copy
import json
import re
import sys
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'Atlas'/'Pilot'))
sys.path.insert(0,str(BASE))
import hunts as H

def snap(scene='Weave_03',pos=(169.,12.),frame=1,missing=None,hp=8,foes=None):
    if missing is None:missing={'Bone Roller':2}
    entries=[]
    for key,rem in missing.items():
        obj=H._ENTRIES[key]
        entries.append(dict(name=key,label=obj['label'],have=obj['want']-rem,want=obj['want']))
    x,y=pos
    status=f'{scene} PLAYING {x},{y} hp{hp}/9 silk12 geo330 Hunter ok g>'
    gates=[dict(name=g['name'],xy=f"{g['x']},{g['y']}",gate=g['entry'],to=g['target'],door=g['door'],closed=g['inactive']) for g in H._ROOMS[scene]['gates']]
    return dict(state=dict(scene=scene,state=status,xy=f'{x},{y}',velocity='0,0',flags='G',connected=True,current='',remaining=0,frame=frame),
                room=dict(scene=scene,player=dict(respawnScene='Elsewhere',hasNeedolin=True,nailDamage=12),state=status,
                          gates=gates,foes=[dict(name=n,xy=f'{a},{b}',hp=v,live=True) for n,a,b,v in (foes or [])]),
                map=dict(room=scene,rows=[dict(name='flat',layer='Terrain',trigger=False,bounds=[x-200,y-2.6,x+200,y-1.553])]),
                near=dict(scene=scene,here=f'{x},{y}',prompt=False,floor=[1.87]*33,samples=[],active=[]),
                progress={},switches=dict(scene=scene,rows=[]),fsms='',shapes='',journal=dict(all=258,complete=258-len(entries),entries=entries))

def mob(frame=1,remaining=2,xy=(170.7,11.8)):
    return snap(frame=frame,missing={'Bone Roller':remaining},foes=[('Bone Roller (4)(Clone)',*xy,13)])

def bench(frame=2):
    s=snap('Library_10',(101.08,5.55),frame,{'Lightbearer':5})
    s['near']['prompt']=True
    s['fsms']='101.08,4.67 World/RestBench|Rest Bench|Idle'
    return s

def seated(frame=3):
    s=bench(frame)
    s['state'].update(state='Library_10 PLAYING 101.08,5.55 hp9/9 silk12 geo330 Hunter lock air>',flags='')
    s['room']['player']['respawnScene']='Library_10'
    s['progress']['respawnMarkerName']='RestBench (1)'
    return s

class Hunts(unittest.TestCase):
    def command(self,s,m,fragment=None):
        old=copy.deepcopy(s)
        cmd=H.plan(s,m)
        self.assertEqual(s,old)
        self.assertEqual(m,json.loads(json.dumps(m)))
        self.assertTrue(cmd.startswith('here='+s['state']['scene']+' check='),cmd)
        self.assertGreaterEqual(sum(int(t) for t in re.findall(r'(?:^|\s)(\d+):',cmd)),1000)
        self.assertLessEqual(sum(int(t) for t in re.findall(r'(?:^|\s)(\d+):',cmd)),8000)
        for word in cmd.split():
            if word.startswith('here='):self.assertEqual(word,'here='+s['state']['scene']);continue
            if word.startswith('check='):
                self.assertRegex(word,r'^check=-?[\d.]+(?:,-?[\d.]+){5}$');continue
            self.assertRegex(word,r'^\d+:(?:-|[lrudjacbsnfvzx]+|[*][lrudjcas]*|![a-z]*|[%][.\d]*|[~@][-.,\drcalv]+)(?::[\w=<>.-]+)?$')
        if fragment:self.assertIn(fragment,cmd)
        return cmd

    def stop(self,s,m,reason=None):
        cmd=H.plan(s,m)
        self.assertTrue(cmd.startswith('STOP '),cmd)
        if reason:self.assertIn(reason,cmd)
        return cmd

    def test_observation_request(self):
        words=H.OBSERVE.split()
        self.assertTrue({'room','scan','map','near','journal','switches'}<=set(words))
        self.assertEqual(sum(w.startswith('read=') for w in words),1)
        self.assertIn('respawnMarkerName',H.OBSERVE)

    def test_auto_latches_one_target_and_finishes_only_by_log(self):
        m={}
        self.command(mob(),m,':*')
        self.assertEqual(m['hunt']['goals'],['Bone Roller'])
        self.command(mob(2,1),m,':*')
        self.assertEqual(H.plan(snap(frame=3,missing={}),m),'DONE')
        self.assertEqual(m['hunt']['confirmed'],['Bone Roller'])

    def test_target_keys(self):
        for a in ('Bone Roller','卷球幼兽',4,'4'):
            self.command(mob(),{'target':a},':*')
        self.command(mob(),{'route':1},':*')
        self.command(mob(),{'area':'阿特拉织巢'},':*')
        self.stop(mob(),{'target':'不存在的怪'})
        self.stop(mob(),{'area':'Bay_','target':4})

    def test_no_silent_done_after_missing_observations(self):
        self.stop({}, {})
        for j in ({},None,{'all':0,'complete':0,'entries':[]},{'all':258,'complete':156,'entries':[]},{'all':1,'complete':1,'entries':[]}):
            s=mob();s['journal']=j
            self.stop(s,{'target':4})
        self.stop(snap(missing={}),{})
        self.assertEqual(H.plan(snap(missing={}),{'target':4}),'DONE')
        s=mob();s['journal']['entries'][0]['want']+=1
        self.stop(s,{'target':4},'目标数')

    def test_duplicates_stale_or_backward_journal(self):
        s=mob();s['journal']['entries']*=2
        self.stop(s,{'target':4},'重复')
        m={}
        self.command(mob(),m)
        self.stop(mob(),m,'新')
        self.stop(mob(2,3),m,'倒退')

    def test_auto_prefers_actual_target_and_distinguishes_variants(self):
        left={'Catcher':12,'Catcher Long':1,'Catcher Fly':4}
        s=snap('Bay_Island_Test',(390,10),missing=left,foes=[('Bay Fisher Tall (1)',392,10,35),('Bay Fisher Fly (3)',410,10,60)])
        m={'area':'Bay'}
        self.command(s,m,':*')
        self.assertEqual(m['hunt']['focus'],'Catcher')
        s['room']['foes'][0]['live']=False
        s['room']['foes'][1]['xy']='391.7,10'
        m={'area':'Bay'}
        self.command(s,m)
        self.assertEqual(m['hunt']['focus'],'Catcher Fly')
        s['room']['foes'][1].update(name='Unknown Variant',journalRecord={'name':'Catcher Long'})
        m={}
        self.command(s,m)
        self.assertEqual(m['hunt']['focus'],'Catcher Long')

    def test_multitarget_does_not_finish_partial_list(self):
        m={'targets':['硬骨长者','硬骨跳跃者']}
        s=snap('Bone_East_24',(88,26),missing={'Bone Hopper':1,'Bone Hopper Giant':2},
               foes=[('Bone Hopper Simple',89,26,20),('Bone Hopper Giant',91,26,55)])
        self.command(s,m)
        self.assertEqual(m['hunt']['focus'],'Bone Hopper')
        s['state']['frame']=2;s['journal']['entries'].pop(0);s['journal']['complete']+=1
        self.command(s,m)
        self.assertEqual(m['hunt']['focus'],'Bone Hopper Giant')
        self.assertEqual(H.plan(snap('Bone_East_24',frame=3,missing={}),m),'DONE')

    def test_missing_foes_is_not_completion(self):
        s=snap(pos=(282.8,27))
        for bad in [dict(name='Bone Roller',xy='283,27',hp=50,live=False),dict(name='Bone Roller',xy='283,27',hp=0,live=True)]:
            s['room']['foes']=[bad]
            self.stop(s,{'target':4,'auto_refresh':False},'禁用')

    def test_navigation_is_per_snapshot_not_implicit_completion(self):
        s=mob(xy=(190,12))
        with patch.object(H,'_navigate',return_value='DONE'):
            self.stop(s,{'target':4},'未到目标')
        with patch.object(H,'_navigate',return_value='STOP no platform'):
            self.stop(s,{'target':4},'no platform')
        with patch.object(H,'_navigate',return_value='1250:~180'):
            self.command(s,{'target':4},'1250:~180')
        for text in ['9999:r','1050:p','1050:x','1050:f','1050:r menu','here=Weave_07 check=0,1,2,3,3,1 1300:r']:
            with patch.object(H,'_navigate',return_value=text):
                self.stop(s,{'target':4})

    def test_native_navigator_on_synthetic_platform(self):
        try:from navigator import navigate
        except ImportError:self.skipTest('Pilot 尚未接入')
        self.command(mob(xy=(190,12)),{'target':4},'~')

    def test_cross_gate_then_return_and_recheck(self):
        m={'target':4}
        s=snap(pos=(282.8,27))
        self.command(s,m,'740:r:scene')
        self.command(snap('Weave_07',(1,107),2),m,'740:l:scene')
        self.command(mob(frame=3),m,':*')
        self.assertEqual(m['hunt']['rounds'],1)

    def test_do_not_cross_wrong_or_closed_exit(self):
        for extra in [{'closed':True},{'door':True},{'to':'Other'},{'gate':'left9'},{'xy':'26,25'}]:
            s=snap(pos=(282.8,27));s['room']['gates'][0].update(extra)
            self.stop(s,{'target':4})
        m={'target':4};self.command(snap(pos=(282.8,27)),m)
        self.stop(snap('Weave_02',frame=2),m,'转场')

    def test_failed_cross_and_no_progress_budget(self):
        m={'target':4}
        for frame in [1,2]:self.command(snap(pos=(282.8,27),frame=frame),m)
        self.stop(snap(pos=(282.8,27),frame=3),m,'未成功切换')
        m={'target':4,'max_attacks':2}
        self.command(mob(),m);self.command(mob(2),m)
        self.stop(mob(3),m,'无进展')

    def _start_bench(self):
        m={'target':'执灯者'}
        self.command(snap('Library_04',(66,12),1,{'Lightbearer':5}),m,'740:r:scene')
        return m

    def test_free_bench_verified_return(self):
        m=self._start_bench()
        self.command(bench(),m,'205:- 65:u 2400:-')
        self.command(seated(),m,'105:j')
        s=snap('Library_10',(1,4),4,{'Lightbearer':5})
        self.command(s,m,'740:l:scene')
        s=snap('Library_04',(10,17),5,{'Lightbearer':5},foes=[('Lightbearer',11.4,17,41)])
        self.command(s,m,':*')

    def test_no_payment_or_unverified_prompt(self):
        self.assertFalse(H._bench_list('Bellway_08'))
        self.assertFalse(H._bench_list('Bay_Island_Test'))
        for missing in ['prompt','object','paid','nearby']:
            m=self._start_bench();s=bench()
            if missing=='prompt':s['near']['prompt']=False
            if missing=='object':s['fsms']=''
            if missing=='paid':s['fsms']+='\n100.60,4.80 Bell Toll Machine|Donate|Idle'
            if missing=='nearby':s['near']['samples']=[dict(risk=2,xy='101.50,6.10')]
            self.stop(s,m)
        m=self._start_bench();self.command(bench(),m)
        s=bench(3);self.stop(s,m,'未确认已坐下')
        m=self._start_bench();self.command(bench(),m)
        s=seated();s['progress']['respawnMarkerName']='Death Respawn'
        self.command(s,m,'1050:-');s['state']['frame']=4
        self.stop(s,m,'未确认已坐下')

    def test_puzzle_menu_risk_and_cap(self):
        for flags in ['H','GS']:
            s=mob();s['state']['flags']=flags;self.stop(s,{})
        for text in ['PAUSED','PLAYING/pause','PLAYING dead','PLAYING trans','PLAYING hazard']:
            s=mob();s['state']['state']+=' '+text;self.stop(s,{})
        s=mob();s['state']['state']+=' PAUSED _UIManager/NewPauseMenuScreen/Container/Controls/ContinueButton';s['state']['autoPaused']=True
        self.command(s,{})
        s=mob();s['state']['connected']=False;self.stop(s,{})
        s=mob();s['state']['remaining']=4;self.stop(s,{})
        s=mob();s['near']['scene']='Other';self.stop(s,{})
        s=mob();s['map']['room']='Other';self.stop(s,{})
        s=mob();s['near']['here']='220,12';self.stop(s,{})
        s=mob();s['near']['prompt']=True;self.stop(s,{})
        s=mob();s['state']['hp']=2;self.stop(s,{})
        s=mob();s['fsms']='168.90,11.50 chime A|hit|Idle';self.stop(s,{})
        s=mob();s['switches']['rows']=[{'done':False,'count':1}];self.stop(s,{})
        s=mob();s['map']['rows'].append(dict(layer='Hazard',hazard=True,bounds=[168,9,172,12]));self.stop(s,{})
        s=mob();s['near']['samples']=[dict(name='incoming',hp=1,risk=6,xy='169.2,12')];self.stop(s,{})

    def test_specials_and_lures(self):
        for name,rm in [('Maggots','Bay_04'),('Sand Centipede','Coral_35'),('Pirate Hookshot','Bay_Fort_03'),('Pirate Boss','Bay_Treasure_Island'),('Jelly Giant','Bay_Cave_06')]:
            self.stop(snap(rm,missing={name:1}),{'target':name},'专门流程')
        s=snap('Coral_36',(34,5),missing={'Coral Judge Child':4})
        self.command(s,{'target':37},':n')
        s['room']['player']['hasNeedolin']=False
        self.stop(s,{'target':37})
        s=snap('Shadow_13',(39,21),missing={'Dustroach Pollywog':12})
        self.command(s,{'target':27},':*')
        self.stop(snap('Shadow_13',(8,21),missing={'Dustroach Pollywog':12}),{'target':27})

    def test_no_travel_into_abyss_or_one_shot_fight(self):
        self.stop(snap('Abyss_05',missing={'Abyss Crawler':1},foes=[('Abyss Crawler',170,12,20)]),{'target':94},'高风险')
        self.stop(snap('Room_CrowCourt_02',missing={'Crowman Juror':3}),{'target':23})
        self.stop(snap('Bay_Island_Test',missing={'Catcher':1}),{'target':'Catcher'},'长椅')

    def test_all_initial_journal_entries_have_an_explicit_branch(self):
        attempted=special=blocked=0
        for k,e in H._ENTRIES.items():
            with self.subTest(key=k):
                room=e['primary']
                p=e['rooms'][room][0]
                s=snap(room,(p['x']-1.2,p['y']),missing={k:1},foes=[(p['object'],p['x'],p['y'],25)])
                if not H._eligible(k):
                    self.stop(s,dict(target=k),'专门流程')
                    special+=1
                elif H._NO_ENTRY.search(room):
                    self.stop(s,dict(target=k),'高风险')
                    blocked+=1
                else:
                    self.command(s,dict(target=k))
                    attempted+=1
                self.assertEqual(H.plan(snap(room,missing={}),dict(target=k)),'DONE')
        self.assertEqual((attempted,special,blocked),(72,24,2))

    def test_multitarget_clears_live_room_before_reset(self):
        m={'targets':['钩隐士','叉隐士','翼隐士']}
        s=snap('Bay_Island_Test',(390,10),missing={'Catcher':4,'Catcher Long':2,'Catcher Fly':6},foes=[('Bay Fisher Tall',392,10,20)])
        self.command(s,m,':*')
        self.assertEqual(m['hunt']['focus'],'Catcher')
        s['room']['foes']=[dict(name='Bay Fisher Long',xy='392,10',hp=50,live=True)]
        s['state']['frame']=2
        self.command(s,m,':*')
        self.assertEqual(m['hunt']['focus'],'Catcher Long')
        self.assertEqual(len(m['hunt']['goals']),3)

    def test_island_rechecks_previously_observed_ground_without_boat_input(self):
        m={'target':'钩隐士'}
        s=snap('Bay_Island_Test',(390,10),missing={'Catcher':4},foes=[('Bay Fisher Tall',392,10,20)])
        self.command(s,m)
        s=snap('Bay_Island_Test',(422,10),2,{'Catcher':3})
        with patch.object(H,'_navigate',return_value='2500:~390'):
            self.command(s,m,'2500:~390')
        self.assertEqual(m['hunt']['phase'],'patrol')
        self.assertEqual(m['hunt']['backtrack'],[390.,10.])
        self.stop(snap('Bay_Island_Test',(390,10),3,{'Catcher':3}),m)

    def test_explicit_abilities_propagated_without_mutating_snapshot(self):
        for has,desired in ((None,True),(False,False)):
            s=mob(xy=(190,12))
            if has is not None:s['room']['player']['hasSuperJump']=has
            s['progress']['hasSuperJump']=True
            with patch.object(H,'_navigate',return_value='1400:~178') as nav:
                self.command(s,{'target':4})
                self.assertIs(nav.call_args.args[0]['room']['player']['hasSuperJump'],desired)

    def test_damage_lock_and_air_recovery(self):
        m={'target':4}
        self.command(mob(),m)
        s=mob(2);s['state']['hp']=7;self.command(s,m)
        s=mob(3);s['state']['hp']=6;self.stop(s,m,'连续两段受伤')
        m={'target':4}
        for n in (1,2,3):
            s=mob(n);s['state']['flags']='F'
            if n<3:self.command(s,m,'1300:-:control')
            else:self.stop(s,m,'持续未落地')

    def test_previous_safety_and_wrong_view(self):
        for stop in ('safety','manual menu','input timeout','wrong room'):
            s=mob();s['last']='p99 '+stop+' Weave_03';self.stop(s,{},'安全保护')
        s=mob();s['state']['state']='Weave_03 OPTIONS 169,12 hp9/9 lock air<'
        self.stop(s,{},'有效游戏画面')
        s=mob();s['switches']['scene']='Other';self.stop(s,{},'开关观测')

    def test_chime_guard_applies_while_navigating(self):
        s=mob(xy=(191,12));s['switches']['rows']=[dict(done=False,next=1)]
        with patch.object(H,'_navigate') as route:
            self.stop(s,{},'敲钟')
            route.assert_not_called()

if __name__=='__main__':unittest.main()
