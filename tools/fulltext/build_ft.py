"""Dựng chỉ mục toàn văn cho Hỏi đáp: web/data/ft/
- Nguồn 1: chữ từng trang PDF Vendor Data (ocr_all.py → <FT>/txt/<id>/<trang>.txt, ảnh bản vẽ <FT>/img/<id>/<trang>.jpg)
- Nguồn 2: chữ OCR các bản vẽ P&ID/PFD (/home/claude/work/ocr/*.json, gom theo dòng) + ảnh cắt 3×3 của web/img/*.png
Ra:
  ft/files.json  {f:[{p, t, n, dm:[[trang đầu, chỉ số doc vendor]], sh: dwg nếu là bản vẽ nhà máy}], img:{"f/pg":1}, N, avgdl}
  ft/c/<k>.json  mảng đoạn [f, pg, text] (CH đoạn/shard)
  ft/i/<xx>.json {term: "id.tf,id.tf…"} (id base36; shard = fnv1a(term) % 256)
  ft/img/<f>/<pg>.jpg (bản vẽ vendor) ; ft/tile/<sheet>/<r><c>.png (P&ID cắt 3×3)
Chạy: python3 tools/fulltext/build_ft.py [thư mục FT=/home/claude/ft]"""
import json, os, re, sys, unicodedata, shutil, subprocess, glob, math
from collections import Counter, defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FT = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/ft"
OCRP = "/home/claude/work/ocr"
OUT = f"{REPO}/web/data/ft"
CH = 250        # đoạn mỗi shard
NS = 256        # số shard chỉ mục
MAXC = 2600     # ký tự tối đa mỗi đoạn

STOP = set(("la cua va cac cho voi trong nao gi bao nhieu the nhu thi co khong duoc mot nhung de den tu tai o "
            "may hay xin biet ve ra vao hoi giup minh ban toi cai nay do nhe a ah nao sao khi what is the of and how "
            "to in for on by with from at as be or an are this that it").split())


