/* Hỏi đáp (chatbox) — POST /api/chat {q, history:[{role,content}]}
   1. Phân tích câu hỏi (mô hình, nếu có): viết lại câu hỏi đầy đủ theo ngữ cảnh hội thoại, rút tên tag + từ khóa (cả tiếng Anh).
   2. Trích xuất: tìm theo từng đoạn văn (passage) trong data.json (tag/bản vẽ), tech.json (công nghệ + giáo trình),
      vendor.json (tài liệu vendor) — chấm điểm từ đơn + cụm 2 từ (bỏ dấu) và khớp tên tag; với tag nêu trong câu hỏi
      kéo thêm toàn bộ dữ liệu liên quan: đoạn công nghệ của tag/tag cha, van & thiết bị con, bản vẽ, tài liệu vendor.
   3. Mô hình trả lời đúng trọng tâm chỉ từ các đoạn trích, ghi nguồn [n]; web hiển thị đoạn trích + mở tài liệu.
      - secret ANTHROPIC_API_KEY (Claude, model CHAT_MODEL, mặc định claude-sonnet-5-5), nếu không có thì
      - Workers AI (binding AI, model CHAT_AI_MODEL), nếu không có nữa thì trả các đoạn trích tìm được.
   Giới hạn mỗi tài khoản CHAT_LIMIT câu/ngày (mặc định 150), đếm ở KV "chat:<user>:<ngày>". */

const AI_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast";
let CORPUS = null;

const fold = (s) =>
  String(s ?? "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d");
const nk = (s) => String(s ?? "").toUpperCase().replace(/[^A-Z0-9/]/g, "");
const STOP = new Set(("la cua va cac cho voi trong nao gi bao nhieu the nhu thi co khong duoc mot nhung de den tu tai o " +
  "may hay xin biet ve ra vao hoi giup minh ban toi cai nay do nhe a ah nao sao khi nhu_the what is the of and how").split(" "));
const words = (s) => fold(s).split(/[^a-z0-9]+/).filter((w) => w && (w.length > 1 || /\d/.test(w)));
// từ đơn (bỏ từ dừng) + cụm 2 từ liền nhau (giữ nghĩa "nuoc tho", "mixed bed", "tai sinh")
function toks(s) {
  const w = words(s), out = [];
  for (let i = 0; i < w.length; i++) {
    if (!STOP.has(w[i])) out.push(w[i]);
    if (i + 1 < w.length && !(STOP.has(w[i]) && STOP.has(w[i + 1]))) out.push(w[i] + "_" + w[i + 1]);
  }
  return out;
}

function flat(x, out = []) {
  if (x == null) return out;
  if (typeof x === "string" || typeof x === "number") out.push(String(x));
  else if (Array.isArray(x)) x.forEach((y) => flat(y, out));
  else if (typeof x === "object") Object.values(x).forEach((y) => flat(y, out));
  return out;
}
// một mục công nghệ/giáo trình {h, p, ul, kv, …} → văn bản
function secText(s) {
  if (!s || typeof s !== "object") return flat(s).join(" ");
  const parts = [];
  if (s.p) parts.push(flat(s.p).join(" "));
  if (s.kv) parts.push(s.kv.map((r) => (Array.isArray(r) ? `${r[0]}: ${r.slice(1).join(" ")}` : flat(r).join(" "))).join("; "));
  if (s.ul) parts.push(flat(s.ul).map((x) => "- " + x.replace(/^•\s*/, "")).join("\n"));
  for (const [k, v] of Object.entries(s)) if (!["h", "p", "kv", "ul", "src"].includes(k)) parts.push(flat(v).join(" "));
  return parts.filter(Boolean).join("\n");
}
// cắt văn bản dài thành đoạn ~800 ký tự theo câu/dòng
function chunk(text, n = 800) {
  const out = [];
  let cur = "";
  for (const s of String(text).split(/(?<=[.;!?])\s+|\n+/)) {
    if (cur && cur.length + s.length > n) { out.push(cur); cur = ""; }
    cur += (cur ? " " : "") + s;
    while (cur.length > n * 1.6) { out.push(cur.slice(0, n)); cur = cur.slice(n); }
  }
  if (cur.trim()) out.push(cur);
  return out;
}

async function getJSON(env, origin, p) {
  const r = await env.ASSETS.fetch(new Request(origin + p));
  if (!r.ok) throw new Error("Không đọc được " + p);
  return r.json();
}

