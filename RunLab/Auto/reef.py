"""Native-input route for the four bells, from the Sharpshoal Reef dock.

The progress source is HitSequence, never a count of requested swings. Time windows
below use the endgame Hunter_v3 and the original HornetCrest horizontal dash.
"""
import re
OBSERVE='room near scan map journal switches read=HeroCorpse,DiscoveredLocation_Fort,Reef,Airship'
FIRST="trace 360:rj 81:r 373:rj 842:rc:x>274.5 830:~275.71 242 315:rj 880:~278.84 484 check=278,279.3,10,11,4,1 688:~278.54 510 3910:%21.24 729:l 146:lj 343:rj 321:r:wall 393:rj 71:r 404:rj 2040:*r:x>293.03 261 check=290,295,25.5,27.1,5,1 270:~293.1 134 390:rj 68:r 355:rj 92:r 372:rj 85:r 356:rj 483:r 750:~304.44 390 check=299,310,37,40,4,1 633:~303.88 450 3980:%54.61 735:l 97:lj 425:rj 446:r 672:~305.67 270"
CLIMB="trace 390:rj 68:r 355:rj 92:r 372:rj 85:r 356:rj 483:r 750:~304.44 390 check=299,310,37,40,4,1 633:~303.88 450 3980:%54.61 735:l 97:lj 425:rj 446:r 672:~305.67 270"
ASCEND="trace 633:~303.88 450 3980:%54.61 735:l 97:lj 425:rj 446:r 672:~305.67 270"
TO_TALL="trace 710:-:land check=303,309,58,59.3,4,1 1650:r:x>317.6 check=315.8,318.9,57.2,60,4,1 422:rj 74:r 442:rj 66:r 422:rc 72:r 467:rs 6650:rj:x>387.2 2130:-:land 1100:*r 1080:* 350"
B_WALL="trace 2000:~596.86 92 385:lj 65:l 455:lj 417:lc 99:l 482:ls 289:l:wall 393:lj 68:l 410:lj 692:~567.36 410"
B_TOP="trace 416:lj 55:l 463:lj 509:lc 265:l:wall 386:lj 86:l 385:lj 860:l 810:~539.07 430"
C_POD="trace 663:~433.78 211 422:lj 511:ls 175:l 367:lj 70:l 451:lj 1130:~410.94 792:-:land 200"
RETURN="trace 1590:~412.17 187 418:rj 62:r 449:rj 66:r 412:rc 92:r 481:rs 4630:rj:x>471.5 1720:-:land 1710:!hold 237"
TUNNEL='trace 276:~519.95 180 340:rj 432:rc 88:r 423:rs 680:r:x>546 810:-:water 145:rj 404:rc 111:r 409:rs 890:r 315:r'
EXIT='trace 108:r 386:lj 78:l 376:lj 94:l 376:lj 91:l 142:lj 207:rj 79:r 368:rj 65:r 411:rc 671:r 464:-:land 277'

def switches(s):
    rows=s.get('switches',{}).get('rows',[])
    return next((r for r in rows if r.get('name')=='Chime Sequence'),None)

