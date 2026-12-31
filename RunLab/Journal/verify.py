"""Cross-check route exports. --public uses the CSV witness without local captures."""
from pathlib import Path
from collections import Counter
import csv,io,json,re,subprocess,sys
base=Path(__file__).resolve().parent
def read(n):return json.loads((base/n).read_bytes())
J=read('journal-route.json')
D=read('journal-by-room.json')['rooms']
A=read('../Atlas/rooms.json')
F=read('fishing-36.json')['route']
Q=read('joint-stops.json')['stops']
V=read('paths.json')
B=read('../Bay/reelbugs.json')
R=read('../Bay/reelbugs-by-scene.json')
H=read('refs.json')
P=read('pools.json')
G=read('pool-groups.json')
M=read('relations.json')
doc='\n'.join((base/p).read_text('utf-8') for p in ['第三幕猎人日志.md','本篇路线.md'])
csvrows=list(csv.DictReader(io.StringIO((base/'journal.csv').read_text('utf-8-sig'))))
captured = '--public' not in sys.argv[1:] and (base.parent/'journal-before.json').is_file()
if captured:
    E=read('../journal-before.json')['entries']
else:
    # Independent of the JSON table being checked. Do not imply a live replay.
    E=[dict(name=row['日志键'], label=row['中文名'], have=int(row['已有']), want=int(row['目标']))
       for row in csvrows]
assert len(E)==len(J['entries'])==len(csvrows)==98
assert J['remainingCounts']==sum(e['want']-e['have'] for e in E)==746
assert J['bossLinkedCounts']==sum(e['want']-e['have'] for e in E if any(e['name'] in a for a in M.values()))==137
assert len(H)==len(A)==662
assert len(D)==206
count=0
for e,entry,row in zip(E,J['entries'],csvrows,strict=True):
    assert all(entry[k]==v for k,v in e.items())
    assert e['label']==row['中文名'] and e['name']==row['日志键']
    assert (e['have'],e['want'])==(int(row['已有']),int(row['目标']))
    assert e['label'] in doc,e['label']
    assert int(row['尚缺'])==entry['remaining']==e['want']-e['have']>0
    assert entry['method'] and entry['resetHint'] and entry['rooms'][entry['primary']]
    assert entry['credits']==M.get(e['name'],[])
    if entry['creditedBy']:assert e['name'] in M[entry['creditedBy']]
    for rm,pts in entry['rooms'].items():
        assert rm in D and rm in A and pts
        rev=[q for q in D[rm]['entries'] if q['name']==entry['name']]
        assert len(rev)==1 and rev[0]['points']==pts
        for p in pts:
            assert p['x']>=0 and 'Normal World' not in p['hierarchy'] and 'Pollywog Pool' not in p['hierarchy']
            assert p['state'] and p['source']
            count+=1
assert count==2072
assert len(set(x['name'] for x in J['entries']))==98
connections=0
for chain in V:
    for rm,to in zip(chain,chain[1:]):
        assert any(g['target']==to and g['active'] and g['enabled'] and not g['inactive'] for g in A[rm]['gates']),(rm,to)
        connections+=1
assert connections==94
for rm,room in D.items():
    c=room['benchCandidate']
    if c:
        current=rm
        for g in c['via']:
            assert g['room']==current
            assert any(k['target']==g['to'] and k['name']==g['gate'] for k in A[current]['gates'])
            current=g['to']
        assert current==c['room'] and any(z['script']=='RestBench' and abs(z['x']-c['x'])<.01 and abs(z['y']-c['y'])<.01 for z in A[current]['points'])
    assert len(room['fishing'])==len(R.get(rm,[]))
assert len(set(D)&set(P))==69
assert len(B)==60 and set(P)==set(R) and len(P)==152
assert len(set(v['zh'] for v in B.values()))==60
for rm,pools in P.items():
    assert {B['Reelbug '+name]['id'] for p in pools for name in G[p['group']]}=={i for p in R[rm] for i in p['ids']}
assert Counter(i for e in Q for i in e['ids'])==Counter(range(1,61))
assert len({k for r in F[:14] for k in r['species']})==36
assert len({k for r in F for k in r['species']})==42
assert all('普通' in B[k]['lure'] for r in F for k in r['species'])
for p in base.glob('*.md'):
    for t in re.findall(r'\]\(([^)]+)\)',p.read_text('utf-8')):
        if not t.startswith(('http://','https://')):assert (base/t).exists(),(p,t)
for p in base.glob('*.py'):
    compile(p.read_text('utf-8'),str(p),'exec')
for query,t in [('Bay_04','淤秽蛆'),('劳穆','Bay_Cave_06'),('Bay_Open_Sea','跃水飞鳞'),('Shadow_13','(39.88,20.47)'),('Coral Warrior Grey','边陲守望者'),('Blueblood Angel','Bay_Cave_10'),('#32','萨罗尼亚'),('#60','绿叶虫'),('Peak_05e','巨型涅米奈特')]:
    result=subprocess.check_output([sys.executable,'-B',str(base/'lookup.py'),query]).decode('utf-8')
    assert t in result and '(-50,10)' not in result,(query,t)
stats=dict(version='1.1.33502',missing=98,remaining=746,linkedCounts=137,sceneBundles=len(A),journalRooms=len(D),points=count,paths=len(V),transitions=connections,benchCandidates=sum(bool(t['benchCandidate']) for t in D.values()),fishingRooms=len(R),sameRooms=len(set(R)&set(D)),reelbugs=60,stops=len(Q),querySmokeTests=9)
if captured:
    (base/'validation.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2)+'\n','utf-8')
else:
    stats["sample"]="synthetic-from-journal.csv"
print(json.dumps(stats,ensure_ascii=False))
