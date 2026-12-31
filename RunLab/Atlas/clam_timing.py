"""Read-only 33502 Air Clam timing checks. No game, keyboard, or save interaction."""
import argparse
import json
import sys
from platforms import load_unity


def state(fsm,name):
    return next(r for r in fsm['states'] if r['name']==name)


def events(fsm,name):
    return {t['fsmEvent']['name']:t['toState'] for t in state(fsm,name)['transitions']}


def action_params(fsm,where,action):
    # The checked templates use PlayMaker data version 2, with indices into typed arrays.
    assert fsm['dataVersion']==2
    a=state(fsm,where)['actionData']
    starts=a['actionStartIndex']+[len(a['paramName'])]
    types={15:'fsmFloatParams',16:'fsmIntParams',17:'fsmBoolParams',18:'fsmStringParams',23:'stringParams'}
    for i,path in enumerate(a['actionNames']):
        if path.split('.')[-1]!=action or not a['actionEnabled'][i]:continue
        result={}
        for j in range(starts[i],starts[i+1]):
            k=a['paramDataType'][j]
            if k not in types:continue
            value=a[types[k]][a['paramDataPos'][j]]
            if k!=23:
                value=('$'+value['name']) if value.get('useVariable') else value['value']
            if isinstance(value,float):value=round(value,5)
            result[a['paramName'][j]]=value
        yield result


def first(*args):
    return next(action_params(*args))


def clips(bundle,ptr,wanted):
    library=next(f for f in bundle.assets if ptr in f.objects).objects[ptr].read_typetree()
    return {c['name']:round(len(c['frames'])/c['fps'],6) for c in library['clips'] if c['name'] in wanted}


