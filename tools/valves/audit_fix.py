"""Bổ sung van điều khiển/an toàn còn thiếu sau khi rà soát toàn bộ P&ID (13/12/2026).

Gọi sau apply_valves trong build.py (apply(sheets, tags) -> tags), hoặc chạy thẳng:
    python3 audit_fix.py web/data/data.json

1. bubadd.json: [sheet id, x, y, w, h, tag] — bong bóng van (FV/LV/PV/TV/XV/PCV/PSV/PSE/HV…) đã soát bằng mắt
   trên ảnh cắt; thêm tag mới hoặc thêm vị trí cho tag đã có nhưng chưa có vị trí trên tờ đó.
2. Bảng tag cụm lọc 30-PK-3006 trên PID-061 (TAGGING MATRIX skid 1–9: XV/PSV/PV và van tay SV/HV):
   tạo đủ tag theo quy luật của bảng, vị trí = ô trong bảng (lưới đo từ các ô đã đọc được).
3. Van CMMS chỉ biết bản vẽ (cờ 2) theo thiết bị cha: chọn tờ của thiết bị cha có Unit trùng 2 số đầu của số van
   (ví dụ 30-HV-33106 thuộc Unit 33 → tờ 2539-33, không phải tờ ghi chú 30-PK-3006 của Unit 30).
"""
import json, os, re, sys, collections

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from parse import EQUIP_NAME
except Exception:  # chạy ngoài thư mục tools
    EQUIP_NAME = {}

HERE = os.path.dirname(os.path.abspath(__file__))
DESC = {"XV": "Van on/off (XV)", "PSV": "Van an toàn", "PCV": "Van tự điều áp", "PV": "Van điều khiển áp suất",
        "LV": "Van điều khiển mức", "FV": "Van điều khiển lưu lượng", "TV": "Van điều khiển nhiệt độ",
        "TCV": "Van điều khiển nhiệt độ", "HV": "Van điều khiển tay (HV)", "PSE": "Đĩa phá hủy / thiết bị an toàn áp suất (PSE)",
        "PVSV": "Van thở áp – chân không", "AV": "Van điều khiển (AV)", "BFV": "Van điều khiển lưu lượng",
        "SV": "Van tay (SV)", "LCV": "Van điều khiển mức"}


def matrix61():
    """Ô của hai bảng tag trên PID-061 (2539-33-PID-0031-11 trang 3/4)."""
    out = []
    xa = [0.0952, 0.1281, 0.1611, 0.194, 0.2271, 0.2601, 0.293, 0.3259]          # cột A..H, hàng XV
    xp = [0.0941, 0.1271, 0.1597, 0.1927, 0.2261, 0.259, 0.2916, 0.3246]          # cột A..H, hàng PSV
    for s in range(1, 10):
        y = 0.2015 + 0.0342 * (s - 1)
        for j, X in enumerate("ABCDEFGH"):
            out.append([xa[j], y, 0.0257, 0.0063, f"30-XV-333{s}0{X}"])
            out.append([xp[j], y + 0.0113, 0.0287, 0.0063, f"30-PSV-338{s}0{X}"])
        y2 = 0.2069 + 0.0342 * (s - 1)
        for k, x in zip((1, 2, 3), (0.3595, 0.3896, 0.4198)):
            out.append([x, y2, 0.0222, 0.0063, f"30-XV-333{s}{k}"])
        for k, x in zip((5, 6, 7), (0.4486, 0.4786, 0.5088)):
            out.append([x, y2, 0.0252, 0.0063, f"30-PSV-338{s}{k}"])
        out.append([0.6601, y2, 0.0219, 0.0063, f"30-PV-334{s}3"])
    xs = [0.2619, 0.2949, 0.3278, 0.3594, 0.3895, 0.4196, 0.4498, 0.4799]
    for s in range(1, 10):
        y = 0.6608 + 0.02274 * (s - 1)
        for j, X in enumerate("ABCDEFGH"):
            out.append([xs[j], y, 0.0255, 0.0063, f"30-SV-331{s}0{X}"])
        for k, x in zip((1, 2), (0.5119, 0.542)):
            out.append([x, y, 0.0217, 0.0063, f"30-SV-331{s}{k}"])
        for k, x in zip((1, 2, 3), (0.5714, 0.6005, 0.6307)):
            out.append([x, y, 0.0222, 0.0063, f"30-HV-331{s}{k}"])
    return [["PID-061"] + o for o in out]


# mô tả cho loại thiết bị chưa có trong parse.EQUIP_NAME (hoặc tên riêng theo mã gốc)
EQDESC = {"ME": "Motor quạt", "MK": "Motor máy nén", "MF": "Motor quạt", "MZ": "Motor máy khuấy/trộn", "LA": "Cần xuất/nhập (loading arm)",
          "J": "Ejector", "DS": "Thiết bị", "30-DR-5001": "Máy sấy khí", "30-DR-5002": "Máy sấy khí", "30-E-3001": "Thiết bị trao đổi nhiệt dạng tấm"}


