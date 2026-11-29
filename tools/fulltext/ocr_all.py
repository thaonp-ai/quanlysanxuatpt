"""OCR/trích chữ toàn bộ PDF trong Vendor Data theo trang (có cache, chạy tiếp được).
txt/<id>/<page>.txt ; img/<id>/<page>.jpg cho trang khổ lớn (bản vẽ)."""
import json, os, subprocess, hashlib, sys, re, tempfile
from multiprocessing import Pool
ROOT = "/mnt/user-data/uploads/Vendor Data"
OUT = "/home/claude/ft"
I = json.load(open(f"{OUT}/inv.json"))
pid = lambda p: hashlib.md5(p.encode()).hexdigest()[:12]
def prio(x):
    p = x["p"]
    if p.startswith("HRSG/BOOK") and re.search(r"BOOK(7|8|9|10)\.pdf", p): return 9
    if p.startswith("10GT9001"): return 7
    return 1
def sizes(p):
    o = subprocess.run(["pdfinfo", "-f", "1", "-l", "3000", p], capture_output=True, text=True).stdout
    return [tuple(map(float, m)) for m in re.findall(r"Page\s+\d+ size:\s+([\d.]+) x ([\d.]+)", o)]
def job(a):
    try:
        return job_(a)
    except Exception:
        p, i = a[0], a[1]; d = f"{OUT}/txt/{pid(p)}"; os.makedirs(d, exist_ok=True)
        open(f"{d}/{i}.txt", "w").write("")  # trang lỗi/quá lâu: ghi rỗng để bỏ qua
        return 1
def job_(a):
    p, i, w, h, txt, lang = a
    d = f"{OUT}/txt/{pid(p)}"; f = f"{d}/{i}.txt"
    if os.path.exists(f): return 0
    src = f"{ROOT}/{p}"; big = max(w, h) > 1000
    t = ""
    if txt:
        t = subprocess.run(["pdftotext", "-layout", "-f", str(i), "-l", str(i), src, "-"], capture_output=True, text=True).stdout
    with tempfile.TemporaryDirectory() as td:
        if big or len(t.strip()) < 40:
            dpi = int(150 * 2400 / max(w, h)) + 40 if big else 200
            subprocess.run(["pdftoppm", "-f", str(i), "-l", str(i), "-r", str(dpi), "-gray", src, f"{td}/p"], capture_output=True, timeout=300)
            ims = [x for x in os.listdir(td) if x.endswith(".pgm")]
            if ims:
                im = f"{td}/{ims[0]}"
                if len(t.strip()) < 40:
                    r = subprocess.run(["tesseract", im, "-", "-l", lang, "--psm", "11" if big else "3"], capture_output=True, text=True, timeout=180)
                    t = r.stdout
                if big:
                    os.makedirs(f"{OUT}/img/{pid(p)}", exist_ok=True)
                    subprocess.run(["convert", im, "-resize", "1568x1568>", "-quality", "55", f"{OUT}/img/{pid(p)}/{i}.jpg"], capture_output=True)
    os.makedirs(d, exist_ok=True)
    open(f, "w").write(t)
    return 1
if __name__ == "__main__":
    jobs = []
    for x in sorted(I, key=prio):
        if os.environ.get("ONLY") and not x["p"].startswith(os.environ["ONLY"]): continue
        if prio(x) > int(sys.argv[1] if len(sys.argv) > 1 else 9): continue
        lang = "vie+eng" if "Giáo trình" in x["p"] or re.search(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", x["p"].lower()) else "eng"
        for i, (w, h) in enumerate(sizes(f"{ROOT}/{x['p']}"), 1):
            jobs.append((x["p"], i, w, h, x["txt"], lang))
    json.dump({pid(x["p"]): x["p"] for x in I}, open(f"{OUT}/ids.json", "w"), ensure_ascii=False)
    print(len(jobs), flush=True)
    n = 0
    with Pool(2) as pool:
        for r in pool.imap_unordered(job, jobs, chunksize=4):
            n += 1
            if n % 200 == 0: print(n, flush=True)
    print("done", flush=True)
