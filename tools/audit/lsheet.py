import json,sys
from PIL import Image,ImageDraw,ImageFont
Image.MAX_IMAGE_PIXELS=None
D=json.load(open('/home/claude/quanlysanxuatpt/web/data/data.json'))
S={s['id']:s for s in D['sheets']}
items=json.load(open(sys.argv[1])); out=sys.argv[2]
F=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',17)
CW,CH,COLS,ROWS=600,90,3,12
cache={}
cells=[]
for i,o in enumerate(items):
    sid=o['sid']
    if sid not in cache: cache.clear(); cache[sid]=Image.open('/home/claude/quanlysanxuatpt/web/'+S[sid]['img']).convert('L')
    im=cache[sid];W,H=im.size
    x,y,w,h=o['box']
    if o.get('rot'):
        cx,cy=(x+w/2)*W,(y+h/2)*H; L=max(h*H*1.5,h*H+260); T=max(w*W*2.2,40)
        c=im.crop((int(cx-T/2),int(cy-L/2),int(cx+T/2),int(cy+L/2))).rotate(-90,expand=True)
    else:
        cx,cy=(x+w/2)*W,(y+h/2)*H; L=max(w*W*1.5,w*W+260); T=max(h*H*2.2,40)
        c=im.crop((int(cx-L/2),int(cy-T/2),int(cx+L/2),int(cy+T/2)))
    c.thumbnail((CW,CH-22)); cells.append((i,c))
n=0
for p in range(0,len(cells),COLS*ROWS):
    pg=Image.new('L',(COLS*CW,ROWS*CH),255);d=ImageDraw.Draw(pg)
    for j,(i,c) in enumerate(cells[p:p+COLS*ROWS]):
        X,Y=(j%COLS)*CW,(j//COLS)*CH
        pg.paste(c,(X+2,Y+20));d.text((X+3,Y+1),f"#{i} {items[i]['sid'][-3:]}",fill=0,font=F);d.rectangle((X,Y,X+CW-1,Y+CH-1),outline=150)
    pg.save(f"{out}_{n:02d}.png");n+=1
print(n)
