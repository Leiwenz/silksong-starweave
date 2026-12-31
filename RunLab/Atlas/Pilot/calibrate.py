"""Summarize already-saved SilkPad trace CSVs. Input is explicit and read-only."""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import statistics
from pathlib import Path


def load(file):
    with Path(file).open(encoding='utf-8-sig',newline='') as fh:
        rows=list(csv.DictReader(fh))
    if not rows:raise ValueError('空记录')
    for i,r in enumerate(rows):
        for k in ('ms','x','y','vx','vy'):
            r[k]=float(r[k])
            if not math.isfinite(r[k]):raise ValueError('记录包含非有限数字')
        if i and rows[i-1]['ms']>r['ms']:raise ValueError('记录时间倒序')
    return rows


def interpolate(rows,i,k,after):
    time=rows[i]['ms']+after
    for j in range(i+1,len(rows)):
        if rows[j]['ms']<time:continue
        a,b=rows[j-1],rows[j]
        if b['ms']-a['ms']>100:return None
        factor=(time-a['ms'])/max(1,b['ms']-a['ms'])
        return a[k]+factor*(b[k]-a[k])
    return None


def collect(rows):
    runs=[];ascent=[];dashes=[];cancels=[]
    for i,r in enumerate(rows):
        flags=r['flags']
        if r['key'] in ('r','l') and 'G' in flags and 'R' not in flags and abs(r['vx'])>2:
            runs.append(abs(r['vx']))
        if 'V' in flags and r['vy']>20:ascent.append(r['vy'])
        if i and 'j' in r['key'] and 'j' not in rows[i-1]['key'] and 'V' in flags and r['vy']>25:
            at=interpolate(rows,i,'y',200)
            if at is not None:
                cancels.append(dict(start=[r['x'],r['y']],extraRise200=round(at-r['y'],3)))
        if not i or 'c' not in r['key'] or 'c' in rows[i-1]['key']:continue
        window=[t for t in rows[i:] if t['ms']<=r['ms']+500]
        fast=[t for t in window if 39<=abs(t['vx'])<=48]
        if not fast or any('!' in t['flags'] or 'H' in t['flags'] for t in window):continue
        after=interpolate(rows,i,'x',480)
        if after is None:continue
        dashes.append(dict(start=[r['x'],r['y']],windupMs=fast[0]['ms']-r['ms'],
                           peak=max(abs(t['vx']) for t in fast),dx480=round(abs(after-r['x']),3)))
    return runs,ascent,dashes,cancels


def summary(values):
    if not values:return None
    return dict(n=len(values),median=round(statistics.median(values),3),low=min(values),high=max(values))


def calibrate(paths):
    runs=[];ascent=[];dashes=[];cancel=[]
    for file in paths:
        batch=collect(load(file))
        for target,extra in zip((runs,ascent,dashes,cancel),batch):target.extend(extra)
    return dict(files=len(paths),runningSpeed=summary(runs),soarVelocity=summary(ascent),
                windupMs=summary([r['windupMs'] for r in dashes]),
                dashPeak=summary([r['peak'] for r in dashes]),
                dashDistance480ms=summary([r['dx480'] for r in dashes]),
                cancelExtraRise200ms=summary([r['extraRise200'] for r in cancel]),
                dashSamples=dashes,soarCancelSamples=cancel)


def main():
    parser=argparse.ArgumentParser(description='只读汇总指定的离线 CSV。不会发出按键。')
    parser.add_argument('traces',nargs='+')
    args=parser.parse_args()
    paths=sorted({Path(name) for token in args.traces for name in glob.glob(token)
                  if Path(name).suffix.lower()=='.csv'})
    if not paths:parser.error('没有匹配的 CSV 文件')
    print(json.dumps(calibrate(paths),indent=2))


if __name__=='__main__':
    main()
