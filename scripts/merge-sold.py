#!/usr/bin/env python3
"""Merge recent-sales reads from Cozy item pages into data/prices.json.

usage: python3 scripts/merge-sold.py <file> [ISO time of the read, default now]

Each line of the file is one item page, read by hand from the page's Sold view:
  Name|usual|lowest listed|median listed|highest listed|last sold|age:price,age:price,...
Money is written as Cozy shows it (900k, 1.2m, 285.9k). Ages are how long before the read each sale was
seen (6m, 2h, 1d, or "now"), newest first. The item's `sh` record becomes:
  t      when the page was read          ask / askLo / hi   median, lowest and highest listing
  last   the newest sale                 sold               the middle of the sales read
  soldLo / soldHi   their range          n, span            how many sales, and the minutes they cover
  s      the sales themselves, [[minutes before the read, price], ...]
"""
import json, re, statistics, sys, datetime

def money(t):
    t = t.strip().lstrip("~").replace(",", "").lower()
    if not t or t in ("-", "—"): return None
    m = re.fullmatch(r"([0-9.]+)\s*([kmb]?)", t)
    if not m: raise ValueError("not a price: %r" % t)
    return int(round(float(m.group(1)) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2)]))

def minutes(t):
    t = t.strip().lower()
    if t in ("now", "just now", "0"): return 0
    m = re.fullmatch(r"([0-9]+)\s*(m|h|d|w)", t)
    if not m: raise ValueError("not an age: %r" % t)
    return int(m.group(1)) * {"m": 1, "h": 60, "d": 1440, "w": 10080}[m.group(2)]

def main():
    path = sys.argv[1]
    stamp = sys.argv[2] if len(sys.argv) > 2 else datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")
    C = json.load(open("data/catalog.json"))["items"]
    raw = open("data/prices.json").read(); P = json.loads(raw)
    by_name = {c["n"].lower(): s for s, c in C.items()}
    done, skipped = 0, []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"): continue
        f = line.split("|")
        if len(f) != 7: skipped.append(line[:40] + " (wrong shape)"); continue
        slug = by_name.get(f[0].strip().lower())
        if not slug or slug not in P["items"]: skipped.append(f[0] + " (not in the catalog)"); continue
        try:
            sales = [(minutes(a), money(p)) for a, p in (x.rsplit(":", 1) for x in f[6].split(",") if x.strip())]
            ask, lo, hi, last = money(f[3]), money(f[2]), money(f[4]), money(f[5])
        except ValueError as e:
            skipped.append(f[0] + " (" + str(e) + ")"); continue
        sales = [s for s in sales if s[1]]
        if len(sales) < 3: skipped.append(f[0] + " (fewer than 3 sales)"); continue
        ps = [p for _, p in sales]
        P["items"][slug]["sh"] = {"t": stamp, "ask": ask, "askLo": lo, "hi": hi, "last": last or ps[0], "sold": int(statistics.median(ps)),
                                  "soldLo": min(ps), "soldHi": max(ps), "n": len(ps), "span": max(a for a, _ in sales), "s": [[a, p] for a, p in sales]}
        done += 1
    P["soldAt"] = stamp
    open("data/prices.json", "w").write(json.dumps(P, separators=(",", ":")) if ", " not in raw[:300] else json.dumps(P))
    print("sales merged for", done, "items at", stamp)
    for s in skipped: print("SKIPPED:", s)

if __name__ == "__main__":
    main()