async function loadCorpus(env, origin) {
  if (CORPUS) return CORPUS;
  const [D, T, V] = await Promise.all([
    getJSON(env, origin, "/data/data.json"),
    getJSON(env, origin, "/data/tech.json").catch(() => null),
    getJSON(env, origin, "/data/vendor.json").catch(() => null),
  ]);
  const unitName = Object.fromEntries(D.units.map((u) => [u.code, u.name]));
  const items = [], byKey = new Map(), children = new Map();
  // head = dòng mô tả ngắn luôn đi kèm đoạn trích; parts = các đoạn văn để tìm
  const add = (kind, title, head, parts, ref, keys = [], extra = {}) => {
    const it = { kind, title, head, ref, keys, ...extra, ps: [] };
    for (const p of parts) for (const c of chunk(p)) it.ps.push({ t: c });
    if (!it.ps.length) it.ps.push({ t: head });
    items.push(it);
    return it;
  };
  const KIND = { line: "Đường ống", equipment: "Thiết bị", valve: "Van" };
  for (const t of D.tags) {
    const sh = [...new Set(t.o.map((o) => o[0]))].map((i) => D.sheets[i]);
    const units = [...new Set(sh.flatMap((s) => [s.unit, ...(s.also || [])]))];
    const txt = `${KIND[t.k] || t.k} ${t.t}${t.s ? ` (loại ${t.s})` : ""}: ${t.d || ""}${t.p ? `; thuộc thiết bị ${t.p}` : ""}${t.n ? `; ghi chú: ${t.n}` : ""}. ` +
      `Unit ${units.map((u) => `${u} (${unitName[u] || ""})`).join(", ")}. Có trên bản vẽ: ${sh.slice(0, 8).map((s) => `${s.dwg} ${s.title}`).join("; ")}` +
      (t.a ? `. Tên khác/tên cũ: ${t.a.join(", ")}` : "");
    const it = add("tag", t.t, txt, [txt], { type: "tag", t: t.t }, [t.t, ...(t.a || [])], { tag: t, sheets: sh });
    if (t.p) {
      it.pk = nk(t.p);
      (children.get(it.pk) || children.set(it.pk, []).get(it.pk)).push(it);
    }
    for (const k of it.keys) byKey.set(nk(k), it);
  }
  const sheetItem = new Map();
  for (const s of D.sheets) {
    const h = `Bản vẽ ${s.kind || ""} ${s.dwg} – ${s.title}, Unit ${s.unit} (${unitName[s.unit] || ""}).`;
    sheetItem.set(s.dwg, add("sheet", `${s.dwg} ${s.title}`, h, [h], { type: "sheet", dwg: s.dwg }, [s.dwg]));
  }
  for (const u of D.units) add("unit", `Unit ${u.code} – ${u.name}`, `Unit ${u.code}: ${u.name}`, [`Unit ${u.code}: ${u.name}`], { type: "unit", u: u.code, tab: "tag" }, []);
  const techItem = new Map();
  if (T) {
    for (const [u, e] of Object.entries(T.units || {})) {
      if (e.intro) add("tech", `${e.t} – Tổng quan`, e.t, [e.intro], { type: "unit", u, tab: "tech" }, []);
      for (const sec of e.s || []) add("tech", `${e.t} – ${sec.h || ""}`, `${e.t}, mục "${sec.h || ""}"`, [secText(sec)], { type: "unit", u, tab: "tech" }, []);
    }
    const seen = new Map();
    for (const [k, e] of Object.entries(T.tags || {})) {
      const sig = e.t + (e.intro || "").slice(0, 80);
      if (seen.has(sig)) { techItem.set(nk(k), seen.get(sig)); seen.get(sig).keys.push(k); continue; }
      const parts = [e.intro || "", ...(e.s || []).map((s) => `${s.h || ""}: ${secText(s)}`)];
      const it = add("tech", `Công nghệ ${e.t}`, `Mô tả công nghệ ${k} – ${e.t}`, parts, { type: "tech", t: k }, [k]);
      seen.set(sig, it);
      techItem.set(nk(k), it);
    }
    for (const [, g] of Object.entries(T.gt || {})) {
      const u0 = (g.units || [])[0];
      const head = `Giáo trình ${g.no} – ${g.t} (cương vị ${g.cv || ""}, Unit ${(g.units || []).join(", ")})`;
      const toc = (g.toc || []).filter((c) => c[3]);
      const tocOf = (h) => { // file tách của chương khớp tiêu đề mục tóm tắt
        const f = fold(h).replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter((w) => w.length > 2);
        let best = null, bs = 0;
        for (const c of toc) { const ft = fold(c[1]); const s = f.filter((w) => ft.includes(w)).length; if (s > bs) { bs = s; best = c; } }
        return bs >= 2 ? best : null;
      };
      add("gt", `${g.no} – ${g.t}`, head, [flat(g.sum).join(" "), "Điểm chính: " + flat(g.key).join(" ")], { type: "gt", u: u0, p: g.f }, [g.no]);
      for (const s of g.sec || []) {
        const c = tocOf(s.h || "");
        add("gt", `${g.no} – ${s.h || ""}`, `${head}, ${s.h || ""}${c ? ` (trang ${c[2]})` : ""}`, [secText(s)], c ? { type: "doc", p: c[3], u: u0 } : { type: "gt", u: u0, p: g.f }, []);
      }
      for (const c of toc) add("gt", `${g.no} – ${c[1]} (tr. ${c[2]})`, `${head}, mục "${c[1]}" trang ${c[2]}`, [`Mục "${c[1]}" trang ${c[2]}`], { type: "doc", p: c[3] }, [], { toc: 1 });
      if (g.q && g.q.length) add("gt", `${g.no} – Câu hỏi ôn tập`, `${head}, câu hỏi ôn tập`, [g.q.join("\n")], { type: "gt", u: u0, p: g.f }, []);
    }
  }
  const docsOf = new Map(), docIdxOf = new Map();
  if (V) {
    const byDoc = new Map();
    for (const [tag, ids] of Object.entries(V.tags || {})) for (const i of ids) (byDoc.get(i) || byDoc.set(i, []).get(i)).push(tag);
    const docItems = V.docs.map((d, i) => {
      const tags = byDoc.get(i) || [];
      const h = `Tài liệu vendor "${d.t}"${d.no ? ` (số ${d.no})` : ""}, nhóm ${d.g || ""}${d.src ? `, nguồn ${d.src}` : ""}. Thiết bị: ${tags.slice(0, 12).join(", ")}.`;
      return add("doc", d.t, h, [h + ` File: ${d.p}`], { type: "doc", p: d.p }, tags.slice(0, 20));
    });
    for (const [tag, ids] of Object.entries(V.tags || {})) { docsOf.set(nk(tag), ids.map((i) => docItems[i])); docIdxOf.set(nk(tag), ids); }
    docItems.forEach((it, i) => { it.ntag = (byDoc.get(i) || []).length; });
    var docTagN = V.docs.map((_, i) => (byDoc.get(i) || []).length);
  }
  // chỉ mục từ khóa theo đoạn
  const df = new Map();
  let NP = 0;
  for (const it of items) {
    it.nk = it.keys.filter(Boolean).map(nk);
    for (const p of it.ps) {
      p.tk = new Set(toks(it.head + " " + p.t));
      NP++;
      for (const w of p.tk) df.set(w, (df.get(w) || 0) + 1);
    }
  }
  CORPUS = { docTagN: typeof docTagN !== "undefined" ? docTagN : [], items, df, N: NP, updated: D.updated, byKey, children, techItem, docsOf, docIdxOf, sheetItem, vdocs: V ? V.docs : null, sheets: D.sheets };
  return CORPUS;
}

