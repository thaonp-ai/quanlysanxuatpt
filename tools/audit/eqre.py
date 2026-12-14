import json,re,sys
sys.argv=['x']
exec(open('equip2.py').read().split('dirs=sys.argv')[0])
keep=json.load(open('eq_keep.json'))
names=set()
D2=json.load(open('/tmp/d.json'))
for t in D2['tags']:
    al=t.get('a') or []; names.update([t['t']]+([al] if isinstance(al,str) else al))
K={k(n) for n in names}
def fixtxt(t):
    t=re.sub(r'^-?50-?(?=[A-Z])','30-',t)
    t=re.sub(r'^50(?=[A-Z])','30',t)
    head,_,tail=t.partition('/')
    m=re.match(r'(\d\d-?[A-Z]+-?)(.*)',head)
    if m: head=m.group(1)+m.group(2).translate(str.maketrans({'S':'5','O':'0','I':'1'}))
    tail=re.sub(r'(?<=[A-Z])I(?=[A-Z0-9/]|$)','1',tail).replace('8','B').replace('S5','5').replace('MPS','MP')
    tail=re.sub(r'^7','',tail)
    return head+('/'+tail if tail else '')
res={}
for tag,L in keep.items():
    ok=False
    for o in L:
        t=fixtxt(o['t'])
        for m in RX.finditer(t):
            u,ty,num,suf,sub=m.groups(); num=num.translate(FIX)
            for tg in expand(u,ty,num,suf,sub):
                if k(tg) in K or any(x.startswith(k(tg)) for x in K): ok=True
    if not ok: res[tag]=L
print(len(res))
for t,L in sorted(res.items()): print(t,'|',L[0]['sid'],L[0]['t'][:45],len(L))
json.dump(res,open('eq_keep2.json','w'),ensure_ascii=False)