def check():
    folder,unity,rotate,scripts=load_unity()
    env=unity.load(str(folder/'scenes_scenes_scenes'/'bay_island_clam.bundle'))
    f=max(env.assets,key=lambda d:len(d.objects))

    def kind(obj):
        if obj.type.name!='MonoBehaviour':return obj.type.name
        script=f.script_types[obj.serialized_type.script_type_index].local_identifier_in_file
        return scripts.get(script)

    def components(go):
        for ref in go['m_Component']:
            yield f.objects[ref['component']['m_PathID']]

    def comp(go,script):
        return next(obj for obj in components(go) if kind(obj)==script).read_typetree()

    def child(go,name):
        for ref in comp(go,'Transform')['m_Children']:
            t=f.objects[ref['m_PathID']].read_typetree()
            obj=f.objects[t['m_GameObject']['m_PathID']].read_typetree()
            if obj['m_Name']==name:return obj
        raise LookupError(name)

    def xy(go,x=0,y=0):
        point=(x,y,0)
        t=comp(go,'Transform')
        while t:
            point=rotate(point,t)
            parent=t['m_Father']['m_PathID']
            t=f.objects[parent].read_typetree() if parent else None
        return [round(v,3) for v in point[:2]]

    results={}
    for index in (3,4,6):
        label=f'Clam Air ({index})'
        clam=next(o.read_typetree() for o in f.objects.values() if o.type.name=='GameObject' and o.peek_name()==label)
        wind=child(clam,'Updraft Region')
        enter=child(wind,'Enter Region')
        cb=comp(enter,'BoxCollider2D')
        def corner(s):
            return xy(enter,*(cb['m_Offset'][k]+s*cb['m_Size'][k]/2 for k in 'xy'))
        behaviour=comp(clam,'PlayMakerFSM')['fsm']
        control=comp(wind,'PlayMakerFSM')['fsm']
        timing={}
        for key in ('Closed Air','Close Wait','Sing'):
            a=first(behaviour,key,'CheckHeroPerformanceRegion')
            assert not a['IgnoreNeedolinRange'] and not a['ActiveOuter']
            assert a['ActiveInner']=='SING' if key!='Sing' else a['None']=='SING DURATION END'
            timing[key]=[a['MinReactDelay'],a['MaxReactDelay']]
        assert events(behaviour,'Sing')['SING DURATION END']=='Close'
        assert events(behaviour,'Closed Air')['BLOCKED HIT']=='Open'
        assert events(behaviour,'Open')['FINISHED']=='Start Updraft'
        assert events(behaviour,'Start Updraft')['FINISHED']=='Opened'
        assert events(behaviour,'Opened')['FINISHED']=='Close Wait'
        assert events(behaviour,'Close Wait')['SING']=='Sing'
        assert events(behaviour,'Close Wait')['CLOSE']=='Close'
        assert first(behaviour,'Start Updraft','SendEventByName')['sendEvent']=='ACTIVATE QUICK'
        assert first(behaviour,'Close','SendEventByName')['sendEvent']=='DEACTIVATE'
        assert first(control,'Enter','CallMethodProper')['methodName']=='EnterUpdraft'
        assert first(control,'Force Exit','CallMethodProper')['methodName']=='ExitUpdraft'
        assert any(e['fsmEvent']['name']=='DEACTIVATE' and e['toState']=='Force Exit' for e in control['globalTransitions'])
        assert events(control,'Active')['ENTER']=='Enter'
        assert events(control,'Enter')['EXIT']=='Exit'
        buzz=first(behaviour,'Closed Air','IdleBuzzV3')
        head=child(child(clam,'Head Pivot'),'Head')
        animator=comp(head,'tk2dSpriteAnimator')
        library_id=animator['library']['m_PathID']
        speed=next(v['value'] for v in control['variables']['floatVariables'] if v['name']=='Speed')
        results[str(index)]=dict(anchor=xy(clam),windBox=corner(-1)+corner(1),speed=speed,
            roam=[buzz['roamingRangeX'],buzz['roamingRangeY']],timing=timing,
            openWait=first(behaviour,'Close Wait','Wait')['time'],
            activation=first(control,'Activate Quick','Wait')['time'],
            fade=first(control,'Deactivate','Wait')['time'])
    library=unity.load(str(folder/'tk2danimationspatch_assets_areabay.bundle'))
    anim=clips(library,library_id,('Open','Close'))
    env=unity.load(str(folder/'heroloading_assets_all.bundle'))
    f=max(env.assets,key=lambda d:len(d.objects))
    perform=next(o.read_typetree() for o in f.objects.values() if kind(o)=='HeroPerformanceRegion')
    hero=next(o.read_typetree() for o in f.objects.values() if kind(o)=='HeroController')
    hero_obj=f.objects[hero['m_GameObject']['m_PathID']].read_typetree()
    ptr=comp(hero_obj,'tk2dSpriteAnimator')['library']['m_PathID']
    anim.update(clips(unity.load(str(folder/'herodynamic_assets_all.bundle')),ptr,
                      ('Needolin Start','Needolin StartCancelable','Needolin End','Updraft Antic DJ','Umbrella Inflate')))
    settings=unity.load(str(folder/'globalsettings_assets_all.bundle'))
    mult=next(o.read_typetree()['musicianCharmNeedolinRangeMult'] for sf in settings.assets for o in sf.objects.values()
              if o.type.name=='MonoBehaviour' and any(n.m_Name=='musicianCharmNeedolinRangeMult' for n in o.serialized_type.node.m_Children))
    radius=[perform['innerSize'][k]/2 for k in 'xy']
    templates=unity.load(str(folder/'fsmtemplates_assets_shared.bundle'))
    def template(field):
        template_id=f.objects[hero[field]['m_PathID']].read_typetree()['fsmTemplate']['m_PathID']
        return next(t.objects[template_id].read_typetree()['fsm'] for t in templates.assets if template_id in t.objects)
    umbrella=template('fsm_brollyControl')
    harpoon=template('harpoonDashFSM')
    assert first(umbrella,'Updraft Rise','ListenForJump')['isNotPressed']=='END'
    assert first(umbrella,'Float Idle','ListenForJump')['isNotPressed']=='END'
    assert events(umbrella,'Float Idle')['UPDRAFT ENTER']=='Updraft Antic'
    assert events(umbrella,'Updraft Rise')['UPDRAFT EXIT']=='Bounce Out Effect'
    launch=first(harpoon,'Air Needle R','Translate')
    move=first(umbrella,'Updraft Rise','UmbrellaMotionX')
    assert first(harpoon,'Air Needle L','Translate')['x']==-launch['x']
    assert all(r['openWait']==6 and r['activation']==.2 and r['fade']==.2 for r in results.values())
    assert all(r['timing']=={'Closed Air':[.3,.5],'Close Wait':[0.,0.],'Sing':[.4,.6]} for r in results.values())
    lead=anim['Needolin Start']+anim['Needolin StartCancelable']
    return dict(revision=33502,clams=results,animations=anim,baseHalfSize=radius,charmMultiplier=mult,
                heldJumpRequired=True,updraftSpeedX=move['maxSpeed'],needleOffset=[launch['x'],launch['y']],
                nominalLead=round(lead,4),onlyIfInInnerRange=[.5,round(.3+anim['Open'],4)])


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='离线核对三只空中蛤蜊和上升气流的本机资源')
    parser.add_argument('--from',dest='pos',nargs=2,type=float,metavar=('X','Y'))
    parser.add_argument('--charm',action='store_true')
    args=parser.parse_args()
    data=check()
    if args.pos:
        x,y=args.pos
        mult=data['charmMultiplier'] if args.charm else 1.
        rx,ry=[v*mult for v in data['baseHalfSize']]
        for d in data['clams'].values():
            a,b=d['anchor']
            d['marginX']=round(rx-abs(x-a),3)
            d['marginY']=round(ry-abs(y-b),3)
            d['originInRange']=d['marginX']>=0 and d['marginY']>=0
    print(json.dumps(data,indent=2,ensure_ascii=False))


if __name__=='__main__':
    main()
