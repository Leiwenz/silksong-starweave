"""One offline, guarded platform transfer. No client, input delivery or implicit file reads."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import navigator as nav
else:
    import navigator as nav

DT = nav.DT
SPEED = nav.SPEED
CONTACT = nav.HALF + .015
KICK_HEIGHT = 5.30
KICK_PERIOD = .485
# Measured heights at dash onset and after the fading upward impulse.
# Only for a jump from the floor with the horizontal direction already held.
LOW_DASH = {80:(1.15,1.80), 230:(3.88,4.62)}


@dataclass(frozen=True)
class Arc:
    hold: int = 392
    double: bool = False
    dash: bool = False
    coast: bool = False
    turn: int = 0

    @property
    def second(self):
        return 456 if self.hold==420 else 426

    @property
    def name(self):
        if self.turn:
            return 'turn-double'
        if self.dash:
            return 'double-dash' if self.double else 'dash'
        return 'double' if self.double else 'jump'

    @property
    def release(self):
        return self.hold + (65 + self.second if self.double else 0)

    @property
    def finish(self):
        return self.release + (395 if self.dash else 0)

    def words(self, side, delay):
        """The jump edge is never shortened by an x condition."""
        if self.turn:
            away = 'l' if side=='r' else 'r'
            return [f'{self.turn}:{away}j',f'{self.hold-self.turn}:j','65:-',
                    f'{delay-self.hold-65}:j',f'{self.release-delay}:{side}j']
        blocks = [(self.hold, 'j')]
        if self.double:
            blocks.extend(((65, ''), (self.second, 'j')))
        if self.dash:
            blocks.append((395, 'c'))
        result = []
        for ms, key in blocks:
            if self.coast and not key:
                result.append(f'{ms}:-')
                continue
            stationary = min(ms, delay)
            if stationary:
                result.append(f"{stationary}:{key or '-'}")
            if ms > stationary:
                result.append(f'{ms-stationary}:{side}{key}')
            delay -= stationary
        return result


def _fall(t):
    return 30 * t*t if t < .5 else 7.5 + (t-.5)*30


@lru_cache(64)
def vertical(arc):
    """Nominal transform heights above takeoff sampled every 20 ms."""
    first = nav.profile('jump', round(arc.hold/20))
    if not arc.double and not arc.dash:
        return first
    ys = []
    for i in range(len(first)):
        t = i * DT
        y = first[i]
        if arc.double and arc.hold==420 and t>.42:
            # Longer input sampled on two different Fort 12 ledges. The
            # second impulse and apex both occur later than in the 392 ms arc.
            y = 5.45 - _fall(min(.145,max(0.,t-.455)))
            if t>.60:
                y += 19.26 * min(.079,t-.60)
                dt = min(.311,max(0.,t-.679))
                y += (18.66-30*dt)*dt - _fall(max(0.,t-.99))
        elif arc.double and t > .4:
            # During the second press there is still about 0.11 s of descent.
            # The second impulse is visible around .57 s, not at the key edge.
            y = 5.39 - _fall(min(.16, max(0., t-.41)))
            if t > .57:
                y += 19.26 * min(.074, t-.57)
                dt = min(.276, max(0., t-.644))
                y += (18.66 - 30*dt)*dt - _fall(max(0., t-.92))
        if arc.dash and arc.hold in LOW_DASH:
            start=arc.hold/1000
            at,top=LOW_DASH[arc.hold]
            if t<=start:
                y=min(at,y)
            else:
                decay=(1-.85**min(12,(t-start)/DT))/(1-.85**12)
                y=at+(top-at)*decay-_fall(max(0.,t-start-.49))
        elif arc.dash:
            start = .88 if arc.double else .40
            if t > start:
                y = ys[round(start/DT)] + .18*min(1., (t-start)/.20)
                y -= _fall(max(0., t-start-.50))
        ys.append(y)
    return tuple(ys)


def dash_distance(t):
    """Native airborne dash from running speed, with direction held after release."""
    knots = ((0., 0.), (.05, .30), (.10, .49), (.20, .68), (.25, .74),
             (.40, 7.15), (.44, 8.68), (.48, 9.70), (.50, 10.06))
    if t <= 0:
        return 0.
    for (a,x),(b,y) in zip(knots, knots[1:]):
        if t <= b:
            return x+(y-x)*(t-a)/(b-a)
    return knots[-1][1] + SPEED*(t-.50)


def kick_distance(t, back=False):
    """Holding into a wall hands steering back earlier than kicking away."""
    duration = .10 if back else .18
    s = min(t, duration)
    return (25.56 - 27.92*s)*s + (-1 if back else 1)*SPEED*(t-s)


@dataclass(frozen=True)
class Face:
    side: int                 # direction pressed to cling (+1 right, -1 left)
    edge: float
    low: float
    high: float

    @property
    def x(self):
        return self.edge - self.side*CONTACT

    def allows(self, field, y):
        if not self.low+.65 < y < self.high+.48:
            return False
        return not any(l-.04 <= self.edge <= r+.04 and b < y+.55 and t > y-nav.FOOT
                       for l,b,r,t in field.forbid)


def faces(field, x, y, tolerance=.48):
    """Only continuous, aligned solid faces. Do not infer walls from deck ends."""
    spans = {}
    for l,b,r,t,kind,_ in field.window(x-1, y-46, x+1, y+46):
        if kind != 'solid':
            continue
        for side,edge in ((1,l),(-1,r)):
            if abs(x - (edge-side*CONTACT)) <= tolerance:
                spans.setdefault((side,edge), []).append((b,t))
    # Unity's adjacent terrain pieces can differ by a few thousandths in x.
    # Use the outer edge, never merging across a vertical gap or a real step.
    aligned = {}
    last = {}
    for side,edge in sorted(spans,key=lambda p:p[0]*p[1]):
        if side not in last or abs(edge-last[side])>.004:
            last[side] = edge
        aligned.setdefault((side,last[side]),[]).extend(spans[side,edge])
    choices = []
    for (side,edge), intervals in aligned.items():
        low = high = None
        for b,t in sorted(intervals):
            if low is None or b > high+.01:
                if low is not None and high-low > 1.75:
                    choices.append(Face(side,edge,low,high))
                low, high = b, t
            else:
                high = max(high, t)
        if high-low > 1.75:
            choices.append(Face(side,edge,low,high))
    return sorted(choices, key=lambda q: abs(q.x-x))


@dataclass(frozen=True)
class Trial:
    dx: float = 0.            # takeoff offset
    timing: float = 0.        # offset of directional input in seconds
    height: float = 0.        # uncertainty at apex / wall contact
    dash: float = 0.          # offset at end of dash


TRIALS = (Trial(), *(Trial(a*.18, b*.020, .28*c, -.60*b)
                      for a in (-1,1) for b in (-1,1) for c in (-1,1)))


@dataclass
class Flight:
    points: list
    at: float
    landing_x: float

    @property
    def y(self):
        return self.points[-1][1]


def _air(x, y, origin, target, dest_x, arc, delay, trial):
    """One simulation. A wall captures horizontal motion, a platform must be cleared."""
    attach = isinstance(target, Face)
    sign = 1 if dest_x > x else -1
    if arc.turn:
        sign = target.side if attach else origin.side
    elif origin and (origin.side == sign or delay):
        return None
    if attach and target.side != sign:
        return None
    start = x if origin else x+trial.dx
    goal = dest_x if attach else dest_x + trial.dx*.8
    distance = sign*(goal-start)
    steer = max(0., delay/1000 + trial.timing + .009)
    if not arc.turn and distance <= 0:
        return None
    release = arc.release/1000
    ys = vertical(arc)
    peak = ys.index(max(ys))
    low_dash = arc.dash and arc.hold in LOW_DASH
    uncertainty = trial.height*(1.60 if low_dash else 1.)
    if not attach and y+ys[peak]+uncertainty < target.y+.08:
        return None

    def horizontal(t):
        if arc.turn:
            # Clear the underside first, release lateral input, then turn back.
            # A wall kick begins with forced recoil even if the next aim is close.
            lead = min(max(0.,t-.009),arc.turn/1000+trial.timing*.6)
            away = kick_distance(lead) if origin else SPEED*lead
            return -away + SPEED*max(0.,t-steer)
        u = min(t,release) if arc.dash else t
        elapsed = max(0.,u-steer)
        moved = kick_distance(elapsed) if origin else SPEED*elapsed
        if arc.coast:
            moved -= SPEED*min(.065, max(0., elapsed-.392))
        if arc.dash and t > release:
            phase = t-release
            moved += dash_distance(phase)+trial.dash*min(1.,phase/.48)
        return moved

    # A dash keeps moving after C is released. Never assume feedback can brake it.
    free = release+(.50 if arc.dash else 0.)
    if arc.turn and horizontal(steer) > distance-.24:
        return None
    if not attach and horizontal(free) > distance+.10:
        return None
    if not attach and arc.dash and (target.margin(goal)<.66 or horizontal(free)>distance-.45):
        return None
    points = [(start,y)]
    fast_fall = 30.
    extra_fall = 0.
    for i,h in enumerate(ys[1:],1):
        time = i*DT
        # Compare the short-flight cap with the higher terminal speed visible
        # in long falls. A lower trial reaches the horizontal crossing sooner.
        if trial.height<0 and ys[i-1]-h>=30*DT-.0001:
            fast_fall = min(39.2,fast_fall+60*DT)
            extra_fall += (fast_fall-30)*DT
        v = y+h+uncertainty*min(1., time/(release if low_dash else .40))-extra_fall
        moved = horizontal(time)
        returning = not arc.turn or time>=steer
        u = start+sign*(min(distance,moved) if returning else moved)
        if attach and returning and moved >= distance:
            # A second press against an already contacted wall may turn into a
            # wall kick. A dash begun against a wall has no free-space model.
            if (arc.double and time < .65) or (arc.dash and time < release+.26):
                return None
            points.append((target.x,v))
            # Maintain pressure through the apex, then let the wall slide brake.
            if i < peak:
                points.extend((target.x,y+h+trial.height) for h in ys[i+1:peak+1])
            fall_speed = max(0., (ys[i-1]-h)/DT)
            settled = points[-1][1] - min(1.35,.056*fall_speed)
            points.append((target.x,settled))
            return Flight(points,max(arc.finish/1000+.10,time+.105),target.x)
        if not attach and i > peak and v <= target.y:
            if target.margin(u) < (.45 if arc.dash else .09) or time < free:
                return None
            points.extend(((u,target.y),(goal,target.y)))
            return Flight(points,time+abs(goal-u)/SPEED,u)
        points.append((u,v))
        if v < y-24:
            break
    return None


def _kick(face, y, trial, deck=None):
    """A same-wall kick, optionally finishing on a measured, unobstructed lip."""
    xs = []
    sign = face.side
    rise = KICK_HEIGHT + trial.height*.45
    if deck and not .7 < deck.y-y < rise+1.68:
        return None
    for i,h in enumerate(nav.profile('jump',19)[:21]):
        time = i*DT
        away = max(0.,kick_distance(time, True) + trial.timing*6*min(1.,time/.1))
        xs.append((face.x-sign*away, y+min(rise,h+trial.height*.45*min(1.,time/.4))))
    xs.append((face.x,y+rise))
    if not deck:
        return xs
    edge = face.edge
    # An ordinary step over the top or the game's native lip grab. Keep both
    # the vertical lift and the horizontal shift in the swept collision test.
    top = max(deck.y,y+rise)
    u = edge+sign*.80
    if deck.margin(u) < .22:
        return None
    xs.extend(((face.x,top),(u,top),(u,deck.y)))
    return xs


def _blocked(points, field):
    # A low wall capture can be below both start and goal. Query the complete
    # swept area of this trial instead of clipping to the endpoint rectangle.
    xs,ys = zip(*points)
    obstacles = list(field.window(min(xs)-nav.PAD,min(ys)-nav.FOOT-.02,
                                  max(xs)+nav.PAD,max(ys)+nav.HEIGHT-nav.FOOT+.03))
    return nav.hits([(x,y-nav.FOOT) for x,y in points], obstacles)


def _delays(arc):
    if arc.turn:
        return 645,732,700,775,590,815
    if arc.dash or arc.coast:
        return (0,)
    if arc.hold==420:
        return 0,485,590,625,670,730,765,810,870
    if arc.double:
        return 0, 457, 732, 620, 140, 270, 392, 815, 883
    return (0, arc.hold, arc.hold//2, arc.hold-70)


def _arcs(skills, turns=()):
    yield Arc()
    if 'double' in skills:
        yield Arc(double=True)
        yield Arc(double=True,coast=True)
        yield Arc(hold=420,double=True)
        for lead in turns:
            yield Arc(double=True,turn=lead)
    for n in (295,255,175,115):
        yield Arc(n)
    if 'dash' in skills:
        yield Arc(dash=True)
        if 'double' in skills:
            yield Arc(double=True,dash=True)
        yield Arc(230,dash=True)
        yield Arc(80,dash=True)


def _side(sign):
    return 'r' if sign > 0 else 'l'


def _aim(x, cap, sprint=False):
    return f'{round(cap*1000)}:{nav.horizontal(x,sprint)}'


def _grip(face, y, hp, spread):
    return nav.check(face.x,y,hp,False,.12,.12,spread)


def _clear_wall(world, face, points):
    return all(face.allows(world,y) for x,y in points if abs(x-face.x)<.025)


def _interval(values):
    values = tuple(values)
    return [round(min(values),3),round(max(values),3)]


def _attachment(face, arc, delay, group):
    cap = max(.17,max(f.at for f in group)-arc.finish/1000+.12)
    side = _side(face.side)
    return arc.words(side,delay) + [f'{round(cap*1000)}:{side}:wall',f'105:{side}']


def _landing(side, deck, u, arc, delay, group, hp):
    steer = max(f.at for f in group)-arc.finish/1000
    if steer>3.0:
        return None
    tolerance = min(.37,deck.margin(u))
    return arc.words(side,delay) + [_aim(u,max(.22,steer+.34)), '850:-:control',
            nav.check(u,deck.y,hp,True,tolerance,tolerance,.34)]


def _return_trials(world, face, heights, deck, aim, arc, delay):
    """Every distinct wall contact height has to support the return jump."""
    paths = []
    for height in heights:
        for trial in TRIALS:
            flight = _air(face.x,height-.05,face,deck,aim,arc,delay,trial)
            if not flight or _blocked(flight.points,world):
                return None
            paths.append(flight)
    return paths


class Planner:
    def __init__(self, obs, goal, paused, max_kicks):
        self.obs = obs
        self.world = nav.scene_field(obs, [])
        self.x, self.y = obs.pos
        self.goal = goal
        self.hp = obs.hp
        self.max_kicks = max_kicks
        self.src = self.wall = None
        self.slide = 0.
        if obs.grounded:
            self.src = nav.standing(self.world,obs)
        elif 'wall' in obs.skills and 'C' in obs.flags and 'W' in obs.flags:
            surfaces = [f for f in faces(self.world,*obs.pos,.10) if f.allows(self.world,self.y)]
            if len(surfaces) != 1:
                raise nav.Unsafe('贴墙方向不明或墙面禁止攀附')
            self.wall = surfaces[0]
            self.slide = .54 if paused else .05
        else:
            raise nav.Unsafe('需要落地或已确认的贴墙滑行')
        for foe in nav.threats(obs):
            # Keep the recorded hazard as well. A nearby moving hitbox can sweep
            # across a launch even if neither endpoint overlaps the character.
            u = foe.x+foe.vx*1.35
            v = foe.y+foe.vy*1.35
            self.world.add((min(foe.x,u)-foe.halfw, min(foe.y,v)-foe.halfh,
                            max(foe.x,u)+foe.halfw, max(foe.y,v)+foe.halfh),
                           'hazard', False)

    def _safe_walk(self, x):
        if abs(x-self.x) < .02:
            return True
        if not self.src or self.src.margin(x)<.18:
            return False
        floor = self.obs.near.get('floor')
        if floor is not None:
            if not isinstance(floor,list) or len(floor)!=33:
                return False
            a,b = nav.xy(self.obs.near.get('here') or self.obs.pos)
            for i,d in enumerate(floor):
                if min(x,self.x) <= a+i-16 <= max(x,self.x):
                    if d is None or not math.isfinite(float(d)) or float(d)<0 or abs(b+.32-float(d)-self.src.z)>1.1:
                        return False
        return not _blocked([(self.x,self.src.y),(x,self.src.y)],self.world)

    def _walk(self, target):
        d = min(28.,abs(target-self.x))
        x = self.x + math.copysign(d,target-self.x)
        if not self._safe_walk(x):
            return None
        if d < .20:
            return None
        sprint = d>21 and 'dash' in self.obs.skills and self.src.margin(x)>3.4
        word = _aim(x, d/SPEED*1.18+.40, sprint)
        if d > 8:
            word += ':danger'
        return self._packet('walk', [word,'110:-'], [x,self.src.y], d/SPEED,
                            self.src, partial=abs(target-x)>.2 or abs(self.goal[1]-self.src.y)>.5)

    def _packet(self, action, words, end, seconds, dest, **extra):
        if self.wall:
            pre = _grip(self.wall,self.y-self.slide,self.hp,.88 if self.slide>.2 else .40)
        else:
            pre = nav.stand_check(self.src,self.x,self.y,self.hp,.18)
        length = nav.length(words)
        if length>6000:
            return None
        if isinstance(dest, Face):
            support = dict(wall=_side(dest.side),edge=dest.edge,low=dest.low,high=dest.high)
            wait = _side(dest.side)+':wall'
        else:
            support = dest.span()
            wait = '-:control'
        if length<1000:
            words = [*words,f'{1000-length}:{wait}']
        return dict(status='candidate',scene=self.obs.scene,action=action,
                    start=list(self.obs.pos),end=[round(v,3) for v in end],support=support,
                    timeoutMs=nav.length(words),estimatedMs=round(seconds*1000),
                    keys=' '.join(['here='+self.obs.scene,pre,*words]),**extra)

    def _launches(self, u):
        if self.wall:
            yield self.wall.x
            return
        if self.src.margin(self.x)>=.18:
            yield self.x
        if self.src.right-self.src.left < .72:
            return
        # A ledge directly overhead may need a takeoff on either side.
        clamp = lambda x: max(self.src.left+.36,min(self.src.right-.36,x))
        sign = 1 if u>self.x else -1
        points = [clamp(self.x)]
        points.extend(clamp(u-sign*d) for d in (4.,6.8,2.3,9.35,13.5,18.5))
        points.extend(clamp(u+sign*d) for d in (3.7,5.8,2.6,8.8))
        points.extend([self.src.left+.66,self.src.right-.66])
        for x in dict.fromkeys(points):
            if .20<abs(x-self.x)<=48 and self._safe_walk(x):
                yield x

    def _flights(self, x, target, aim):
        if self.wall and self.wall == target:
            group = []
            for t in TRIALS:
                y = self.y-self.slide + (t.height if self.slide>.2 else 0.)
                group.append(Flight([(x,y)],0.,x))
            yield None,0,group
            return
        if abs(aim-x)>42:
            return
        turns = ()
        if isinstance(target,Face) and self.src and -2.1 < (aim-x)*target.side < 1.2:
            turns = 175,225,285
        elif self.wall and not isinstance(target,Face) and -3.6 < (aim-x)*self.wall.side < 12:
            turns = 197,245,305
        for arc in _arcs(self.obs.skills,turns):
            if arc.dash and arc.hold in LOW_DASH and (self.wall or isinstance(target,Face)):
                continue
            if not arc.turn and abs(aim-x)<.02:
                continue
            for delay in _delays(arc):
                if (self.wall and delay and not arc.turn) or (arc.coast and not self.wall):
                    continue
                group = []
                for t in TRIALS:
                    y = self.src.y if self.src else self.y-self.slide + (t.height if self.slide>.2 else 0.)
                    f = _air(x,y,self.wall,target,aim,arc,delay,t)
                    if not f or _blocked(f.points,self.world):
                        break
                    if isinstance(target,Face) and not _clear_wall(self.world,target,f.points):
                        break
                    group.append(f)
                else:
                    yield arc,delay,group

    def _approach(self,x):
        if self.wall or abs(self.x-x)<.02:
            return []
        return [_aim(x,abs(x-self.x)*1.25/SPEED+.35),'90:-',
                nav.check(x,self.src.y,self.hp,True,.18,.18,.26)]

    def _land(self,x,deck,u,arc,delay,group):
        sign = self.wall.side if arc.turn else (1 if u>x else -1)
        landing = _landing(_side(sign),deck,u,arc,delay,group,self.hp)
        if not landing:
            return None
        words = self._approach(x) + landing
        seconds = group[0].at + abs(x-self.x)/SPEED
        return self._packet(('kick-' if self.wall else '')+arc.name,words,[u,deck.y],seconds,deck,
                            takeoff=round(x,3),trials=len(group),
                            apex=_interval(max(y for _,y in f.points) for f in group),
                            landingX=_interval(f.landing_x for f in group))

    def _climb(self, x, face, deck, arc, delay, group):
        ys = [f.y for f in group]
        if deck:
            lowest = KICK_HEIGHT + min(t.height for t in TRIALS)*.45
            count = max(0,math.ceil((deck.y-min(ys)-1.68)/lowest)-1)
        else:
            count = max(0,round((self.goal[1]-ys[0])/KICK_HEIGHT))
            if abs(self.goal[1]-ys[0]-count*KICK_HEIGHT)>1.85 or (not count and not arc):
                return None
        if count+bool(deck) > self.max_kicks:
            return None
        side = _side(face.side)
        words = self._approach(x)
        secs = group[0].at + abs(x-self.x)/SPEED
        if arc:
            words += _attachment(face,arc,delay,group)
        for i in range(count+1):
            dy = max(.48,max(abs(y-ys[0]) for y in ys)+.20)
            if dy>1.95 or not all(face.allows(self.world,y) for y in ys):
                return None
            if i or arc:
                words.append(_grip(face,ys[0],self.hp,dy))
            final = i==count
            if final and not deck:
                break
            for j,t in enumerate(TRIALS):
                kick = _kick(face,ys[j],t,deck if final else None)
                if not kick or _blocked(kick,self.world):
                    return None
                if not final and not _clear_wall(self.world,face,kick):
                    return None
                if final and any(a-.05<face.edge<c+.05 and b<deck.y+.53 and d>ys[j]-nav.FOOT
                                 for a,b,c,d in self.world.forbid+self.world.no_mantle):
                    return None
                ys[j] = kick[-1][1]
            words.append('380:'+side+'j')
            if not final:
                words.append('105:'+side)
                secs += KICK_PERIOD
            else:
                u = face.edge+face.side*.80
                words += [f'125:{side}:lock','900:-:control',nav.check(u,deck.y,self.hp,True,.68,.68,.34)]
                secs += .80
        info = dict(takeoff=round(x,3),trials=len(group),kicks=count+int(bool(deck)),
                    attachY=_interval(f.y for f in group),side=side,entry=arc.name if arc else 'cling')
        if deck:
            return self._packet('vault',words,[u,deck.y],secs,deck,
                                partial=abs(self.goal[0]-u)>.55,**info)
        return self._packet('climb' if count else 'attach',words,[face.x,ys[0]],secs,
                            face,contactY=_interval(ys),**info)

    def _to_face(self, face, deck=None):
        best = None
        cost = math.inf
        for x in self._launches(face.x):
            if self.wall != face and (face.x-x)*face.side < -2.1:
                continue
            for arc,delay,group in self._flights(x,face,face.x):
                result = self._climb(x,face,deck,arc,delay,group)
                if result:
                    score = result['estimatedMs'] + (600 if arc and arc.dash else 0)
                    if not deck:
                        score += 420*abs(result['end'][1]-self.goal[1])
                    if score < cost:
                        best, cost = result,score
            if best:
                return best

    def _overhang(self, deck, u):
        """A high shelf can hide a short wall below its lip. Recheck before kicking."""
        if not self.src or not self.max_kicks or not {'wall','double'} <= self.obs.skills:
            return None
        if not 10 < deck.y-self.src.y < 17.5:
            return None
        y = self.src.y+8.85
        for face in faces(self.world,self.x,y,3.5):
            outer = deck.left-nav.PAD if face.side>0 else deck.right+nav.PAD
            if not .25 < (face.edge-outer)*face.side < 3.6:
                continue
            if not face.allows(self.world,y) or _blocked([(face.x,y-.1),(face.x,y+.1)],self.world):
                continue
            for x in self._launches(face.x):
                if not -2.1 < (face.x-x)*face.side < 5.6:
                    continue
                for arc,delay,group in self._flights(x,face,face.x):
                    if not arc.double or arc.dash:
                        continue
                    heights = list(dict.fromkeys(f.y for f in group))
                    if min(heights)<deck.y-8.49 or max(heights)-min(heights)>1.0:
                        continue
                    for lead in (225,197,265,305):
                        turn = Arc(double=True,turn=lead)
                        for back in _delays(turn):
                            paths = _return_trials(self.world,face,heights,deck,u,turn,back)
                            if not paths:
                                continue
                            landing = _landing(_side(face.side),deck,u,turn,back,paths,self.hp)
                            if not landing:
                                continue
                            words = self._approach(x) + _attachment(face,arc,delay,group)
                            words.append(nav.check(face.x,(min(heights)+max(heights))/2,
                                self.hp,False,.10,.10,(max(heights)-min(heights))/2+.03))
                            seconds = abs(x-self.x)/SPEED + group[0].at + paths[0].at
                            return self._packet('turn-vault',words+landing,[u,deck.y],seconds,deck,
                                takeoff=round(x,3),trials=len(group),returnTrials=len(paths),
                                side=_side(face.side),entry=arc.name,kicks=1,
                                attachY=_interval(heights),contactX=round(face.x,3),
                                landingX=_interval(f.landing_x for f in paths))

    def solve(self, target):
        u,v = self.goal
        deck = self.world.stance(u,v) if target!='wall' else None
        if math.dist(self.obs.pos,self.goal)>52 and not (self.src and self.src==deck):
            raise nav.Unsafe('目标超过局部规划范围')
        if deck:
            if self.src==deck and math.dist(self.goal,self.obs.pos)<.36:
                return dict(status='done',keys='')
            if deck.right-deck.left<.48:
                raise nav.Unsafe('落台过窄')
            margin = min(.41,(deck.right-deck.left)/2)
            u = max(deck.left+margin,min(deck.right-margin,u))
            if self.src==deck:
                return self._walk(u)
            if -23 <= deck.y-self.y <= 9.4:
                for x in self._launches(u):
                    for arc,delay,group in self._flights(x,deck,u):
                        result = self._land(x,deck,u,arc,delay,group)
                        if result:
                            return result
                        if self.src and abs(x-self.x)>12:
                            return self._walk(x)
            if 'wall' in self.obs.skills and deck.y>self.y+.5:
                for edge,sign in ((deck.left-nav.PAD,1),(deck.right+nav.PAD,-1)):
                    for f in faces(self.world,edge-sign*CONTACT,deck.y,.06):
                        if f.side==sign and abs(f.high-deck.z)<.055:
                            result = self._to_face(f,deck)
                            if result:
                                return result
            return self._overhang(deck,u)
        if target=='platform' or 'wall' not in self.obs.skills:
            raise nav.Unsafe('目标无可用平台或尚未解锁蹬墙')
        for face in faces(self.world,u,v):
            if not face.allows(self.world,v):
                continue
            if self.wall==face and abs(self.y-v)<1.6:
                return dict(status='done',keys='')
            result = self._to_face(face)
            if result:
                return result
        return None


def recommend(snapshot,x,y,*,target='auto',skills=None,expected_scene=None,min_hp=3,max_kicks=5):
    """Return one candidate/stop/done dict. Re-observe after every candidate."""
    try:
        if target not in ('platform','wall','auto'):
            raise nav.Unsafe('目标类型无效')
        goal = nav.coords((x,y),2)
        obs = nav.observe(snapshot,skills)
        if expected_scene and obs.scene != expected_scene:
            raise nav.Unsafe('目标房间不匹配')
        if obs.hp<max(1,nav.amount(min_hp)):
            raise nav.Unsafe('生命值过低')
        state = snapshot['state']
        paused = bool(state.get('paused') or re.search(r'\bPAUSED\b|/pause',obs.text,re.I))
        if paused and (state.get('autoPaused') is not True or not obs.text.rstrip().endswith('/ContinueButton')):
            raise nav.Unsafe('手动暂停或菜单中')
        if obs.text and not paused and not re.search(r'\bPLAYING\b',obs.text):
            raise nav.Unsafe('未确认处于游戏内操作状态')
        if (obs.locked and not paused) or set(obs.flags)&set('A!BSHVDP2JR'):
            raise nav.Unsafe('角色仍在动作中')
        if abs(obs.velocity[0])>.5 or (obs.grounded and abs(obs.velocity[1])>.55):
            raise nav.Unsafe('尚未在起点停稳')
        if not obs.grounded and not -8.5 <= obs.velocity[1] <= 2.:
            raise nav.Unsafe('尚未在墙面稳定减速')
        result = Planner(obs,goal,paused,min(6,nav.amount(max_kicks))).solve(target)
        if not result:
            raise nav.Unsafe('当前能力、净空或落点余量不足，未找到稳定的单段动作')
        return result
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,ZeroDivisionError) as exc:
        reason = str(exc) if isinstance(exc,nav.Unsafe) else '输入快照或参数无效'
        return dict(status='stop',keys='',reason=reason)


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def main(argv=None):
    cli = argparse.ArgumentParser(description='离线预测一次跨台或蹬墙，仅读取指定副本并打印建议。')
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument('--snapshot',type=Path, help='含 state / near / room / map 的离线 JSON')
    source.add_argument('--map',type=Path, help='已保存的碰撞地图，需另给起点和生命值')
    cli.add_argument('--from',dest='start',nargs=2,type=float,metavar=('X','Y'))
    cli.add_argument('--to',nargs=2,type=float,required=True,metavar=('X','Y'))
    cli.add_argument('--target',choices=['auto','platform','wall'],default='auto')
    cli.add_argument('--hp',type=int)
    cli.add_argument('--flags',choices=['G','WCF'])
    cli.add_argument('--scene')
    cli.add_argument('--skills',nargs='*',choices=['wall','dash','double'])
    cli.add_argument('--max-kicks',type=int,default=5)
    cli.add_argument('--json',action='store_true')
    opts = cli.parse_args(argv)
    try:
        if opts.snapshot:
            if opts.start or opts.hp is not None or opts.flags:
                cli.error('快照模式不能覆盖起点、生命或状态')
            s = _read(opts.snapshot)
        else:
            if not opts.start or opts.hp is None:
                cli.error('地图模式需要 --from X Y 和 --hp HP')
            doc = _read(opts.map)
            scene = doc['room']
            state = dict(scene=scene,xy=opts.start,flags=opts.flags or 'G',hp=opts.hp,
                         velocity=(0,0),state='PLAYING')
            s = dict(state=state,map=doc,room=dict(scene=scene),near=dict(scene=scene))
        result = recommend(s,*opts.to,target=opts.target,skills=opts.skills,
                           expected_scene=opts.scene,max_kicks=opts.max_kicks)
    except (OSError,ValueError,KeyError,TypeError):
        cli.error('无法读取离线副本，请检查 JSON 和路径')
    if opts.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    elif result['status']=='candidate':
        print(result['action'], result['start'], '→', result['end'], result['estimatedMs'],'ms')
        print(result['keys'])
        print('仅为候选。每段结束后核对房间、血量、贴墙或落地状态及位置。')
    else:
        print(result['status'].upper(), result.get('reason',''))
    return 2 if result['status']=='stop' else 0


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
