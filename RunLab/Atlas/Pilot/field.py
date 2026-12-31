"""Offline collision model for SilkPad Geometry snapshots and local Atlas data."""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

BASE = Path(__file__).resolve().parent
FOOT = 1.553
HEAD = .526
HEIGHT = FOOT + HEAD
HALF = .25
SKIN = .035
PAD = HALF + SKIN
FOOT_SKIN = .006
STEER_PAD = .18
HAZARD_PAD = .22
LEVELS = {'Terrain', 'Soft Terrain', 'Hero Only'}
NAME = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.-]*$')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def coords(items, n=4):
    if not isinstance(items, (tuple, list)) or len(items) != n:
        raise ValueError(f'需要 {n} 个数值坐标')
    values = tuple(round(float(a), 4) for a in items)
    if not all(math.isfinite(a) and abs(a) < 100000 for a in values):
        raise ValueError('坐标必须是有限数值')
    return values


def box(values):
    l,b,r,t=coords(values)
    if r < l or t < b:
        raise ValueError('矩形边界顺序错误')
    return l,b,r,t


def sliced_path(path, open_line=False):
    """Conservative slabs. Rectilinear chunks keep their exact edges."""
    pts=[coords(p,2) for p in path]
    if len(pts)<2:return
    line=len(pts)==2 or (open_line and pts[0]!=pts[-1])
    pairs=list(zip(pts,pts[1:]))
    if not line and pts[0]!=pts[-1]:pairs.append((pts[-1],pts[0]))
    split={x for x,_ in pts}
    for (x,y),(u,v) in pairs:
        if math.isclose(x,u):
            if line:yield (x-.01,min(y,v),x+.01,max(y,v)),False
        elif y!=v:
            n=min(4096,math.ceil(abs(u-x)/.2))
            split.update(x+(u-x)*i/n for i in range(1,n))
    xx=sorted(split)
    for left,right in zip(xx,xx[1:]):
        mid=(left+right)/2
        cuts=[]
        for (x,y),(u,v) in pairs:
            if not min(x,u)<mid<max(x,u):continue
            k=(v-y)/(u-x)
            ya,yb=y+(left-x)*k,y+(right-x)*k
            cuts.append(((ya+yb)/2,min(ya,yb),max(ya,yb)))
        cuts.sort()
        if line:
            for _,a,b in cuts:yield (left,a-.02,right,b),b-a<=.02
        else:
            for low,high in zip(cuts[::2],cuts[1::2]):
                yield (left,low[1],right,high[2]),high[2]-high[1]<.01


def terrain_slabs(data):
    """Pair lower and upper surfaces in each x interval. Respect holes."""
    events=defaultdict(list)
    for name,value in [('ceilings',1),('floors',-1)]:
        for l,r,y in data[name]:
            events[l].append((y,value))
            events[r].append((y,-value))
    active=Counter()
    prev=None
    for x,updates in sorted(events.items()):
        if prev is not None:
            depth=0
            for y,delta in sorted(active.items()):
                if depth==0 and delta>0:base=y
                if depth>0 and depth+delta==0:yield prev,base,x,y
                depth=max(0,depth+delta)
        for y,delta in updates:
            active[y]+=delta
            if not active[y]:del active[y]
        prev=x


@dataclass(frozen=True)
class Platform:
    left: float
    right: float
    z: float

    @property
    def y(self):return self.z+FOOT
    def limit(self,x):return min(self.right,max(self.left,x))
    def inset(self,x,margin=STEER_PAD):
        """Keep the steering error on this platform, never across a gap."""
        if self.right-self.left<2*margin-.0001:return None
        return min(self.right-margin,max(self.left+margin,x))
    def margin(self,x):return min(self.right-x,x-self.left)
    def pose(self,x):return [round(x,3),round(self.y,3)]
    def span(self):return [round(self.left,3),round(self.right,3),round(self.y,3)]


def merge(parts):
    joined=[]
    for a,b in sorted(parts):
        if b<=a:continue
        if joined and joined[-1][1]+.006>=a:joined[-1][1]=max(b,joined[-1][1])
        else:joined.append([a,b])
    return joined


