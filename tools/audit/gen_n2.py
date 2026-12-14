import json,re,statistics
import numpy as np
from PIL import Image,ImageDraw
W,H=4963,3509
t77={1:'3-AC-B40A-E',2:'3-AC-B40A-E',3:'3-AC-B40A-E',4:'3-AC-B40A-E',5:'4-APR-B40A-L'}
for i in range(6,15): t77[i]='3-APR-B40A-L'
for i in (15,16,17): t77[i]='3-APR-B24E-Z'
t77[18]='3-GW-B24E-Z'
for i in range(19,25): t77[i]='3-APR-B24E-Z'
t77[25]='3-GW-B24E-Z'
for i in (26,27,28): t77[i]='3-APR-B24E-Z'
t77.update({29:'4-APR-B24E-Z',30:'3-GW-B24E-Z',31:'3-GW-B40A-E',32:'4-GW-B40A-E',33:'4-GW-B40A-E',34:'6-GW-B40A-E',35:'4-GW-B40A-E',36:'3-APR-B40A-L',37:'3-APR-B40A-E',38:'4-GW-B40A-E',39:'2-APR-B40A-L',40:'3/4-APR-B40A-E',41:'2-APR-B40A-E',42:'1-WC-B24E-E'})
for i in range(43,50): t77[i]='1/2-WC-B40A-E'
t77.update({50:'1-WC-B40A-E',51:'1-CWG-B40A-L'})
c1=['4-APR','3-APR','4-APR','3-APR','3-APR','3-N2','3-N2','2-N2','2-N2','1-1/2-APR','1-1/2-APR','1-1/2-APR','2-APR','1-GW','1-GW','2-GW','3-GW','3-GW','4-GW','3-N2']
c2=['1-1/2-N2','1-1/2-N2','1/2-N2','1/2-N2','1/4-N2','1/4-N2','1/4-N2','1/2-N2','1-1/2-GW','1/4-GW','1/4-GW','1/4-GW','1/2-GW','1/4-GW','2-APR','3-APR','3-APR','2-APR']
c3=['1/2-N2','1-N2','1/4-N2','1/4-N2','3-N2','2-N2','2-N2','2-N2','2-N2','2-N2','3-N2','3-N2','4-N2','3/4-N2','1/2-N2','1/2-N2','1/2-IA']
cols=[]  # (sid, page, x_center_px_in_crop, crop_ox, crop_oy, [tags])
def tg(sz,sv,num,cl):return f'{sz}"-{sv}-{num}-{cl}'
A=[]
for i in range(1,27):
    sz,sv,cl,ins=t77[i].split('-') if t77[i].count('-')==3 else None;A.append(tg(sz,sv,f'3631{i:03d}',cl+'-'+ins))
B=[]
for i in range(27,52):
    p=t77[i].split('-');sz=p[0];sv=p[1];cl=p[2]+'-'+p[3];B.append(tg(sz,sv,f'3631{i:03d}',cl))
cols.append(('PID-077',77,240,.835,.08,A));cols.append(('PID-077',77,515,.835,.08,B))
cols.append(('PID-078',78,265,.835,.03,[tg(v.rsplit('-',1)[0],v.rsplit('-',1)[1],f'36310{60+k}','B40A-E') for k,v in enumerate(c1)]))
cols.append(('PID-078',78,530,.835,.03,[tg(v.rsplit('-',1)[0],v.rsplit('-',1)[1],f'36310{80+k}','B40A-E') for k,v in enumerate(c2)]))
cols.append(('PID-079',79,277,.835,.03,[tg(v.rsplit('-',1)[0],v.rsplit('-',1)[1],f'3631{110+k}','B40A-'+('L' if k==0 else 'E')) for k,v in enumerate(c3)]))

geo={('PID-077',240):(906,1326),('PID-077',515):(906,1310),('PID-078',265):(465,789),('PID-078',530):(465,756),('PID-079',277):(440,715)}
out=[]
for sid,n,cx,ox,oy,tags in cols:
    a,b=geo[(sid,cx)]; p=(b-a)/len(tags); X=ox*W+cx; w=210
    for k,t in enumerate(tags):
        out.append([sid,round((X-w/2)/W,4),round((a+k*p+2)/H,4),round(w/W,4),round((p-4)/H,4),t])
json.dump(out,open('tN2_lines.json','w'))
for n in (77,78,79):
    im=Image.open(f'pg{n}-0{n}.png').convert('RGB');d=ImageDraw.Draw(im)
    for e in out:
        if e[0]==f'PID-0{n}': d.rectangle((e[1]*W,e[2]*H,(e[1]+e[3])*W,(e[2]+e[4])*H),outline=(255,0,0),width=2)
    im.crop((int(.85*W),int(.08*H),int(.99*W),int(.38*H))).save(f'ov{n}.png')
print(len(out))
