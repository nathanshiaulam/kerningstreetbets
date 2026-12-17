#!/usr/bin/env python3
"""Puts a crate's items into the catalog: which crate, the drop rate, the slot and the last day of sale.

  python3 scripts/add-crate.py "DEC 2" --name "Dec 2 crate" --start 2026-12-02 --end 2026-12-15 crates/dec-2.txt

The file has one item a line, "Name | slot | rate" (the slot may be left empty), with the rates Nexon publishes
for the crate. Items the price jobs already added by name are matched and filled in; the rest are added, and
get a price and a scanner signature on the next runs of those jobs. --end is the last day of sale in Pacific
time (a crate that leaves at 7:59 AM UTC on the 16th ends on the 15th). Run it again to correct a line.
"""
import argparse, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); CATALOG = os.path.join(ROOT, "data", "catalog.json")
norm = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
slugify = lambda s: re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", s.lower()))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("label"); ap.add_argument("file")
    ap.add_argument("--name"); ap.add_argument("--start"); ap.add_argument("--end", required=True)
    a = ap.parse_args(); label = a.label.upper()
    rows = []
    for line in open(a.file, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"): continue
        f = [x.strip() for x in line.split("|")]
        if len(f) < 2: sys.exit("Not 'Name | slot | rate': " + line)
        name, slot, rate = (f[0], f[1], f[2]) if len(f) > 2 else (f[0], "", f[1])
        if not re.fullmatch(r"\d+(\.\d+)?%", rate): sys.exit("The rate should look like 2.5%: " + line)
        rows.append((name, slot, rate))
    total = sum(float(r[2][:-1]) for r in rows)
    if abs(total - 100) > 0.01: sys.exit("The rates add up to %.2f%%, not 100%%. Nothing was changed." % total)
    C = json.load(open(CATALOG)); items = C["items"]; by = {}
    for slug, c in items.items(): by.setdefault(norm(c["n"]), []).append(slug)
    filled, added, other = 0, 0, []
    for name, slot, rate in rows:
        slugs = [s for s in by.get(norm(name), []) if not items[s].get("k")]
        mine = [s for s in slugs if items[s].get("c") in (None, label)]
        if slugs and not mine: other.append("%s (already in %s)" % (name, items[slugs[0]].get("c"))); continue
        if mine: filled += 1                                   # a men's and a women's version share a name: both are the crate's
        else:
            slug = slugify(name)
            if slug in items: slug += "-" + slugify(label)
            items[slug] = {"n": name}; added += 1; mine = [slug]
        for slug in mine:
            c = items[slug]; c.update({"c": label, "r": rate, "e": a.end})
            if slot: c["f"] = slot
    C.setdefault("crates", {})[label] = {"name": a.name or label.title() + " crate", "start": a.start, "end": a.end}
    json.dump(C, open(CATALOG, "w"), separators=(",", ":"))
    print("%s: %d items, %d already in the catalog and filled in, %d added" % (label, len(rows), filled, added))
    if other: print("left alone, the name belongs to another crate:", "; ".join(other))

if __name__ == "__main__": main()