def cut(parts,a,b):
    out=[]
    for l,r in parts:
        if b<=l or r<=a:out.append((l,r))
        else:
            if l<a:out.append((l,a))
            if r>b:out.append((b,r))
    return out


class Field:
    def __init__(self,name):
        if not isinstance(name,str) or not NAME.fullmatch(name):
            raise ValueError('房间名不能安全地表示为 here= 参数')
        self.name=name
        self.objects=[]
        self.cells=defaultdict(list)
        self.tops=defaultdict(list)
        self.notes=[]
        self.forbid=[]
        self.no_mantle=[]
        self.no_soar=[]
        self.gates=[]
        self.dynamic=[]
        self.platforms=[]
        self.counts=Counter()

    def add(self,rect,kind='solid',top=True,label=''):
        l,b,r,t=box(rect)
        if kind=='hazard':
            l-=HAZARD_PAD
            r+=HAZARD_PAD
            b-=HAZARD_PAD
            t+=HAZARD_PAD
        if kind=='oneway':b=t-.01
        if r-l<.001:l-=.01;r+=.01
        if t-b<.001:b-=.01
        if kind in ('solid','oneway') and top:self.tops[round(t,3)].append((l,r))
        entry=(l,b,r,t,kind,label)
        idx=len(self.objects)
        self.objects.append(entry)
        for slot in range(math.floor(l/5),math.floor(r/5)+1):self.cells[slot].append(idx)
        self.counts[kind]+=1

    def window(self,l,b,r,t):
        seen=set()
        for slot in range(math.floor(l/5),math.floor(r/5)+1):
            for idx in self.cells[slot]:
                if idx in seen:continue
                seen.add(idx)
                obj=self.objects[idx]
                if obj[0]<r and obj[1]<t and obj[2]>l and obj[3]>b:yield obj

    def finish(self):
        for y,parts in sorted(self.tops.items()):
            for l,r in merge(parts):
                if r-l<2*PAD+.08:continue
                spans=[(l+PAD,r-PAD)]
                # Use the same lower bound as the swept hero in arcs.hits.
                # Otherwise a 0.007–0.009 seam becomes a false walkable floor.
                for a,b,c,d,kind,_ in self.window(l,y+FOOT_SKIN,r,y+HEIGHT+SKIN):
                    if kind=='oneway':continue
                    spans=cut(spans,a-PAD,c+PAD)
                    if not spans:break
                for a,c in spans:
                    if c-a>=.08:self.platforms.append(Platform(a,c,y))
        return self

    def snap(self,x,y,max_dx=.6,max_dy=.8):
        choices=[]
        for p in self.platforms:
            dx=abs(p.limit(x)-x)
            if dx<=max_dx and abs(y-p.y)<=max_dy:
                choices.append((math.hypot(dx, p.y-y),p))
        return min(choices,key=lambda pair:pair[0])[1] if choices else None

    def stance(self,x,y):
        """Confirm support under an observed centre. snap() also serves fuzzy searches."""
        p=self.snap(x,y,max_dx=.02,max_dy=.35)
        if not p:return None
        if not any(l<=x<=r for l,r in self.tops.get(round(p.z,3),())):return None
        extent=HALF+.009
        if any(k!='oneway' for _,_,_,_,k,_ in self.window(
                x-extent,p.z+FOOT_SKIN,x+extent,p.z+HEIGHT+.018)):
            return None
        return p

    def roof(self,p,x):
        """A static floor and a tested roof are both required. Never infer open-sky ascent."""
        if p.margin(x)<.02:return None
        visible=list(self.window(x-.4,p.z+.02,x+.4,p.z+350))
        up=min((b for l,b,r,t,k,_ in visible if k=='solid' and l<x<r and b>p.z+HEIGHT),default=None)
        if up is None:return None
        for px in (x-.32,x+.32):
            if not any(l<px<r and abs(up-b)<.04 and k=='solid' for l,b,r,t,k,_ in visible):return None
        if any(l<x+PAD and r>x-PAD and b<up-.015 and t>p.z+.02 for l,b,r,t,k,_ in visible):return None
        if any(l<x+PAD and r>x-PAD and b<=up+.1 and t>p.z for l,b,r,t in self.no_soar):return None
        return up

    @classmethod
    def snapshot(cls,doc):
        """Read only an already-exported map. No connection to the running game."""
        if not isinstance(doc,dict) or not isinstance(doc.get('rows'),list):
            raise ValueError('地图需要 room 和 rows')
        out=cls(doc.get('room'))
        for row in doc['rows']:
            layer=row.get('layer','')
            name=row.get('name','')
            lower=name.lower()
            trigger=row.get('trigger',False)
            hazard=row.get('hazard',False) or layer in ('Hazard','Spikes')
            if lower.startswith('no super jump') or 'nosuperjump' in lower:
                out.no_soar.append(box(row['bounds']))
            if any(s in lower for s in ('non slider','nonslider','no_clamber','noclamber')):
                out.forbid.append(box(row['bounds']))
            if 'no_clamber' in lower or 'noclamber' in lower:out.no_mantle.append(box(row['bounds']))
            gate=layer=='Transition Gates' or (layer=='Hero Detector' and re.match(r'^(left|right|top|bot)\d+',lower))
            if hazard:
                kind='hazard'
                if layer in ('Enemies','Enemy Attack','Projectiles'):out.dynamic.append(name)
            elif gate:
                kind='gate'
                out.gates.append((name,box(row['bounds'])))
            elif not trigger and layer in LEVELS:kind='oneway' if row.get('oneway') else 'solid'
            else:continue
            bounds=box(row['bounds'])
            paths=row.get('paths')
            if paths:
                for path in paths:
                    if len(path)<2:continue
                    for slab,level in sliced_path(path,'edge' in lower):
                        out.add(slab,kind,level,name)
            else:
                # A flattened survey slab can block the hero without offering
                # a flat top. This flag can only remove a possible support.
                out.add(bounds,kind,row.get('surface') is not False,name)
        if out.dynamic:out.notes.append('当前地图包含可移动伤害物。其位置按快照冻结，移动后需重新判定。')
        return out.finish()

    @classmethod
    def atlas(cls,name,normal=False,*,catalog=None):
        if not NAME.fullmatch(name):raise ValueError('场景名格式错误')
        root=BASE.parent
        rooms=read_json(root/'rooms.json') if catalog is None else catalog
        key={s.casefold():s for s in rooms}.get(name.casefold())
        if not key:raise ValueError('本地 Atlas 未找到该房间')
        data=read_json(root/'terrain'/(key+'.json'))
        p=root/'clearance'/(key+'.json')
        extra=read_json(p) if p.is_file() else {}
        out=cls(key)
        for slab in terrain_slabs(data):out.add(slab)
        for obj in data['obstacles']:
            if not obj['active'] and not (normal and obj['id'] in extra.get('normalObjects',[])):continue
            for rect in extra.get('curves',{}).get(str(obj['id']),[obj['bounds']]):
                out.add(rect,'solid',obj['shape']=='box',obj['name'])
            if 'non slider' in obj['name'].lower():out.forbid.append(obj['bounds'])
        if extra:
            for rect in extra['spikes']+(extra.get('normalSpikes',[]) if normal else []):out.add(rect,'hazard')
            out.forbid.extend(extra.get('noCling',[])+extra.get('noMantle',[]))
            out.no_mantle.extend(extra.get('noMantle',[]))
            out.no_soar.extend(extra.get('noSoar',[]))
        else:
            out.notes.append('Atlas 缺少尖刺轮廓，按伤害点周围一格估算。未覆盖的移动物需单独核对。')
            for m in data['markers']:
                if m['kind']=='damage' and m['active'] and m.get('hazardType')==2:
                    x,y=m['x'],m['y']
                    out.add((x-1,y-1,x+1,y+1),'hazard')
        for g in rooms[key]['gates']:
            if g.get('active') and not g['door'] and g.get('box'):
                out.add(g['box'],'gate',False,g['name'])
                out.gates.append((g['name'],g['box']))
        out.notes.append('Atlas 是资源初值，未计入动态敌人及机关变化。实际快照优先。')
        return out.finish()