// mã tag gần nhất có đoạn công nghệ / tài liệu: đầy đủ → bỏ A/B cuối → bỏ M của motor → phần trước "/"
function keyChain(t) {
  const k = nk(t), out = [k];
  const noAB = k.replace(/(\d)[A-Z]$/, "$1");
  out.push(noAB, k.replace(/\/M([A-Z]+\d*)[A-Z]?$/, "/$1"), noAB.replace(/(\d+)-?MP-?/, "$1P"), k.split("/")[0], noAB.split("/")[0]);
  return [...new Set(out)];
}
const tagRe = /[A-Z0-9][A-Z0-9/".\-]*\d[A-Z0-9/"\-]*/g;
const tagsIn = (s) => (String(s).toUpperCase().match(tagRe) || []).map(nk).filter((x) => x.length >= 4 && /[A-Z]/.test(x));

function search(C, q, tagq, kwExtra = "") {
  const qt = [...new Set(toks(q + " " + kwExtra))];
  const idf = (w) => Math.log(1 + C.N / (C.df.get(w) || 1)) * (w.includes("_") ? 1.6 : 1);
  const res = new Map();
  const askQ = /cau hoi|on tap|kiem tra/.test(fold(q));
  for (const it of C.items) {
    // điểm đoạn văn tốt nhất
    let best = 0, bp = null, second = 0;
    for (const p of it.ps) {
      let s = 0;
      for (const w of qt) if (p.tk.has(w)) s += idf(w);
      if (s > best) { second = best; best = s; bp = p; } else if (s > second) second = s;
    }
    let s = best + 0.3 * second;
    const W = { tag: 40, tech: 34, sheet: 30, gt: 10, doc: 9, unit: 10 }[it.kind] || 10;
    for (const t of tagq) {
      let b = 0;
      for (const k of it.nk) {
        if (k === t) b = Math.max(b, W);
        else if (k.startsWith(t) && /^[A-Z]?$/.test(k.slice(t.length))) b = Math.max(b, W * 0.7);
        else if (t.startsWith(k) && k.length >= 6 && /^[A-Z/]/.test(t.slice(k.length))) b = Math.max(b, W * 0.6);
        else if (t.length >= 6 && k.includes(t)) b = Math.max(b, W * 0.3);
      }
      if (it.pk && it.pk === t) b = Math.max(b, 6);
      if (!b && t.length >= 5) for (const p of it.ps) if (nk(p.t).includes(t)) { b = 6; bp = bp && best ? bp : p; break; }
      s += b;
      if (b >= W * 0.6) it._hit = 1;
    }
    if (s > 0) {
      if (it.kind === "tech" || it.kind === "gt") s *= 1.25;
      if (it.toc) s *= 0.6;
      if (!askQ && /Câu hỏi ôn tập$/.test(it.title)) s *= 0.4;
      res.set(it, { s, p: bp || it.ps[0], hit: it._hit });
      it._hit = 0;
    }
  }
  return res;
}

