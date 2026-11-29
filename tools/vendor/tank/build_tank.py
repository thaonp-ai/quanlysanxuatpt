#!/usr/bin/env python3
"""Danh mục "Vendor Data/Tài Liệu Databook Bồn Chứa X.PT" -> docs.json + sizes.json.

Databook bình/bồn chế tạo theo MR 0811-60 (P/O M0200899-0): 30-V-3001, 30-V-5001/5002, 30-V-7001/7002, 40-V-1001,
30-TK-1004, 30-TK-3001, 50-TK-2001/2002. Tên tài liệu lấy từ index.csv (= "Vendor Data Book(index-MR0811-60).xls").
Thêm bản vẽ R2 của 30-TK-1003, 30-TK-2001 (bồn đáy phẳng, không thuộc databook).
listing.txt (đường dẫn|byte) chỉ gồm PDF; bỏ .dwg, .rar, ảnh hiện trường 30-TK-3001, bản trùng 30tk2001_R2.pdf ở gốc thư mục bản vẽ.
"""
import csv, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
R = "Tài Liệu Databook Bồn Chứa X.PT"
SRC = "Databook MR 0811-60"
G = {"calc": "Tính toán & data sheet", "dw": "Bản vẽ chế tạo", "mf": "Hồ sơ kiểm tra (Inspection book)"}
ITEMS = ["30-V-3001", "30-V-5001", "30-V-5002", "30-V-7001", "30-V-7002", "40-V-1001", "30-TK-1004", "30-TK-3001", "50-TK-2001", "50-TK-2002"]

VI = {"STRENGTH CALCULATION FOR PRESSURE PART": "Tính toán bền phần chịu áp",
      "STRENGTH CALCULATION FOR NON-PRESSURE PART": "Tính toán bền phần không chịu áp (gối đỡ, tai móc, tải gió/động đất)",
      "GENERAL ARRANGEMENT DWG.": "Bản vẽ tổng thể (GA)", "MANHOLE DETAIL": "Chi tiết cửa người (manhole)",
      "NOZZLE DETAIL": "Chi tiết đầu nối (nozzle)", "LOADING DATA": "Dữ liệu tải trọng móng", "TEMPLATE & GAUGE PLATE DETAIL": "Chi tiết dưỡng & tấm gá bu lông móng",
      "PIPE SUPPORT CLIP DETAIL": "Chi tiết tai đỡ ống", "PLATFORM & LADDER CLIP DETAIL": "Chi tiết tai sàn & thang", "INSULATION SUPPORT": "Giá đỡ bảo ôn",
      "LADDER CLIP & LADDER DETAIL": "Chi tiết thang & tai thang", "LADDER DETAIL": "Chi tiết thang", "NAMEPLATE DETAIL": "Chi tiết nhãn thiết bị",
      "WPS & PQR": "Quy trình hàn WPS & PQR", "WELDING MAP": "Sơ đồ mối hàn", "FABRICATION & QUALITY CONTROL PLAN": "Kế hoạch chế tạo & kiểm soát chất lượng (ITP)",
      "VISUAL & DIMENSIONAL INSPECTION PROCEDURE": "Quy trình kiểm tra ngoại quan & kích thước", "RADIOGRAPHIC EXAMINATION PROCEDURE": "Quy trình chụp ảnh phóng xạ (RT)",
      "MAGNETIC PARTICLE EXAMINATION PROCEDURE": "Quy trình kiểm tra từ tính (MT)", "LIQUID PENETRANT EXAMINATION PROCEDURE": "Quy trình kiểm tra thẩm thấu (PT)",
      "HYDRO TEST PROCEDURE": "Quy trình thử thủy lực", "SURFACE CLEANING AND PAINTING PROCEDURE": "Quy trình làm sạch bề mặt & sơn"}


def vi(desc):
    m = re.match(r"(.*?)\s*(\(\d/\d\))?$", desc.strip())
    base, part = m.group(1), m.group(2) or ""
    if base.startswith("PLATFORM & LADDER DETAIL"):
        return ("Chi tiết sàn & thang " + part).strip()
    if re.match(r"SHELL, HEAD & (\w+) SUPPORT DETAIL", base):
        sup = {"SKIRT": "chân váy", "SADDLE": "yên đỡ", "LUG": "tai đỡ", "LEG": "chân đỡ"}[re.match(r"SHELL, HEAD & (\w+)", base).group(1)]
        return f"Chi tiết thân, đáy & {sup}"
    return (VI.get(base, base.title()) + " " + part).strip()


# file → (mã tài liệu, rev, tên) theo index
IDX = {}
for row in csv.reader(open(os.path.join(HERE, "index.csv"), encoding="utf-8", errors="replace")):
    if len(row) >= 7 and row[6].startswith("2098-081160"):
        key = re.sub(r"\.(PDF|DWG)$", "", row[6].upper()).replace("CO1", "C01")
        IDX[key] = (row[3].strip(), row[4].strip(), row[5].strip())

docs, sizes = [], []
for ln in open(os.path.join(HERE, "listing.txt"), encoding="utf-8"):
    p, sz = ln.rstrip("\n").rsplit("|", 1)
    sizes.append([p, int(sz)])
    fn = os.path.basename(p)
    stem = os.path.splitext(fn)[0].upper()
    rel = p[len(R) + 1:]
    if stem in IDX:
        no, rev, desc = IDX[stem]
        tag = next((t for t in ITEMS if no.startswith(t)), None)
        if rel.startswith("Documents"):
            docs.append({"p": p, "t": f"{vi(desc)} – databook bình/bồn MR 0811-60", "g": G["mf"], "tags": ITEMS, "no": f"{no} rev {rev}", "src": SRC, "kb": 0})
            continue
        if "PMFP" in stem:
            tag = "50-TK-2002"
        g = G["calc"] if re.search(r"-C0\d$", no) else G["dw"]
        docs.append({"p": p, "t": f"{vi(desc)} – {tag}", "g": g, "tags": [tag], "no": f"{no} rev {rev}", "src": SRC, "kb": 0})
    elif re.match(r"30TK(1003|2001)_R2", stem):
        tag = "30-TK-" + stem[4:8]
        docs.append({"p": p, "t": f"Bản vẽ tổng thể bồn {tag} (rev R2)", "g": G["dw"], "tags": [tag], "no": "", "src": "Bản vẽ bồn chứa X.PT", "kb": 0})
    else:
        raise SystemExit("chưa xếp: " + p)

json.dump(docs, open(os.path.join(HERE, "docs.json"), "w"), ensure_ascii=False, indent=0)
json.dump(sizes, open(os.path.join(HERE, "sizes.json"), "w"), ensure_ascii=False)
print(len(docs), "tài liệu bồn chứa")
