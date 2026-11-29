#!/usr/bin/env python3
"""Ask the price store questions without opening the JSON by hand. Every answer is a few short lines.

  python3 scripts/query.py status                      what the store holds and how fresh it is
  python3 scripts/query.py item "Tania Sword"          one item: price, sales a day, recent reads, daily history
  python3 scripts/query.py names "A, B, C"             one line per named item      (or: names --file list.txt)
  python3 scripts/query.py movers [--hours 24]         biggest price moves over the window
  python3 scripts/query.py fast  [--crate TANIA]       most copies sold a day
  python3 scripts/query.py demand                      sales against new listings: above 100% means stock is shrinking
  python3 scripts/query.py gaps                        where recent sale prices differ from the usual price
  python3 scripts/query.py crates                      each crate's total price, sales a day and mesos traded a day

Options: --hours H (window, default 24)   --crate NAME   --min N (least sales a day, default 3)   -n N (rows)
Sales and new listings come from Cozy's running "listed" and "sold" totals, so they are exact counts between
two reads, not samples. Times are Pacific.
"""
import sys, os, json, argparse, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store
try:
    from zoneinfo import ZoneInfo; PT = ZoneInfo("America/Los_Angeles")
except Exception: PT = datetime.timezone(datetime.timedelta(hours=-8))

C = json.load(open(os.path.join(store.ROOT, "catalog.json")))["items"]
P = json.load(open(os.path.join(store.ROOT, "prices.json")))["items"]
R = store.load_recent(); L = R["lists"]["items"]; S = R["sales"]["items"]

def k(x):
    if x is None: return "-"
    return ("%.2fm" % (x / 1e6)).replace(".00m", "m") if abs(x) >= 1e6 else ("%.1fk" % (x / 1e3)).replace(".0k", "k")
def when(t): return datetime.datetime.fromtimestamp(t * 60, PT).strftime("%b %-d %-I:%M%p").replace("AM", "am").replace("PM", "pm")
def pct(x): return "-" if x is None else "%+.0f%%" % (x * 100)
def find(name):
    q = name.strip().lower()
    exact = [s for s, c in C.items() if c["n"].lower() == q or s == q]
    if exact: return exact[0]
    part = [s for s, c in C.items() if q in c["n"].lower()]
    return part[0] if len(part) == 1 else None

def span(slug, hours):
    """(older row, newest row) of the list reads that best cover the last `hours`."""
    seq = L.get(slug) or []
    if len(seq) < 2: return None
    new = seq[-1]; old = seq[0]
    for r in seq:
        if r[0] <= new[0] - hours * 60: old = r
    return (old, new) if new[0] > old[0] else None

def stats(slug, hours=24):
    w = span(slug, hours)
    if not w: return None
    a, b = w; days = (b[0] - a[0]) / 1440
    sold, new = b[3] - a[3], b[2] - a[2]
    sr = (S.get(slug) or [None])[-1]
    return {"slug": slug, "n": C[slug]["n"], "c": C[slug].get("c", ""), "p": b[1], "p0": a[1], "move": b[1] / a[1] - 1 if a[1] else None,
            "sold": sold / days, "new": new / days, "demand": sold / new if new > 0 else None, "hours": days * 24,
            "mid": sr[7] if sr and sr[6] else None, "gap": sr[7] / b[1] - 1 if sr and sr[6] and b[1] else None, "st": sr[0] if sr else None}

def line(s):
    return "%-28s %-12s %8s %5s  %5.1f sold/day  %5.1f new/day  demand %4s%s" % (
        s["n"][:28], s["c"][:12], k(s["p"]), pct(s["move"]), s["sold"], s["new"], "-" if s["demand"] is None else "%.0f%%" % (s["demand"] * 100),
        "  sells at %s (%s)" % (k(s["mid"]), pct(s["gap"])) if s["mid"] else "")

def table(a):
    rows = [s for s in (stats(x, a.hours) for x in L) if s and (not a.crate or s["c"].lower() == a.crate.lower())]
    return rows