// kéo toàn bộ dữ liệu gắn với tag nêu trong câu hỏi
function expand(C, res, tagq, q = "") {
  const wantKids = /\bvan\b|tag con|thiet bi con|valve/.test(fold(q));
  const bump = (it, s, p) => {
    if (!it) return;
    const r = res.get(it);
    if (!r || r.s < s) res.set(it, { s, p: (r && r.p) || p || it.ps[0], hit: 1 });
  };
  const lead = (it) => { const r = res.get(it); if (r) r.s += 100; }; // dữ liệu chính của tag được hỏi lên đầu
  const synth = [];
  for (const t of tagq) {
    let it = C.byKey.get(t);
    if (!it) for (const k of keyChain(t).slice(1)) if ((it = C.byKey.get(k))) break;
    const base = it ? nk(it.tag.t) : t;
    if (it) {
      bump(it, 60);
      lead(it);
      for (const s of it.sheets.slice(0, 3)) bump(C.sheetItem.get(s.dwg), 22);
      if (it.pk) bump(C.byKey.get(it.pk), 24);
    }
    for (const k of keyChain(base)) {
      const ti = C.techItem.get(k);
      if (ti) { bump(ti, k === base ? 55 : 45); lead(ti); break; }
    }
    if (it && it.pk) for (const k of keyChain(it.pk)) { const ti = C.techItem.get(k); if (ti) { bump(ti, 30); break; } }
    for (const k of keyChain(base)) {
      const ds = C.docsOf.get(k);
      if (ds) {
        // tài liệu riêng của thiết bị và khớp từ khóa câu hỏi lên trước tài liệu chung (gắn cho nhiều thiết bị)
        const qt = new Set(toks(q));
        const rank = (d) => (d.ntag <= 3 ? 3 : 0) + [...toks(d.head)].filter((w) => qt.has(w)).length;
        const sorted = ds.map((d, i) => [d, rank(d) - i * 0.01]).sort((a, b) => b[1] - a[1]).map((x) => x[0]);
        sorted.slice(0, 8).forEach((d, i) => bump(d, 36 - 3 * i));
        if (ds.length > 3) {
          const by = {};
          for (const d of ds) (by[d.head.match(/nhóm ([^,.]*)/)?.[1] || "Khác"] ||= []).push(d.title);
          synth.push({ kind: "doc", title: `Danh mục tài liệu vendor của ${it ? it.tag.t : t} (${ds.length})`, keys: [base], ref: { type: "tag", t: it ? it.tag.t : t },
            head: "Danh mục tài liệu vendor theo nhóm", ps: [{ t: Object.entries(by).map(([g, l]) => `${g}: ${l.join("; ")}`).join(". ") }], s: 30 });
        }
        break;
      }
    }
    const ch = C.children.get(base) || [];
    if (ch.length) {
      const by = {};
      for (const c of ch) (by[c.tag.s || c.tag.k] ||= []).push(c.tag.t);
      const txt = `${ch.length} tag con/van thuộc thiết bị ${it ? it.tag.t : t}: ` +
        Object.entries(by).map(([s, l]) => `${s} (${l.length}): ${l.slice(0, 40).join(", ")}${l.length > 40 ? "…" : ""}`).join(". ");
      synth.push({ kind: "tag", title: `Van & tag con của ${it ? it.tag.t : t}`, head: txt, ps: [{ t: txt }], ref: { type: "tag", t: it ? it.tag.t : t }, s: wantKids ? 58 : 26 });
    }
  }
  for (const x of synth) res.set(x, { s: x.s, p: x.ps[0], hit: 1 });
}

function pick(res, limit) {
  if ([...res.values()].some((r) => r.hit)) for (const [it, r] of res) if (it.kind === "tag" && !r.hit) r.s *= 0.25;
  const all = [...res.entries()].sort((a, b) => b[1].s - a[1].s);
  const top = all.length ? all[0][1].s : 0;
  const out = [], seen = new Set(), perKind = {};
  const cap = { tag: 12, doc: 8, sheet: 5, gt: 8, tech: 10, unit: 2 };
  for (const [it, r] of all) {
    if (r.s < top * 0.12) break; // bỏ kết quả quá yếu so với kết quả tốt nhất
    if (seen.has(it.title) || (perKind[it.kind] || 0) >= (cap[it.kind] || 8)) continue;
    seen.add(it.title);
    perKind[it.kind] = (perKind[it.kind] || 0) + 1;
    out.push({ it, ...r });
    if (out.length >= limit) break;
  }
  return out;
}

// đoạn trích gửi cho mô hình: đoạn khớp nhất (+ đoạn kế nếu ngắn); công nghệ/giáo trình lấy thêm đoạn khớp thứ 2
function excerpt(h, qt, max) {
  const it = h.it;
  if (it.ps.length === 1) return it.ps[0].t.slice(0, max);
  const sc = it.ps.map((p, i) => [qt.reduce((s, w) => s + (p.tk && p.tk.has(w) ? 1 : 0), 0), i]).sort((a, b) => b[0] - a[0]);
  const idx = new Set([it.ps.indexOf(h.p) >= 0 ? it.ps.indexOf(h.p) : sc[0][1]]);
  if (it.ps[0] && it.kind === "tech") idx.add(0); // phần mở đầu (đường đi, chức năng)
  for (const [s, i] of sc) { if (idx.size >= 3) break; if (s > 0) idx.add(i); }
  let txt = "";
  for (const i of [...idx].sort((a, b) => a - b)) { const t = it.ps[i].t; if (txt.length + t.length > max) break; txt += (txt ? "\n…\n" : "") + t; }
  return txt || it.ps[0].t.slice(0, max);
}

