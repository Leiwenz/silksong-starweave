"""Small original collision-only fixtures. No game art or recorded control requests."""


def rect(l,b,r,t,*,name='deck',hazard=False,oneway=False,layer='Terrain',trigger=False):
    return dict(name=name,bounds=[l,b,r,t],paths=None,hazard=hazard,layer=layer,
                trigger=trigger,oneway=oneway)


def spike(l,b,r,h):
    row=rect(l,b,r,h,name='Spikes',layer='Hazard',hazard=True,trigger=True)
    row['paths']=[[[l,b],[(l+r)/2,h],[r,b]]]
    return row


def demo(name):
    samples={
        'flat':([rect(0,-5,110,0)],(4,1.57),(101,1.57)),
        'steps':([rect(0,-3,24,0),rect(27,-3,34,3),rect(37,-3,43,7),rect(48,-2,58,9),
                  rect(60,-2,68,12),spike(34,-2,37,3.5)],(2,1.57),(65,13.57)),
        'double':([rect(0,-2,8,0),rect(14,-2,22,8),spike(8,-2,14,1)],(2,1.57),(19,9.57)),
        'gap':([rect(0,-3,16,0),rect(30,-3,45,0),spike(17,-2,29,0)],(3,1.57),(35,1.57)),
        'low':([rect(0,-3,10,0),rect(15,-3,25,0),rect(4,7,22,9),spike(10,-3,15,0)],(2,1.57),(19,1.57)),
        'wall':([rect(0,-4,13,0),rect(13,-4,26,10)],(5,1.57),(21,11.57)),
        'tower':([rect(0,-4,13,0),rect(13,-4,26,20)],(5,1.57),(21,21.57)),
        'soar':([rect(0,-1,8,0),rect(9,29,19,30),rect(1,42,8.5,44)],(3,1.57),(14,31.57)),
        'open':([rect(0,-1,8,0),rect(9,29,19,30)],(3,1.57),(14,31.57)),
        'clamp':([rect(0,-2,8,0),rect(9,7,19,8),rect(0,4,8.9,6)],(3,1.57),(14,9.57)),
        'hazard':([rect(0,-2,40,0),spike(14,-.25,17,2)],(2,1.57),(33,1.57)),
        'trap':([rect(0,-2,30,0),rect(11,0,12,24,hazard=True,trigger=True)],(4,1.57),(26,1.57)),
    }
    if name not in samples:raise ValueError('可选示例 '+', '.join(samples))
    rows,start,goal=samples[name]
    return dict(room='Demo_'+name,rows=rows),start,goal


if __name__=='__main__':
    import json
    import sys
    name=sys.argv[1] if len(sys.argv)>1 else 'steps'
    print(json.dumps(demo(name)[0]))