def fold(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d")


def words(s):
    return [w for w in re.split(r"[^a-z0-9]+", fold(s)) if w and (len(w) > 1 or w.isdigit())]


def fnv(s):
    h = 0x811C9DC5
    for b in s.encode():
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h % NS


def b36(n):
    s = ""
    while True:
        n, r = divmod(n, 36)
        s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
        if not n:
            return s


def clean(t):
    """bỏ dòng rác OCR (ít chữ/số), gộp khoảng trắng"""
    out = []
    for ln in t.splitlines():
        ln = re.sub(r"\s+", " ", ln).strip()
        if len(ln) < 2:
            continue
        al = sum(ch.isalnum() for ch in ln)
        if al < 2 or al / len(ln) < 0.45:
            continue
        toks = ln.split()
        if len(toks) > 2 and sum(len(x) <= 2 for x in toks) / len(toks) > 0.7 and not re.search(r"\d{2,}", ln):
            continue
        out.append(ln)
    return "\n".join(out)


def split_chunks(t):
    if len(t) <= MAXC:
        return [t]
    parts, cur = [], ""
    for ln in t.split("\n"):
        if cur and len(cur) + len(ln) > MAXC:
            parts.append(cur)
            cur = ""
        cur += ("\n" if cur else "") + ln
    if cur:
        parts.append(cur)
    return parts


def main():
    V = json.load(open(f"{REPO}/web/data/vendor.json"))
    D = json.load(open(f"{REPO}/web/data/data.json"))
    ids = json.load(open(f"{FT}/ids.json"))
    inv = {x["p"]: x for x in json.load(open(f"{FT}/inv.json"))}
    # trang → tài liệu vendor (doc tách từ sách gốc theo bp/bpg; doc là chính file)
    bydoc = defaultdict(list)
    for i, d in enumerate(V["docs"]):
        if d.get("bp"):
            bydoc[d["bp"]].append((d["bpg"], i))
        else:
            bydoc[d["p"]].append((1, i))
    for sub in ("c", "i", "img"):  # ảnh cắt P&ID (tile/) giữ lại, chỉ cắt ô còn thiếu
        shutil.rmtree(f"{OUT}/{sub}", ignore_errors=True)
    os.makedirs(f"{OUT}/c")
    os.makedirs(f"{OUT}/i")
    files, chunks, img = [], [], {}
    for fid, p in sorted(ids.items(), key=lambda x: x[1]):
        d = f"{FT}/txt/{fid}"
        if not os.path.isdir(d):
            continue
        dm = sorted(bydoc.get(p, []))
        title = V["docs"][dm[0][1]]["t"] if len(dm) == 1 else os.path.splitext(os.path.basename(p))[0]
        fi = len(files)
        files.append({"p": p, "t": title, "n": inv.get(p, {}).get("n", 0), "dm": [[a, b] for a, b in dm]})
        for f in sorted(os.listdir(d), key=lambda x: int(x.split(".")[0])):
            pg = int(f.split(".")[0])
            t = clean(open(f"{d}/{f}", errors="ignore").read())
            if len(t) < 25:
                continue
            for part in split_chunks(t):
                chunks.append([fi, pg, part])
            j = f"{FT}/img/{fid}/{pg}.jpg"
            if os.path.exists(j):
                os.makedirs(f"{OUT}/img/{fi}", exist_ok=True)
                shutil.copy(j, f"{OUT}/img/{fi}/{pg}.jpg")
                img[f"{fi}/{pg}"] = 1
    # bản vẽ nhà máy: chữ OCR gom theo dòng + ảnh cắt 3×3
    sheets = {s["id"]: s for s in D["sheets"]}
    for jf in sorted(glob.glob(f"{OCRP}/*.json")):
        j = json.load(open(jf))
        if not isinstance(j, dict) or "words" not in j:
            continue
        sid = j["id"]
        s = sheets.get(sid)
        if not s:
            continue
        ws = [w for w in j["words"] if (w[5] if len(w) > 5 else 99) > 40]
        ws.sort(key=lambda w: (round(w[2] / 0.006), w[1]))
        lines, cur, cy = [], [], None
        for w in ws:
            if cy is not None and abs(w[2] - cy) > 0.004:
                lines.append(cur)
                cur = []
            cur.append(w)
            cy = w[2]
        if cur:
            lines.append(cur)
        txt = "\n".join(" ".join(w[0] for w in sorted(l, key=lambda w: w[1])) for l in lines)
        fi = len(files)
        files.append({"p": "", "t": f"{s['dwg']} {s['title']}", "n": 1, "dm": [], "sh": s["dwg"], "sid": sid})
        for part in split_chunks(clean(txt)):
            chunks.append([fi, 1, part])
    for s in D["sheets"]:
        src = f"{REPO}/web/{s['img']}"
        if not os.path.exists(src):
            continue
        od = f"{OUT}/tile/{s['id']}"
        os.makedirs(od, exist_ok=True)
        W, H = s["w"], s["h"]
        tw, th = math.ceil(W / 3), math.ceil(H / 3)
        for r in range(3):
            for c in range(3):
                if os.path.exists(f"{od}/{r}{c}.png"):
                    continue
                subprocess.run(["convert", src, "-crop", f"{tw}x{th}+{c * tw}+{r * th}", "+repage", "-colors", "16",
                                "-define", "png:compression-level=9", f"{od}/{r}{c}.png"], check=True)
    # chỉ mục
    vocab = defaultdict(list)
    dl = []
    for ci, (fi, pg, t) in enumerate(chunks):
        tw = words(files[fi]["t"])
        c = Counter(w for w in words(t) + tw * 2 if w not in STOP and len(w) <= 24)
        dl.append(sum(c.values()))
        for w, n in c.items():
            vocab[w].append(f"{b36(ci)}.{min(n, 99)}")
    N = len(chunks)
    shard = [dict() for _ in range(NS)]
    dropped = 0
    for w, post in vocab.items():
        if len(post) > N * 0.25:
            dropped += 1
            continue
        shard[fnv(w)][w] = ",".join(post)
    for k, sh in enumerate(shard):
        json.dump(sh, open(f"{OUT}/i/{k:02x}.json", "w"), ensure_ascii=False, separators=(",", ":"))
    for k in range(0, N, CH):
        json.dump(chunks[k:k + CH], open(f"{OUT}/c/{k // CH}.json", "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump({"f": files, "img": img, "N": N, "CH": CH, "NS": NS, "avgdl": sum(dl) / max(N, 1), "dl": [b36(x) for x in dl]},
              open(f"{OUT}/files.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"{len(files)} file, {N} đoạn, {len(vocab) - dropped} từ (bỏ {dropped} từ quá phổ biến), {len(img)} ảnh bản vẽ")


if __name__ == "__main__":
    main()