/* ---- Toàn văn tài liệu (web/data/ft, dựng bằng tools/fulltext/build_ft.py) ---- */
let FT = null;
const FTI = new Map(), FTC = new Map();
function fnv(s) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(s)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h;
}
async function ftMeta(env, origin, C) {
  if (FT !== null) return FT;
  try {
    FT = await getJSON(env, origin, "/data/ft/files.json");
    FT.dln = FT.dl.map((x) => parseInt(x, 36));
    FT.docFile = new Map(); // chỉ số doc vendor → [file]
    FT.f.forEach((f, i) => f.dm.forEach(([, d]) => (FT.docFile.get(d) || FT.docFile.set(d, []).get(d)).push(i)));
    FT.sheetFile = new Map(FT.f.map((f, i) => [f.sh, i]).filter((x) => x[0]));
  } catch { FT = false; }
  return FT;
}
async function ftShard(env, origin, k) {
  if (!FTI.has(k)) FTI.set(k, getJSON(env, origin, `/data/ft/i/${k.toString(16).padStart(2, "0")}.json`).catch(() => ({})));
  return FTI.get(k);
}
async function ftChunks(env, origin, k) {
  if (!FTC.has(k)) FTC.set(k, getJSON(env, origin, `/data/ft/c/${k}.json`).catch(() => []));
  return FTC.get(k);
}
// trang trong file → tài liệu vendor chứa trang đó
function ftDoc(C, f, pg) {
  let best = null;
  for (const [a, d] of f.dm) if (a <= pg && (!best || a >= best[0])) best = [a, d];
  if (!best || !C.vdocs) return { t: f.t, p: f.p, pg };
  const d = C.vdocs[best[1]];
  return d.bp ? { t: d.t, p: d.p, pg: pg - best[0] + 1, no: d.no, bp: d.bp, bpg: pg } : { t: d.t, p: d.p, pg, no: d.no };
}
async function ftSearch(env, origin, C, text, tagq, tagHits, k = 10) {
  const F = await ftMeta(env, origin, C);
  if (!F) return [];
  const terms = [...new Set(words(text).filter((w) => !STOP.has(w) && w.length <= 24))].slice(0, 40);
  if (!terms.length) return [];
  const shards = await Promise.all(terms.map((t) => ftShard(env, origin, fnv(t) % F.NS)));
  // file gắn với tag được hỏi (tài liệu vendor của tag, bản vẽ có tag) được ưu tiên
  const boost = new Map();
  for (const t of tagq) for (const kk of keyChain(t)) {
    const ds = C.docIdxOf.get(kk);
    if (ds) { ds.forEach((d) => (F.docFile.get(d) || []).forEach((fi) => boost.set(fi, Math.max(boost.get(fi) || 0, (C.docTagN[d] || 1) <= 3 ? 2 : 1.1)))); break; }
  }
  for (const it of tagHits) for (const s of it.sheets || []) { const fi = F.sheetFile.get(s.dwg); if (fi != null) boost.set(fi, 1.5); }
  const needles = [...new Set(tagq.flatMap((t) => {
    const z = fold(t).replace(/[^a-z0-9]/g, "");
    const m = fold(t).match(/(\d{3,})[a-z]?\b(?!.*\d{3,})/);
    return [z, m && m[1].length >= 4 ? m[1] : null].filter(Boolean);
  }))];
  const sc = new Map(), hit = new Map();
  const k1 = 1.2, b = 0.6;
  terms.forEach((t, i) => {
    const post = shards[i][t];
    if (!post) return;
    const ps = post.split(",");
    const idf = Math.log(1 + (F.N - ps.length + 0.5) / (ps.length + 0.5)) * (/^\d+$/.test(t) ? 0.7 : 1);
    for (const e of ps) {
      const [id36, tf36] = e.split(".");
      const id = parseInt(id36, 36), tf = +tf36;
      const dl = F.dln[id] || F.avgdl;
      sc.set(id, (sc.get(id) || 0) + idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + (b * dl) / F.avgdl)));
      hit.set(id, (hit.get(id) || 0) + 1);
    }
  });
  const cand = [...sc.entries()].map(([id, s]) => [id, s * (0.4 + hit.get(id) / terms.length)]).sort((a, c) => c[1] - a[1]).slice(0, 150);
  if (!cand.length) return [];
  const rows = await Promise.all([...new Set(cand.map(([id]) => Math.floor(id / F.CH)))].map(async (sh) => [sh, await ftChunks(env, origin, sh)]));
  const store = new Map(rows);
  const out = [], perFile = {};
  const scored = cand.map(([id, s]) => {
    const r = (store.get(Math.floor(id / F.CH)) || [])[id % F.CH];
    if (!r) return null;
    const bf = boost.get(r[0]);
    // hỏi về tag: trang của file không gắn với tag phải nhắc tới tag (hoặc số tag), nếu không thì bỏ
    if (!bf && needles.length) {
      const z = fold(r[2] + " " + (F.f[r[0]].t || "")).replace(/[^a-z0-9]/g, "");
      if (!needles.some((n) => z.includes(n))) return null;
    }
    // tên tài liệu (bản vẽ tách) chứa từ khóa → ưu tiên, ví dụ "Main Stack Assembly" khi hỏi ống khói/stack
    const f0 = F.f[r[0]], dt = f0.sh ? "" : ftDoc(C, f0, r[1]).t || "";
    const tw = new Set(words(dt)), tm = terms.filter((t) => tw.has(t)).length;
    return { id, s: s * (bf || (boost.size ? 0.5 : 1)) * (1 + 0.5 * Math.min(tm, 2)), fi: r[0], pg: r[1], t: r[2] };
  }).filter(Boolean).sort((a, c) => c.s - a.s);
  const top = scored.length ? scored[0].s : 0;
  for (const h of scored) {
    // ≤3 trang mỗi tài liệu (sách gộp tính theo tài liệu tách), ≤6 trang mỗi file
    const dk = h.fi + ":" + (F.f[h.fi].sh ? "" : ftDoc(C, F.f[h.fi], h.pg).p);
    if (h.s < top * (F.img[`${h.fi}/${h.pg}`] ? 0.25 : 0.4) || (perFile[dk] || 0) >= 3 || (perFile[h.fi] || 0) >= 6) continue;
    perFile[dk] = (perFile[dk] || 0) + 1;
    perFile[h.fi] = (perFile[h.fi] || 0) + 1;
    out.push(h);
    if (out.length >= k) break;
  }
  return out.map((h) => {
    const f = F.f[h.fi];
    const img = F.img[`${h.fi}/${h.pg}`] ? `/data/ft/img/${h.fi}/${h.pg}.jpg` : null;
    if (f.sh) return { kind: "sheet", title: `Bản vẽ ${f.t} (chữ đọc trên bản vẽ)`, ref: { type: "sheet", dwg: f.sh }, text: h.t, s: h.s };
    const d = ftDoc(C, f, h.pg);
    const title = `${d.t}${d.no ? ` (${d.no})` : ""} – trang ${d.pg}${d.bp ? ` (sách gốc ${d.bp.split("/").pop()} tr. ${d.bpg})` : ""}`;
    return { kind: "page", title, ref: { type: "doc", p: d.p }, text: h.t, s: h.s, img };
  });
}
// đoạn chữ dày từ khóa nhất (OCR dài) — tối đa max ký tự
function window_(t, terms, max) {
  if (t.length <= max) return t;
  const lw = fold(t);
  let best = 0, bi = 0;
  for (let i = 0; i < lw.length; i += 200) {
    const seg = lw.slice(i, i + max);
    const s = terms.reduce((a, w) => a + (seg.includes(w) ? 1 : 0), 0);
    if (s > best) { best = s; bi = i; }
  }
  return (bi ? "…" : "") + t.slice(bi, bi + max) + (bi + max < t.length ? "…" : "");
}
// ảnh → base64 cho Claude
async function imgB64(env, origin, path) {
  const r = await env.ASSETS.fetch(new Request(origin + path));
  if (!r.ok) return null;
  const u = new Uint8Array(await r.arrayBuffer());
  let s = "";
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
  return { type: "image", source: { type: "base64", media_type: path.endsWith(".png") ? "image/png" : "image/jpeg", data: btoa(s) } };
}
// ô cắt 3×3 của bản vẽ chứa vị trí đầu tiên của tag
function tagTile(C, it) {
  const o = it.tag && it.tag.o && it.tag.o.find((x) => !x[5]);
  const s = o && C.sheets[o[0]];
  if (!s) return null;
  const r = Math.min(2, Math.floor((o[2] + o[4] / 2) * 3)), c = Math.min(2, Math.floor((o[1] + o[3] / 2) * 3));
  return `/data/ft/tile/${s.id}/${r}${c}.png`;
}

