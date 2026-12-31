"""Copy only local game controller commands and outcomes. Never copy Steam or game logs."""
from pathlib import Path
from controller import ROOT
import argparse, re
p=argparse.ArgumentParser()
p.add_argument('checkout',type=Path)
a=p.parse_args()
base=a.checkout.resolve()
if not (base/'.git').is_dir():raise SystemExit('Expected a publishing checkout')
parts=[]
for line in (ROOT/'log.txt').read_text('utf-8-sig').splitlines():
    if re.match(r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d START [.\d]+ (live|sandbox)$',line):
        date,t,_,v,mode=line.split()
        parts.append((f"{date}-{t.replace(':','')}-{mode}",[]))
    if not parts:continue
    if not (line.startswith((' -> ',' [pause] ')) or re.match(r'^(?:\d\d:\d\d:\d\d\.\d{3} [a-z0-9]+ |\d{4}-\d\d-\d\d \d\d:\d\d:\d\d START )',line)):
        raise ValueError('Unrecognised input record')
    if re.search(r'(?i)([A-Z]:[\\/]|@|7656119\d{10}|[0-9]{10,}|password|secret|token|https?://|\.dat|userdata|\.dll)',line.replace(':@',':move')):
        raise ValueError('Unexpected content; review privately')
    parts[-1][1].append(line.rstrip())
for name,lines in parts:
    target=base/'records'/'inputs'/(name+'.txt')
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
    print(name,len(lines))
