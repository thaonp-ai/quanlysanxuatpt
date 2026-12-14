import json,re,collections,sys,glob,os
sys.path.insert(0,'/home/claude/work'); sys.path.insert(0,'/home/claude/work/valves')
from parse import norm
from fuzzy import dist
D=json.load(open('/home/claude/quanlysanxuatpt/web/data/data.json'))
S=D['sheets']; sidx={s['id']:i for i,s in enumerate(S)}
names=set()
for t in D['tags']:
    al=t.get('a') or []; names.update([t['t']]+([al] if isinstance(al,str) else al))
EQ=set(n for n in names if re.match(r'^\d\d-[A-Z]{1,4}-\d{4}',n))
def k(n): return n.replace('-','').replace('/','')
EQK={k(n):n for n in EQ}
TYPES="PK|TK|STP|MP|P|E|V|K|T|BA|CT|F|GT|R|D|M|A|B|C|X|Y|AG|BL|FL|SK|H|MX|ST|DE|SP|FS|HE|DR|DS|PM|U|L|J|EJ|SL|TA|Z|G|CB|FA|TP|EV|WS|RS|IX|MT|DG|AC|HX|BV|BS|ME|MK|EH"
RX=re.compile(r'(?<![A-Z0-9])(\d\d)-?('+TYPES+r')-?([0-9OISB]{4})([A-Z](?:-[A-Z]|(?:/[A-Z])*)?)?((?:/[A-Z0-9]{1,5})*)')
FIX=str.maketrans({'O':'0','I':'1','S':'5','B':'8'})
def expand(u,ty,num,suf,sub):
    base=f'{u}-{ty}-{num}'
    sufs=['']
    if suf:
        if re.match(r'^[A-Z]-[A-Z]$',suf): sufs=[chr(c) for c in range(ord(suf[0]),ord(suf[2])+1)]
        else: sufs=suf.split('/')
    subs=['']
    if sub:
        parts=[p for p in sub.split('/') if p]
        # first is sub-equipment, following single letters are A/B variants
        subs=[]
        cur=None
        for p in parts:
            if len(p)==1 and cur: subs.append(re.sub(r'[A-Z]$','',cur)+p) if re.search(r'\d[A-Z]$',cur) else subs.append(cur+p)
            else: cur=p; subs.append(p)
    out=[]
    for s1 in sufs:
        for s2 in subs: out.append(base+s1+('/'+s2 if s2 else ''))
    return out
dirs=sys.argv[1:] or ['ocr','ocr2']
found=collections.defaultdict(list)
for sid,si in sidx.items():
    if not sid.startswith('PID'): continue
    for d in dirs:
        p=f'/home/claude/work/{d}/{sid}.json' if d!='ocr3' else f'/home/claude/ocr3/{sid}.json'
        if not os.path.exists(p): continue
        j=json.load(open(p))
        if not isinstance(j,dict): continue
        for w in j['words']:
            t=norm(w[0])
            for m in RX.finditer(t):
                u,ty,num,suf,sub=m.groups()
                num=num.translate(FIX)
                if not num.isdigit() or u not in ('10','20','30','40','50','60','00'): continue
                for tag in expand(u,ty,num,suf,sub):
                    found[tag].append(dict(sid=sid,box=w[1:5],t=t,rot=w[6] if len(w)>6 else 0))
miss={}
for tag,L in found.items():
    if k(tag) in EQK: continue
    # fuzzy against same-prefix existing
    kk=k(tag)
    b=min(((dist(kk,x),x) for x in EQK if x[:2]==kk[:2]),default=(9,''))
    if b[0]<=0.36: continue
    miss[tag]=L
print(len(found),len(miss))
json.dump(miss,open('/home/claude/audit2/eq_missing.json','w'),ensure_ascii=False)
print(sorted(miss)[:300])