const SYSTEM = `Bạn là trợ lý tra cứu kỹ thuật của Xưởng Phụ Trợ, Nhà máy Đạm Phú Mỹ. Người hỏi là kỹ sư/vận hành viên.
Bạn được cung cấp các ĐOẠN TRÍCH đã được trích xuất từ dữ liệu của web: danh mục tag/bản vẽ P&ID, mô tả công nghệ, giáo trình cương vị, danh mục tài liệu vendor, và NỘI DUNG CÁC TRANG TÀI LIỆU VENDOR / BẢN VẼ (chữ đọc bằng OCR từ bản scan), có thể kèm ẢNH bản vẽ. Cách trả lời:
1. Câu đầu tiên trả lời thẳng vào câu hỏi (ví dụ: tag nằm ở bản vẽ nào, bơm đẩy đi đâu, giá trị thông số là bao nhiêu).
2. Sau đó bổ sung chi tiết, tổng hợp từ TẤT CẢ đoạn trích có liên quan — không bỏ sót số liệu, điều kiện, liên động, thứ tự bước nếu câu hỏi cần. Bỏ qua đoạn trích không liên quan trực tiếp tới câu hỏi; không kể lan man về thiết bị khác.
3. Mỗi ý ghi nguồn bằng số trong ngoặc vuông ngay sau ý, ví dụ [2] hoặc [1][4]; chỉ dùng số có trong danh sách. Không liệt kê lại danh sách nguồn ở cuối (giao diện tự hiển thị tài liệu kèm theo).
4. Chỉ dùng thông tin trong đoạn trích. Không bịa số liệu. Nếu đoạn trích không đủ để trả lời, nói rõ phần nào chưa có trong dữ liệu và gợi ý tài liệu nên mở (theo số nguồn) hoặc cách hỏi khác.
5. Viết tiếng Việt, ngắn gọn, dùng gạch đầu dòng "- " khi liệt kê, in đậm **…** tag hoặc giá trị chính. Viết đúng tên tag như trong đoạn trích.
6. Chữ OCR trên bản vẽ có thể đọc sai ký hiệu: Ø (đường kính) thường thành $, @, ¢, 9 hoặc 0 đứng trước số; O↔0, l↔1, S↔5. Khi có ảnh bản vẽ, đọc kỹ ảnh để xác nhận kích thước, cao độ (+30000 = EL. 30.000 mm), độ dày (THK), ghi chú; nói rõ giá trị đọc từ bản vẽ nào, trang nào. Bản vẽ ghi đơn vị mm trừ khi ghi khác. Nếu ảnh/OCR không đủ rõ, nói mức độ chắc chắn và đề nghị mở bản vẽ gốc.
7. Với câu hỏi về thao tác vận hành, nhắc ngắn gọn ở cuối: làm theo quy trình vận hành hiện hành.`;

