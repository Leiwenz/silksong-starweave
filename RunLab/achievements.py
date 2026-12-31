from pathlib import Path
import struct,sys
def read(path):
 f=path.open("rb")
 def word():
  b=bytearray()
  while (c:=f.read(1)) and c!=b"\0": b+=c
  return b.decode("utf8",errors="replace")
 def block():
  d={}
  while (s:=f.read(1)) and s!=b"\x08":
   name=word()
   if s==b"\x00": v=block()
   elif s==b"\x01": v=word()
   elif s==b"\x02": v=struct.unpack("<I",f.read(4))[0]
   elif s==b"\x03": v=struct.unpack("<f",f.read(4))[0]
   elif s==b"\x07": v=struct.unpack("<Q",f.read(8))[0]
   else: raise ValueError(s,f.tell())
   d[name]=v
  return d
 x=block()
 f.close()
 return x
root=Path(sys.argv[1]) if len(sys.argv)>1 else Path('C:/Program Files (x86)/Steam/appcache/stats')
catalog=read(root/'UserGameStatsSchema_1030300.bin')['1030300']['stats']
stats=read(next(root.glob('UserGameStats_*_1030300.bin')))['cache']
n=t=0
for group,s in catalog.items():
 if 'bits' not in s: continue
 for pos,x in s['bits'].items():
  unlocked=(stats[group]['data']>>int(pos))&1
  t+=1;n+=unlocked
  desc=x['display'].get('desc',{})
  if not unlocked or '--all' in sys.argv:
   print('OK' if unlocked else '--',group,pos,x['name'],x['display']['name'].get('schinese',''),x['display']['name']['english'],desc.get('schinese','') if type(desc)==dict else desc)
print(n,'/',t,'pending',stats['PendingChanges'])
