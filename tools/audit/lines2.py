import json,re,collections,sys,os
sys.path.insert(0,'/home/claude/work'); sys.path.insert(0,'/home/claude/work/valves')
from parse import norm
from fuzzy import dist
D=json.load(open('/home/claude/quanlysanxuatpt/web/data/data.json'))
S=D['sheets']; sidx={s['id']:i for i,s in enumerate(S)}
have=set()
for t in D['tags']:
    if t['k']=='line': have.add(re.search(r'-(\d{7})-',t['t']).group(1))
for a in json.load(open('line_adds.json')): have.add(re.search(r'-(\d{7})',a[5]).group(1))
FIX=str.maketrans({'O':'0','D':'0','Q':'0','I':'1','L':'1','S':'5','B':'8','Z':'2','G':'6','T':'7','J':'1','U':'0'})
RX=re.compile(r'(?:^|[-—])([A-Z][A-Z0-9]{0,4})[-—]+([0-9OIDLSBZGTJU]{7})(?=[-—]|$)')
found=collections.defaultdict(list)
for sid,si in sidx.items():
    if not sid.startswith('PID'): continue
    for p in (f'/home/claude/work/ocr/{sid}.json',f'/home/claude/work/ocr2/{sid}.json',f'/home/claude/ocr3/{sid}.json'):
        if not os.path.exists(p): continue
        j=json.load(open(p))
        if not isinstance(j,dict): continue
        for w in j['words']:
            t=norm(w[0]).replace('\\','')
            for m in RX.finditer(t):
                num=m.group(2).translate(FIX)
                if not num.isdigit() or num[:2] not in ('10','12','14','18','19','20','22','30','31','32','33','34','35','36','37','40','41','42','43','44','45','05','00','11','15','16','17','13','50','60'): continue
                found[num].append(dict(sid=sid,box=w[1:5],t=t,rot=w[6] if len(w)>6 else 0,svc=m.group(1),src=p.split('/')[-2]))
H=list(have); miss={}
for n,L in found.items():
    if n in have: continue
    b=min((dist(n,h),h) for h in H)
    if b[0]<=0.36: continue
    miss[n]=L
items=[]
for n,L in sorted(miss.items(),key=lambda kv:(kv[1][0]['sid'],kv[0])):
    o=dict(max(L,key=lambda o:len(o['t']))); o['num']=n; o['cnt']=len(L); items.append(o)
json.dump(items,open('lm2_items.json','w'),ensure_ascii=False)
print(len(found),len(items),collections.Counter(o['cnt'] for o in items))