const PLAN = `Bạn phân tích câu hỏi tra cứu kỹ thuật (nhà máy đạm, xưởng phụ trợ: nước thô, khử khoáng, nước làm mát, lò hơi, tuabin khí, khí nén, nitơ, NH3, đuốc, xử lý nước thải).
Trả về DUY NHẤT một JSON: {"q": "câu hỏi viết lại đầy đủ, tự chứa (thay đại từ/ý lược bằng tag hoặc thiết bị nói ở các lượt trước)", "tags": ["tên tag nhắc tới, ví dụ 30-P-2001A"], "kw": ["5–12 từ khóa tìm kiếm: từ tiếng Việt quan trọng, từ đồng nghĩa và thuật ngữ tiếng Anh tương ứng"]}`;

async function callLLM(env, system, msgs, maxTok, small) {
  if (env.ANTHROPIC_API_KEY) {
    const model = small ? env.CHAT_PLAN_MODEL || "claude-haiku-5-5" : env.CHAT_MODEL || "claude-sonnet-5-5";
    const r = await fetch("https://api.anthropic.com/v1/messages", {
      method: "POST",
      headers: { "content-type": "application/json", "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01" },
      body: JSON.stringify({ model, max_tokens: maxTok, system, messages: msgs }),
    });
    const j = await r.json();
    if (!r.ok) throw new Error((j.error && j.error.message) || "Lỗi gọi Claude API");
    return { text: (j.content || []).filter((c) => c.type === "text").map((c) => c.text).join("\n"), engine: "claude" };
  }
  if (env.AI) {
    const m2 = msgs.map((m) => ({ role: m.role, content: typeof m.content === "string" ? m.content : m.content.filter((c) => c.type === "text").map((c) => c.text).join("\n") }));
    const r = await env.AI.run(env.CHAT_AI_MODEL || AI_MODEL, { messages: [{ role: "system", content: system }, ...m2], max_tokens: maxTok });
    return { text: r.response || "", engine: "workers-ai" };
  }
  return null;
}

async function plan(env, q, hist) {
  try {
    const conv = hist.slice(-4).map((m) => `${m.role === "user" ? "Hỏi" : "Đáp"}: ${m.content.slice(0, 400)}`).join("\n");
    const r = await callLLM(env, PLAN, [{ role: "user", content: (conv ? `Hội thoại trước:\n${conv}\n\n` : "") + `Câu hỏi mới: ${q}` }], 300, true);
    const m = r && r.text.match(/\{[\s\S]*\}/);
    if (!m) return null;
    const j = JSON.parse(m[0]);
    return { q: String(j.q || ""), tags: (j.tags || []).map(String), kw: (j.kw || []).map(String) };
  } catch { return null; }
}

