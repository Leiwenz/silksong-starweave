"""Room-specific input sequences tested in Bay_Island_Clam. All coordinates are aiming references."""
import time,shutil
from pathlib import Path
from controller import ROOT,data,play,read
def step(cmd):
    if "PAUSED" in data()["state"]:cmd="menu 80:p 560:- "+cmd
    play(cmd+" scan near status",expect="Bay_Island_Clam")
    pos=tuple(map(float,data("status")["xy"].split(",")))
    time.sleep(1.1)
    return pos
def wind(x):
    for row in read('shapes.txt').splitlines():
        if 'Blow Region Updraft' in row:
            try:
                a,b=row.split("* ",1)[1].split(" ")[:2]
                if float(a.split(',')[0])<=x<=float(b.split(',')[0]):return True
            except ValueError:pass
    return False
def ready(x):
    for sec in (1170,1030,1300,1150,1130):
        step(str(sec)+":n 1250")
        if wind(x) and any("Close Wait" in k and abs(float(k.split(",")[0])-x)<.6 for k in read("fsms.txt").splitlines()):return True
    return False
def climb():
    x,y=map(float,data()["xy"].split(","))
    if y<12 and x<358:
        if x<351:
            x,y=step("safe 220:rj 390:r 4200:rc:x>352.45 590")
        if not (348<x<358):return
        x,y=step("1150:~354.56 210 90:a 1390")
        if not wind(358.8):
            if not ready(358.8):return
        x,y=step("trace 670:~355.06 150 790:rj:x>358.7 64 310:j 66 2780:j:y>34 50 370:lj 365:l 380")
        if y<34:return
    if 36<y<39 and 340<x<356:
        x,y=step("2150:~341.50 420")
        if not ready(335.44):return
        x,y=step("trace 1340:lj:x<335.5 75 2350:j:y>55 70:l 330:lj 1300:l:x<324 850")
        if y<49:return
    if 51<y<54 and 315<x<328:
        x,y=step("1800:~316.2 440")
        if not ready(306.28):return
        x,y=step("trace 610:~319 175 75:lj 260:lc 880:l:x<306.7 2370:j:y>69 440:rj 321:r 480")
    if 69<y<72 and 309<x<320:
        x,y=step("880:~315.75 260 75:a 1190")
        print("Fourth current ready:",wind(319.25),flush=True)
if __name__=='__main__':climb()