def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("cmd", nargs="?", default="status"); ap.add_argument("arg", nargs="?")
    ap.add_argument("--hours", type=float, default=24); ap.add_argument("--crate"); ap.add_argument("--min", type=float, default=3)
    ap.add_argument("-n", type=int, default=15); ap.add_argument("--file"); ap.add_argument("--days", type=int, default=14)
    a = ap.parse_args()
    if a.cmd in ("help", "-h", "--help"): print(__doc__); return
    if a.cmd == "status":
        ts = sorted({r[0] for seq in L.values() for r in seq}); ss = sorted({r[0] for seq in S.values() for r in seq})
        print("list reads: %d, %s to %s, %d items" % (len(ts), when(ts[0]) if ts else "-", when(ts[-1]) if ts else "-", len(L)))
        print("item-page reads: %d items, newest %s" % (len(S), when(ss[-1]) if ss else "none yet"))
        hist = store.history(400); days = sorted({d for it in hist.values() for d in it})
        print("daily history: %d items, %s to %s (%d days)" % (len(hist), days[0] if days else "-", days[-1] if days else "-", len(days)))
        print("items with a Cozy id: %d of %d" % (sum(1 for c in C.values() if c.get("id")), len(C)))
    elif a.cmd == "item":
        slug = find(a.arg or "")
        if not slug: print("no single item matches", repr(a.arg)); return
        c = C[slug]; s = stats(slug, a.hours)
        print("%s [%s%s]%s" % (c["n"], c.get("c", "?"), ", ends " + c["e"] if c.get("e") else "", "  buy level " + k(c["buy"]) if c.get("buy") else ""))
        if s: print(line(s)); print("  (over the last %.0f hours)" % s["hours"])
        seq = L.get(slug) or []
        if seq:
            print("list reads:   time, usual price, sold since the read before, newly listed")
            for i, r in enumerate(seq[-8:]):
                prev = seq[len(seq) - len(seq[-8:]) + i - 1] if len(seq) - len(seq[-8:]) + i > 0 else None
                print("  %-16s %8s %s" % (when(r[0]), k(r[1]), "  +%d sold  +%d listed  (%.1f h)" % (r[3] - prev[3], r[2] - prev[2], (r[0] - prev[0]) / 60) if prev else ""))
        for r in (S.get(slug) or [])[-3:]:
            print("item page %s: usual %s, listings %s / %s / %s, last sold %s" % (when(r[0]), k(r[1]), k(r[2]), k(r[3]), k(r[4]), k(r[5])))
            if r[6]: print("  %d sales over %s: middle %s, half between %s and %s, range %s to %s; %d in the last 6 h" % (r[6], "%.0f h" % (r[12] / 60) if r[12] >= 90 else "%d min" % r[12], k(r[7]), k(r[8]), k(r[9]), k(r[10]), k(r[11]), r[15]))
        h = store.history(a.days).get(slug, {}); days = sorted(h)
        if days:
            print("daily:   day, usual price, sold that day, sale-price middle")
            for i, d in enumerate(days):
                v = h[d]; pv = h[days[i - 1]] if i else {}
                sold = v["sd"] - pv["sd"] if "sd" in v and "sd" in pv else None
                print("  %s %8s %6s %8s" % (d[5:], k(v.get("p")), "-" if sold is None else sold, k(v.get("m"))))
    elif a.cmd == "names":
        names = [x.strip() for x in (open(a.file).read().replace("\n", ",") if a.file else a.arg or "").split(",") if x.strip()]
        for nm in names:
            slug = find(nm); s = slug and stats(slug, a.hours)
            print(line(s) if s else "%-28s %s" % (nm[:28], "not in the catalog" if not slug else "no list reads; saved price " + k((P.get(slug) or {}).get("p"))))
    elif a.cmd in ("movers", "fast", "demand", "gaps"):
        rows = table(a)
        if a.cmd == "movers":
            rows = [s for s in rows if s["sold"] >= a.min and s["move"]]; rows.sort(key=lambda s: s["move"])
            print("DOWN"); [print(line(s)) for s in rows[:a.n] if s["move"] < 0]
            print("UP"); [print(line(s)) for s in rows[::-1][:a.n] if s["move"] > 0]
        elif a.cmd == "fast":
            rows.sort(key=lambda s: -s["sold"]); [print(line(s)) for s in rows[:a.n]]
        elif a.cmd == "demand":
            rows = [s for s in rows if s["sold"] >= a.min and s["demand"] is not None]; rows.sort(key=lambda s: -s["demand"])
            print("STOCK SHRINKING OR TIGHT"); [print(line(s)) for s in rows[:a.n]]
            print("STOCK PILING UP"); [print(line(s)) for s in rows[::-1][:a.n]]
        else:
            rows = [s for s in rows if s["gap"] is not None and abs(s["gap"]) >= 0.05]; rows.sort(key=lambda s: -abs(s["gap"]))
            if not rows: print("no item-page reads in the store yet, or none 5% away from the usual price")
            [print(line(s)) for s in rows[:a.n]]
    elif a.cmd == "crates":
        by = {}
        for s in table(a): by.setdefault(s["c"], []).append(s)
        for c, rows in sorted(by.items(), key=lambda kv: -sum(s["sold"] * s["p"] for s in kv[1])):
            print("%-13s %3d items  total %8s (%s)  %6.0f sold/day  %8s mesos/day  demand %.0f%%" % (c, len(rows), k(sum(s["p"] for s in rows)), pct(sum(s["p"] for s in rows) / sum(s["p0"] for s in rows) - 1),
                  sum(s["sold"] for s in rows), k(sum(s["sold"] * s["p"] for s in rows)), 100 * sum(s["sold"] for s in rows) / max(1, sum(s["new"] for s in rows))))
    else: print(__doc__)

if __name__ == "__main__":
    main()