export async function handleChat(req, env, me, url) {
  if (req.method !== "POST") return Response.json({ error: "Chỉ hỗ trợ POST" }, { status: 405 });
  let body;
  try { body = await req.json(); } catch { return Response.json({ error: "Dữ liệu không hợp lệ" }, { status: 400 }); }
  const q = String(body.q || "").trim().slice(0, 600);
  if (!q) return Response.json({ error: "Chưa có câu hỏi" }, { status: 400 });
  const hist = (Array.isArray(body.history) ? body.history : []).slice(-6)
    .filter((m) => m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string")
    .map((m) => ({ role: m.role, content: m.content.slice(0, 1500) }));

  const day = new Date(Date.now() + 7 * 3600e3).toISOString().slice(0, 10);
  const ck = `chat:${me.u}:${day}`, lim = +(env.CHAT_LIMIT || 150);
  const used = +((await env.EDITS.get(ck)) || 0);
  if (used >= lim) return Response.json({ error: `Bạn đã hỏi ${lim} câu hôm nay, hãy thử lại vào ngày mai.` }, { status: 429 });
  await env.EDITS.put(ck, String(used + 1), { expirationTtl: 2 * 86400 });

  const [C, P] = await Promise.all([loadCorpus(env, url.origin), plan(env, q, hist)]);
  const q2 = (P && P.q) || q;
  let tagq = [...new Set([...tagsIn(q), ...tagsIn(q2), ...(P ? P.tags.flatMap(tagsIn) : [])])];
  const kw = P ? P.kw.join(" ") : "";
  let res = search(C, q2 === q ? q : q + " " + q2, tagq, kw);
  // câu hỏi nối tiếp không có từ khóa riêng (khi không có bước phân tích): dùng thêm câu hỏi trước
  const lastUser = [...hist].reverse().find((m) => m.role === "user");
  if (!P && lastUser && (res.size < 6 || !tagq.length) && q.length < 60) {
    const tq2 = tagq.length ? tagq : tagsIn(lastUser.content);
    const r2 = search(C, lastUser.content + " " + q, tq2);
    for (const [it, r] of r2) if (!res.has(it)) res.set(it, { s: r.s * 0.6, p: r.p });
    if (!tagq.length) tagq = tq2;
  }
  expand(C, res, tagq, q + " " + q2);
  const tagHits = tagq.map((t) => C.byKey.get(t) || keyChain(t).map((k) => C.byKey.get(k)).find(Boolean)).filter(Boolean);
  const [hits, fth] = await Promise.all([
    Promise.resolve(pick(res, 26)),
    ftSearch(env, url.origin, C, `${q} ${q2 !== q ? q2 : ""} ${kw}`, tagq, tagHits, env.ANTHROPIC_API_KEY ? 10 : 6),
  ]);
  const qt = [...new Set(toks(q2 + " " + kw))];
  const terms = [...new Set(words(`${q2} ${kw}`).filter((w) => !STOP.has(w)))];
  const items = [];
  // dữ liệu khớp đúng tag (tối đa 6) → trang tài liệu/bản vẽ đọc được (toàn văn) → phần còn lại
  const lead = hits.filter((h) => h.hit).slice(0, 6);
  if (!lead.length) lead.push(...hits.slice(0, 2));
  lead.forEach((h) => items.push({ h }));
  fth.forEach((f) => items.push({ f }));
  hits.filter((h) => !lead.includes(h)).forEach((h) => items.push({ h }));
  const useImg = !!env.ANTHROPIC_API_KEY;
  let budget = env.ANTHROPIC_API_KEY ? 40000 : 15000;
  const ctx = [], sources = [], imgs = [];
  for (const x of items) {
    const n = sources.length + 1;
    let src, s;
    if (x.h) {
      const h = x.h;
      const t = excerpt(h, qt, h.it.kind === "tech" || h.it.kind === "gt" ? 2400 : 900);
      s = `[${n}] (${h.it.kind}) ${h.it.title}\n${h.it.head !== t ? h.it.head + "\n" : ""}${t}`;
      src = { n, label: h.it.title, kind: h.it.kind, ref: h.it.ref, x: t.slice(0, 1500) };
      if (h.it.kind === "tag" && h.it.tag && tagHits.includes(h.it)) {
        const tile = tagTile(C, h.it);
        if (tile) { src.img = tile; if (useImg && imgs.length < 4) imgs.push([n, tile, `vùng bản vẽ P&ID quanh tag ${h.it.tag.t}`]); }
      }
    } else {
      const f = x.f;
      let t = window_(f.text, terms, f.img ? 1800 : 2200);
      if (f.img || f.kind === "sheet") t = t.replace(/\n+/g, " · "); // chữ OCR bản vẽ: gộp thành một dòng
      s = `[${n}] (${f.kind === "page" ? "trang tài liệu" : "chữ trên bản vẽ"}) ${f.title}\n${t}`;
      src = { n, label: f.title, kind: f.kind, ref: f.ref, x: t.slice(0, 1500), img: f.img || undefined };
      if (f.img && useImg && imgs.length < 4) imgs.push([n, f.img, `ảnh bản vẽ ${f.title}`]);
    }
    if (budget - s.length < 0 && ctx.length >= 6) break;
    budget -= s.length;
    ctx.push(s);
    sources.push(src);
  }
  const prompt = `ĐOẠN TRÍCH (dữ liệu web cập nhật ${C.updated}):\n\n${ctx.join("\n\n") || "(không tìm thấy đoạn nào khớp)"}\n\n` +
    (imgs.length ? `ẢNH KÈM THEO: ${imgs.map(([n, , d]) => `ảnh của nguồn [${n}] – ${d}`).join("; ")}.\n\n` : "") +
    `CÂU HỎI: ${q}${q2 !== q ? `\n(hiểu là: ${q2})` : ""}`;
  let content = prompt;
  if (imgs.length) {
    const blocks = (await Promise.all(imgs.map(([n, p]) => imgB64(env, url.origin, p).catch(() => null)))).map((b, i) => b && [b, imgs[i]]).filter(Boolean);
    if (blocks.length) content = [...blocks.flatMap(([b, [n, , d]]) => [{ type: "text", text: `Ảnh nguồn [${n}] – ${d}:` }, b]), { type: "text", text: prompt }];
  }
  let ans = null, err = null;
  try { ans = await callLLM(env, SYSTEM, [...hist, { role: "user", content }], 2000); } catch (e) { err = String(e.message || e); }
  if (!ans || !ans.text.trim()) {
    const text = sources.length
      ? (err ? `Không gọi được mô hình trả lời (${err}). ` : "Chưa bật mô hình trả lời, ") + "đây là các đoạn trích tìm được trong dữ liệu:\n" +
        sources.slice(0, 8).map((s) => `- **${s.label}** [${s.n}]: ${s.x.replace(/\s+/g, " ").slice(0, 220)}`).join("\n")
      : "Chưa tìm thấy thông tin phù hợp trong dữ liệu của web. Hãy thử ghi tên tag (ví dụ 30-P-2001A) hoặc từ khóa khác.";
    return Response.json({ answer: text, sources, engine: "search", q2 });
  }
  return Response.json({ answer: ans.text.trim(), sources, engine: ans.engine, q2 });
}
