"""Plot the controller's room survey, danger regions, foes and the last observed player position."""
import sys
from controller import ROOT,data
from PIL import Image,ImageDraw
lo,hi,bot,top=map(float,sys.argv[1:5])
scale=min(11,1100/(hi-lo),940/(top-bot))
def pt(x,y):return round((x-lo)*scale)+24,round((top-y)*scale)+16
pic=Image.new("RGB",(pt(hi,0)[0]+21,pt(0,bot)[1]+19),"#10121b")
d=ImageDraw.Draw(pic)
for r in sorted(data("map")["rows"],key=lambda r:r["hazard"]):
    x,y,X,Y=r['bounds']
    if X<lo or x>hi or y>top or Y<bot:continue
    if r['hazard']:fill,line="#842630","#ff665c"
    elif "Tinker" in r["layer"]:fill,line="#6e4429","#ffc168"
    elif r['layer']=="Terrain" and not r['trigger']:
        fill,line=("#225266","#72d4e7") if r["oneway"] else ("#344455","#b3c3d8")
    else:continue
    for p in r["paths"] or [[(x,y),(X,y),(X,Y),(x,Y)]]:
        v=[pt(*u) for u in p]
        if len(v)>2:d.polygon(v,fill,outline=line)
        elif len(v)>1:d.line(v,line,width=2)
for x in range(int(lo//5)*5,int(hi)+1,5):
    if x<lo:continue
    d.text(pt(x,top),str(x),"#c0c6e0",anchor='mb')
    d.text(pt(x,bot),str(x),"#c0c6e0",anchor='mt')
    for y in range(int(bot//5)*5,int(top)+1,5):
        if y>=bot:d.point(pt(x,y),"#848498")
for y in range(int(bot//5)*5,int(top)+1,5):
    if y<bot:continue
    d.text(pt(lo,y),str(y),"#c0c6e0",anchor='rm')
    d.text(pt(hi,y),str(y),"#c0c6e0",anchor='lm')
def dot(xy,col,rad=4):
    x,y=map(float,xy.split(","))
    if lo<x<hi and bot<y<top:d.circle(pt(x,y),rad,col,outline="white")
room=data("room")
for e in room.get("foes",[]):
    if e['live'] and e['hp']>1:dot(e["xy"],"#d656e8")
for row in (ROOT/"fsms.txt").read_text('utf-8-sig').splitlines():
    if any(k in row.casefold() for k in ("cog_lever_","shiny item","inspect region","restbench","bell lever","toll machine","zip node","grapple point","ring pull","bell switch")):
        try:dot(row.split(" ")[0],"#ffd100",3)
        except ValueError:continue
dot(data()["xy"],"#00ff67",5)
pic.save(ROOT/"chart.png")
