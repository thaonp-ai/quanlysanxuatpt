"""Ứng viên nhãn thiết bị theo VỊ TRÍ: chữ OCR khớp dạng tag thiết bị, không nằm trong khung tag thiết bị đã có trên tờ."""
import json,re,collections,sys,os
sys.path.insert(0,'/home/claude/work')
from parse import norm
D=json.load(open('/home/claude/quanlysanxuatpt/web/data/data.json'))
S=D['sheets']; sidx={s['id']:i for i,s in enumerate(S)}
boxes=collections.defaultdict(list)
for t in D['tags']:
    if t['k']!='equipment': continue
    for o in t['o']:
        if len(o)>5 and o[5]==2: continue
        boxes[o[0]].append(o[1:5])
TY="PK|TK|STP|MP|P|E|V|K|T|BA|CT|F|GT|R|D|M|A|B|C|X|Y|AG|BL|FL|SK|H|MX|ST|DE|SP|FS|HE|DR|DS|PM|U|L|J|EJ|SL|TA|Z|G|CB|FA|TP|EV|WS|RS|IX|MT|DG|AC|HX|BV|BS|ME|MK|EH|MF|MZ|MXV|MOV"
RX=re.compile(r'(?<![A-Z0-9])([1-6]0)[-—]?('+TY+r')[-—]?([0-9OISB]{4})(?![0-9])')
def cov(si,x,y,w,h):
    for bx,by,bw,bh in boxes[si]:
        if x<bx+bw+0.004 and x+w>bx-0.004 and y<by+bh+0.004 and y+h>by-0.004: return True
    return False
out=[]
for sid,si in sidx.items():
    if not sid.startswith('PID'): continue
    for p in (f'/home/claude/work/ocr/{sid}.json',f'/home/claude/work/ocr2/{sid}.json',f'/home/claude/ocr3/{sid}.json'):
        if not os.path.exists(p): continue
        j=json.load(open(p))
        if not isinstance(j,dict): continue
        for w in j['words']:
            t=norm(w[0])
            if not RX.search(t): continue
            if re.search(r'PID|PFD|DWG',t): continue
            x,y,ww,hh=w[1:5]
            if cov(si,x,y,ww,hh): continue
            out.append(dict(sid=sid,box=[x,y,ww,hh],t=t,rot=w[6] if len(w)>6 else 0))
# cluster same location
ded=[];seen=collections.defaultdict(list)
for o in sorted(out,key=lambda o:-len(o['t'])):
    x,y,w,h=o['box'];cx,cy=x+w/2,y+h/2
    if any(abs(cx-a)<0.012 and abs(cy-b)<0.006 for a,b in seen[o['sid']]): continue
    seen[o['sid']].append((cx,cy)); ded.append(o)
ded.sort(key=lambda o:(o['sid'],o['box'][1],o['box'][0]))
json.dump(ded,open('/home/claude/audit2/eqloc.json','w'),ensure_ascii=False)
print(len(out),len(ded))
print(collections.Counter(o['sid'] for o in ded).most_common(15))
