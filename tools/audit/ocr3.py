"""OCR lần 3 (13/12/2026) cho rà soát tag: render 400 dpi từ PDF, lưới 4x4 chồng mép, 3 hướng:
0 = ngang, 1 = chữ đọc từ trên xuống (xoay ảnh 90° ngược chiều kim đồng hồ), 2 = chữ đọc từ dưới lên (xoay 90° thuận chiều).
Bản OCR cũ chỉ có hướng 0 và 1 nên sót nhãn đứng đọc từ dưới lên."""
import sys,subprocess,json,io,csv,os
from PIL import Image
Image.MAX_IMAGE_PIXELS=None
PDF="/mnt/user-data/uploads/PIDvaQLSX/02. P&ID Xuong Phu Tro_2025.pdf"
OUT="/home/claude/ocr3"
def ocr(im):
    b=io.BytesIO(); im.save(b,'PNG')
    r=subprocess.run(["tesseract","stdin","stdout","--psm","11","-l","eng","tsv"],input=b.getvalue(),capture_output=True)
    rows=[]
    for row in csv.DictReader(io.StringIO(r.stdout.decode('utf8','ignore')),delimiter='\t',quoting=csv.QUOTE_NONE):
        t=(row.get('text') or '').strip()
        if t and float(row['conf'])>0: rows.append([t,int(row['left']),int(row['top']),int(row['width']),int(row['height']),float(row['conf'])])
    return rows
def run(p):
    sid=f"PID-{p:03d}"; f=f"{OUT}/{sid}.json"
    if os.path.exists(f): return
    tmp=f"{OUT}/_{sid}"
    subprocess.run(["pdftoppm","-f",str(p),"-l",str(p),"-r","400","-gray","-singlefile","-png",PDF,tmp],check=True)
    im=Image.open(tmp+".png"); im.load(); os.remove(tmp+".png")
    if im.height>im.width: im=im.rotate(90,expand=True)
    W,H=im.size; words=[]
    for rot in (0,1,2):
        img=im if rot==0 else im.rotate(90 if rot==1 else -90,expand=True)
        w2,h2=img.size; n=4; tw,th=w2//n,h2//n; ov=150
        for r in range(n):
            for c in range(n):
                x0,y0=max(0,c*tw-ov),max(0,r*th-ov); x1,y1=min(w2,(c+1)*tw+ov),min(h2,(r+1)*th+ov)
                for t,x,y,ww,hh,cf in ocr(img.crop((x0,y0,x1,y1))):
                    X,Y=x+x0,y+y0
                    if rot==0: words.append([t,X/W,Y/H,ww/W,hh/H,cf,0])
                    elif rot==1: words.append([t,(W-(Y+hh))/W,X/H,hh/W,ww/H,cf,1])   # CCW: x'=y, y'=W-x
                    else: words.append([t,Y/W,(H-(X+ww))/H,hh/W,ww/H,cf,2])          # CW: x'=H-y, y'=x
    json.dump({"id":sid,"words":words},open(f,"w"))
    print(sid,len(words),flush=True)
if __name__=="__main__":
    k,n=int(sys.argv[1]),int(sys.argv[2])
    for i,p in enumerate(range(2,105)):
        if i%n==k: run(p)