def plan(s,m):
    q=s['state'];room=q['scene'];v=q['state']
    if s.get('progress',{}).get('DiscoveredLocation_Fort'):return 'DONE'
    if room!='Bay_Island_Test':return 'STOP 需要先到达尖滩礁'
    x,y=map(float,q['xy'].split(','))
    stats=re.search(r'hp(\d+)/(\d+) silk(\d+)',v)
    if not stats:return 'STOP 角色数据缺失'
    hp,mx,silk=map(int,stats.groups())
    sw=switches(s)
    if not sw:return 'STOP 未找到风铃状态'
    k,n,done=sw['next'],sw['count'],sw['done']
    if not done and k<m.get('stage',0):return 'STOP 风铃计数已重置'
    m['stage']=k
    flags=q.get('flags','')
    grounded='G' in flags
    key=(int(x),int(y),k,n)
    m['same']=m.get('same',0)+1 if m.get('at')==list(key) else 0
    m['at']=list(key)
    if m['same']>3:return 'STOP 连续未推进'
    if hp<=1:return 'STOP 需要脱险'
    if s.get('progress',{}).get('HeroCorpseMoneyPool',0)>0:return 'STOP 先取回丝茧'
    if m.get('until')==k:return 'DONE'
    if 'dead' in v:return 'STOP 已倒下'
    if done:
        if '|Telescope Control|Discover Location' in s.get('fsms',''):return 'z*4 1350'
        if '|Telescope Control|Cancelable' in s.get('fsms',''):return 'z 2120'
        if x>715 and 'lock' in v:return '2100'
        if 726<x<742 and s.get('near',{}).get('prompt'):return 'u 3140'
        if 720<x<743 and m['same']<2:return '770:~738.56 2290'
        return 'STOP 敲铃已完成，请核对望远镜位置和事件'
    if not 0<=k<=3:return 'STOP 未知风铃阶段'
    if 'H' in flags:return '1940:-:control 432'
    def at(a,b,c,d):return a<=x<=b and c<=y<=d
    def foes(a,b,low,high):
        for f in s['room'].get('foes',[]):
            if not f.get('live') or f['hp']<=1:continue
            px,py=map(float,f['xy'].split(','))
            if a<=px<=b and low<=py<=high:return True
        return False
    if hp<=mx-3 and silk>=9 and grounded and not foes(x-12,x+12,y-4,y+5):
        return 'trace 1420:b 1030'
    if k==0 and at(235,256,5,14):return FIRST
    if k in (0,1):
        if at(259,277,6,13):return 'trace 1960:~275.71 220 305:rj 765:~278.69 515'
        if at(277,283,9,12):return 'trace 685:~278.78 497 3910:%21.24 729:l 146:lj 343:rj 321:r:wall 393:rj 71:r 404:rj 2040:*r:x>293.03 261'
        if at(277,296,24,28):return 'trace 2440:~293.13 174 '+CLIMB[6:]
        if at(296,318,37,40):return ASCEND
        if at(303,320,57,60) and grounded:
            if k==0:
                if x>306.25:return '1210:~305.6 390 79:r 256'
                return 'trace 510:~305.55 117:r 148 1620:* 247 313:j 161:ja 625 740:-:land 281'
            return TO_TALL.replace('303,309','303,318')
        if at(292,317,25,58) and not grounded:return '1510:-:control 373'
        if at(360,396,13,28):return 'trace 960:*r 930:* 683:~394 218'
        if at(385,414,10,13) and grounded:
            if foes(383,413,7,17):
                return 'trace 150:la 2010:* 620:*r 1100:~407.6 327'
            if not at(410,413,10,13):return '1920:~411.65 393'
            return 'trace 4260:%29.62 712:r 393:rc 113:r 403:rj 82:r 427:rs 2010:rj:x>436.89 1400:-:land 227'
        if at(430,443,12,16):return 'trace 1410:~442.08 227 375:rj 65:r 395:rj 735:r:x>456.78 460:~457.18 450'
        if at(430,443,20,24):return 'trace 412:rj 69:r 423:rj 439:rc 82:r 469:rs 1080:rj:x>471 1420:-:land 1400:*'
        if at(451,460,3,11) and not grounded:return 'trace 375:rj 64:r 208:rj 395:rc 185:r 1780:* 216'
        if at(455,468,18,21):return 'trace 179:lj 216:j 67:r 416:rj 409:rc 101:r 424:rs 573:rj 267:*r 421:rj 72:r 329:*rj 580:r 510:*'
        if at(497,507,17,20):return '462:r 1030:rc:x>515.97 578:~519.54 430'
        if at(595,615,25,28):return B_WALL
        if at(563.6,570,36,39):return B_TOP
        if at(537,554,49,52):
            if x<541.6 or x>542.75 or 'g<' not in v:return 'trace 2110:~543.28 116 180:l 330'
            return 'trace 345:j 145:ja 712 840:-:land 410'
    if k==2:
        if at(537,555,49,52):return 'trace 1660:~538.57 161 432:lj 74:l 431:lj 56:l 408:lc 98:l 468:ls 1630:lj:x<503.1 2130:-:land 285'
        if at(498,507,17,21):return 'trace 750:~501.57 187 421:lj 435:lc 450:~487.57 502'
        if at(478,489,22,25):return 'trace 1260:~478.84 177 401:lj 71:l 430:lj 425:lc 85:l 461:ls 2080:lj:x<437.89 1200:-:land 376'
        if at(433,441,20,24):return C_POD
        if at(398,414,32,35):
            if x<407.8 or 'g<' not in v:return 'trace 2370:~410.53 218 106:l 230'
            return 'trace 704:~408.15 228 97:j 59 98:a 546'
    if k==3:
        if at(398,414,32,35):return RETURN
        if at(596,616,24,28):return 'trace 2804:rc:x>655 976:~664.45 196 288:j 159:ja 65:r 344:rja 712:*'
        if at(615,690,7,30):
            if x<680:return 'trace 3590:rc:x>678 694:-:land 168'
            return 'trace 1070:*r:x>686.1 280:rj 133:rja 63:r 414:*j 75:- 416:*j 750:* 1210:!hold 241 730:~692.18 410'
        if at(690,718,8,16):return 'trace 2970:*r:x>712.44 1330:* 1530:~722.66 125 192:ja 58 317:*j 644:*'
        if at(718,734,7,14):
            if foes(716,738,5,22):return 'trace 312:*j 68 330:*j 1610:! 620:-:control 173'
            return 'trace 342:rj 68:r 403:rj 1700:~737.84 461'
        if at(734,741,12,14.7):
            if abs(x-737.88)>.36:return '633:~737.84 315'
            return 'trace 91:uj 98:uja 2990'
    if k in (1,3):
        if at(453,478,8.7,11):
            if x<470:return 'trace 1870:*r:x>472.11 1380:* 275'
            if foes(465,489,8,21):return '593:~472.21 303:j 145:ja 151:ua 255:ra 710:* 730:~472.35 154'
            return 'trace 665:~472.34 128 244:rj 491:rc 379:r 363:rj 671:rc:x>497.16 507:*r 1650:* 285'
        if at(488,496,3,12) and not grounded:return '402:rj 74:r 336:*rj 811:*r 2070:* 361'
        if at(492,521,10,13):
            if foes(491,523,8,15):return 'trace 174:la 1980:* 998:*r 1630:* 337'
            if x<518.7:return 'trace 2120:rc:x>515.53 896:~519.71 371'
            return TUNNEL
        if at(555,582.3,3,9):return 'trace 190:r 118:rj 451:rc 89:r 431:rs 1580:r:x>588.9 322:rj 95:r'
        if at(582.3,590,3,9):
            if 'W' in flags:return 'trace 73:r 413:rj 125:r'
            return 'trace 1290:r:x>588.56 363:rj 65:r 352:rj 95:r'
        if at(585,590,9,16.6):
            if x<589:return '147:r'
            if y>12.85:return 'trace 163:r:y<12.2 22:r'
            return EXIT
        if at(588,599,25,33):return 'trace 1180:rc:x>606.1 831:-:land 295'
    return 'STOP 未覆盖的落点 '+q['xy']
