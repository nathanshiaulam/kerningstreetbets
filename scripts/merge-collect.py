#!/usr/bin/env python3
"""Merge one saved read of Cozy Market (lists, ids and item pages in a single text file) into the data files.

usage: python3 scripts/merge-collect.py <file>

The file is plain text in sections:
  #ksb 2 <ISO time the read began>
  #crate <key>        then one line per item:  Name|7-day trend %|usual price|listed|sold
  #check <key> <rows> <sum of listed> <sum of sold>     a list whose rows do not add up to this is skipped
  #extra              the same lines, for cash items outside the crates
  #ids                Name|Cozy item id          (only ids not reported before)
  #sales ...          S|id|usual|lowest listed|median listed|highest listed|last sold|n|middle|q1|q3|min|max|
                      minutes covered|minutes since the newest|sales in the last 1 h|6 h|24 h      (mesos as integers)
  #stopped <why>      present when the read ended early; whatever came before it is still merged
  #errors N           then N lines
  #end <ISO time>
Crate lists go through merge-cozy.py, so prices.json, the catalog and the store are updated the same way as a
read typed by hand. Ids are saved on the catalog items; item pages become each item's `sh` record and a row in
the store (data/recent.json, data/history/). A crate list that is not complete is skipped, not half-merged.
"""
import sys, os, re, json, tempfile, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import store
spec = importlib.util.spec_from_file_location("merge_cozy", os.path.join(HERE, "merge-cozy.py")); mc = importlib.util.module_from_spec(spec); spec.loader.exec_module(mc)
SIZES = {"nov18": 50, "blackfriday": 50, "nov4": 50, "halloween": 49, "launch": 50, "founders": 50, "aurora": 26}

def main(path):
    sec, name = {}, None; head = {}; checks = {}
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n").strip()
        if not line: continue
        if line.startswith("#"):
            w = line[1:].split(" ", 1)
            if w[0] == "check": c = w[1].split(); checks[c[0]] = [int(x) for x in c[1:4]]; continue
            name = w[0] if w[0] != "crate" else "crate:" + w[1].strip()
            head[w[0]] = w[1] if len(w) > 1 else ""; sec.setdefault(name, []); continue
        if name: sec[name].append(line)
    if "ksb" not in head or "end" not in head: sys.exit("not a complete read: the #ksb or #end line is missing")
    stamp = head["ksb"].split()[-1][:16] + ":00Z"
    # crate lists
    folder = tempfile.mkdtemp(prefix="cozy-"); whole = 0
    for key, n in SIZES.items():
        if "crate:" + key not in sec: continue                      # this crate was not part of the read
        rows = [l for l in sec["crate:" + key] if re.fullmatch(r"[^|]+\|(-?[\d.]+|—)\|[\d.]+[km]?\|\d+\|\d+", l)]
        if len(rows) != n: print("skipped list", key, "- rows", len(rows), "of", n); continue
        want = checks.get(key); got = [len(rows), sum(int(r.split("|")[3]) for r in rows), sum(int(r.split("|")[4]) for r in rows)]
        if want and want != got: print("skipped list", key, "- its check line says", want, "but the rows add up to", got); continue
        open(os.path.join(folder, key + ".txt"), "w", encoding="utf-8").write("\n".join(rows) + "\n"); whole += 1
    if whole: mc.main(folder, stamp)
    C = json.load(open("data/catalog.json")); P = json.load(open("data/prices.json")); items, pr = C["items"], P["items"]
    byname = {v["n"].lower(): k for k, v in items.items()}
    slugify = lambda s: re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", s.lower()))
    # cash items outside the crates
    extra = {}
    for l in sec.get("extra", []):
        nm, tr, price, listed, sold = l.split("|"); slug = byname.get(nm.lower()) or slugify(nm)
        if slug not in items: items[slug] = {"n": nm, "f": "Cash shop"}; byname[nm.lower()] = slug
        q = pr.setdefault(slug, {}); p = mc.num(price); q.update({"p": p, "t": stamp, "l": int(listed), "sd": int(sold)})
        if tr != "—": q["tr"] = round(float(tr) / 100, 3)
        extra[slug] = (p, int(listed), int(sold))
    # ids
    new_ids = 0
    for l in sec.get("ids", []):
        nm, i = l.rsplit("|", 1); slug = byname.get(nm.lower())
        if slug and items[slug].get("id") != int(i): items[slug]["id"] = int(i); new_ids += 1
    byid = {v["id"]: k for k, v in items.items() if v.get("id")}
    # item pages
    sales, unknown = {}, []
    for l in sec.get("sales", []):
        f = l.split("|")
        if f[0] != "S": continue
        v = [int(x) if x not in ("", "null") else None for x in f[2:]]; slug = byid.get(int(f[1]))
        if not slug: unknown.append(f[1]); continue
        v += [None] * (16 - len(v)); v[5] = v[5] or 0; sales[slug] = v
        usual, low, ask, high, last, n, mid, q1, q3, lo, hi, span = v[:12]
        if n >= 1: pr.setdefault(slug, {})["sh"] = {"t": stamp, "ask": ask, "askLo": low, "hi": high, "last": last, "sold": mid, "q": [q1, q3], "soldLo": lo, "soldHi": hi, "n": n, "span": span}
    if sales: P["soldAt"] = stamp
    json.dump(C, open("data/catalog.json", "w"), separators=(",", ":")); json.dump(P, open("data/prices.json", "w"), separators=(",", ":"))
    if extra: store.record_lists(stamp, extra)
    if sales: store.record_sales(stamp, sales)
    print("READ", stamp, "| lists merged", whole, "of 7 | extra items", len(extra), "| new ids", new_ids, "| item pages", len(sales), "| ids not in catalog", len(unknown))
    if "stopped" in head: print("STOPPED EARLY:", head["stopped"])
    errs = sec.get("errors", [])
    if errs: print("ERRORS", len(errs), "|", "; ".join(errs[:6]))

if __name__ == "__main__":
    main(sys.argv[1])