def apply(sheets, tags):
    sidx = {s["id"]: i for i, s in enumerate(sheets)}
    by = {}
    for t in tags:
        al = t.get("a") or []
        for n in [t["t"]] + ([al] if isinstance(al, str) else al):
            by.setdefault(n, t)
    stat = collections.Counter()
    adds = [a + [0] for a in json.load(open(os.path.join(HERE, "bubadd.json")))] + [a + [1] for a in matrix61()]
    # 4. đường ống/thiết bị soát lại (tagadd.json: [sheet, x, y, w, h, tag, grid]) — grid 1 = ô bảng (thay vị trí cũ trên tờ)
    ta = os.path.join(HERE, "tagadd.json")
    if os.path.exists(ta):
        adds += json.load(open(ta))
    # 5. đổi tên tag đọc sai (tagrename.json: {tên cũ: tên đúng}); tên cũ giữ ở "a"
    tr = os.path.join(HERE, "tagrename.json")
    if os.path.exists(tr):
        for old, new in json.load(open(tr)).items():
            t = by.get(old)
            if not t or old == new:
                continue
            if new in by and by[new] is not t:  # trùng tag đã có: gộp vị trí
                by[new]["o"] += [o for o in t["o"] if o not in by[new]["o"]]
                tags.remove(t)
            else:
                t["t"] = new
                al = t.get("a") or []
                t["a"] = ([al] if isinstance(al, str) else al) + [old]
                by[new] = t
                if t["k"] == "line":
                    t["s"] = new.split('"-')[1].split("-")[0]
                    t["d"] = f"Dịch vụ {t['s']}"
            stat["đổi tên"] += 1
    for sid, x, y, w, h, tag, grid in adds:
        if sid not in sidx:
            continue
        si = sidx[sid]
        pos = [si, x, y, w, h]
        t = by.get(tag)
        if t is None:
            if '"-' in tag or re.match(r"^\d+(-\d/\d)?\"", tag):
                sv = tag.split('"-')[1].split("-")[0]
                t = {"t": tag, "k": "line", "s": sv, "d": f"Dịch vụ {sv}", "o": [pos]}
            elif re.match(r"^\d\d-[A-Z]+-\d{4}", tag) and tag.split("-")[1] not in DESC:
                ty = tag.split("-")[1]
                d = EQDESC.get(tag.split("/")[0][:-1] if tag.split("/")[0][-1].isalpha() else tag.split("/")[0]) or EQDESC.get(ty) or EQUIP_NAME.get(ty, "Thiết bị")
                t = {"t": tag, "k": "equipment", "s": ty, "d": d, "o": [pos]}
            else:
                code = tag.split("-")[1]
                t = {"t": tag, "k": "valve", "s": code, "d": DESC.get(code, "Van"), "o": [pos]}
            tags.append(t)
            by[tag] = t
            stat["tag mới"] += 1
            continue
        real = [o for o in t["o"] if not (len(o) > 5 and o[5] == 2)]
        if grid:  # ô bảng đo chính xác: thay mọi vị trí cũ (OCR lệch hàng) trên tờ này
            old = [o for o in real if o[0] == si]
            if len(old) == 1 and abs(old[0][1] - x) < 0.004 and abs(old[0][2] - y) < 0.004:
                continue
            t["o"] = [o for o in real if o[0] != si] + [pos]
            stat["sửa vị trí trong bảng" if old else "thêm vị trí"] += 1
            continue
        if any(o[0] == si and abs(o[1] - x) < 0.03 and abs(o[2] - y) < 0.03 for o in real):
            continue
        t["o"] = real + [pos]  # bỏ vị trí "chỉ biết bản vẽ" khi đã có vị trí thật
        stat["thêm vị trí"] += 1
    # van CMMS cờ 2 theo thiết bị cha: chọn tờ có Unit trùng số van
    for t in tags:
        if not t.get("cm") or not t.get("p") or not t["o"] or not all(len(o) > 5 and o[5] == 2 for o in t["o"]):
            continue
        m = re.search(r"-(\d{5})[A-Z]?$", t["t"]) or re.search(r"[A-Z](\d{5})[A-Z]?$", t["t"])
        p = by.get(t["p"])
        if not m or not p:
            continue
        u = m.group(1)[:2]
        cur = sheets[t["o"][0][0]]["unit"]
        if cur.startswith(u):
            continue
        cnt = collections.Counter(o[0] for o in p["o"] if sheets[o[0]]["unit"].startswith(u) and "PID" in sheets[o[0]]["dwg"])
        if cnt:
            t["o"] = [[cnt.most_common(1)[0][0], 0, 0, 1, 1, 2]]
            stat["đổi tờ theo Unit"] += 1
    print("Rà soát P&ID:", dict(stat), file=sys.stderr)
    return tags


if __name__ == "__main__":
    p = sys.argv[1]
    d = json.load(open(p))
    d["tags"] = sorted(apply(d["sheets"], d["tags"]), key=lambda e: e["t"])
    json.dump(d, open(p, "w"), ensure_ascii=False, separators=(",", ":"))
