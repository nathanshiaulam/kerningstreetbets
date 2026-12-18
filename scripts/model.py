#!/usr/bin/env python3
"""Build data/model.json: what crate items in a given situation went on to do over the next week.

This is the generic engine behind the site's signals. It makes no item-specific calls. For every crate item
on every past day it notes the item's situation, then how the price moved over the following 7 days. The
situation has four parts:

  phase   where the crate is in its life: open (more than 14 days left), closing (4 to 14 days left),
          last (3 days or fewer left, so most of the coming week falls after the close), fresh (closed
          1 to 10 days ago), settled (closed 11 to 30 days ago), old (closed longer ago)
  tier    rare (drops less often than an even share of its crate) or common
  level   the price as a multiple of the crate's floor that day: floor (up to 1.3x), mid (to 4x), high
  move    the last 7 days: down (-10% or worse), flat, up (+10% or better)

Every change is measured against the market: the middle 7-day change of all crate items over the same seven
days is taken out first. This matters because the whole market has moved together before (between late
October and mid November every crate's floor rose from about 20k to 50k), and without the correction any
item that happened to be in a given situation during that rise would look like it rose because of the
situation. What is stored is how an item did against everything else, and the market's own recent move is
stored separately.

Days in the same situation are pooled, and the file stores for each pool the middle 7-day change against the
market, the quartiles, the share that beat and trailed the market, and how many different items and crates
it rests on. It also stores how many of those crates, taken one at a time, went the same way as the pool
("agree"). One crate with a large move can carry a pool on its own, so the page gives a signal only when at
least three crates are behind it and three quarters of them agree. The page looks an
item's situation up and falls back to a broader pool (dropping move, then level, then tier) when a pool
rests on fewer than MIN_ITEMS items. Rebuilt by the Cozy job whenever prices change, so it learns as history
grows. It is a summary of what happened before, not a promise.

usage: python3 scripts/model.py            write data/model.json and print a summary
       python3 scripts/model.py --show     also print every pool
"""
import sys, os, json, datetime, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store
HORIZON = 7; MIN_ITEMS = 8; OTHER = (3, 14)

def phase_of(day, cr):
    d = datetime.date.fromisoformat
    left = (d(cr["end"]) - d(day)).days
    if left > 14: return "open"
    if left > 3: return "closing"
    if left >= 0: return "last"
    return "fresh" if -left <= 10 else "settled" if -left <= 30 else "old"
def level_of(p, floor): return "floor" if p <= floor * 1.3 else "mid" if p <= floor * 4 else "high"
def move_of(x): return "na" if x is None else "down" if x <= -0.10 else "up" if x >= 0.10 else "flat"

# Tops and rebounds, measured in mesos.
# What an item does next depends on what the whole market has just done, so everything here is split by the
# market's pace over the week before (the middle 7-day change of all crate items):
#   cold   under +8%: flat or falling        mild   +8% to +25%        hot   +25% or more
# For each pace, over every item and day on record:
#   base   all items: the share 5%+ higher and 5%+ lower a week later, and the typical change
#   top    items that had run 30%+ ahead of the market over the week. `crates` counts the crates where such
#          items ended lower at least twice as often as items in general.
#   dip    items standing 20%+ under their own two-week high
# `days` and `runs` say how much history a pace rests on: days it was seen, in how many separate stretches.
# `rebound` follows each item from the first day it stood 20%+ under its two-week high: did it get back to 90%
# of that high, and how long did that take. "young" are items whose high came in the crate's first week (a
# launch price); those are a different thing from a dip in a settled item.
CUTS = (0.08, 0.25); AHEAD = 0.30; DROP = 0.20; BACK = 0.90
def pace(m): return "cold" if m < CUTS[0] else "mild" if m < CUTS[1] else "hot"
def cycles(series, items, crates, days, at):
    day0 = datetime.date.fromisoformat; gap = lambda a, b: (day0(b) - day0(a)).days
    mid = lambda xs: sorted(xs)[len(xs) // 2]
    b7 = {}
    for d in days:
        xs = [ser[d] / b - 1 for ser in series.values() if d in ser for b in [at(ser, d, -7)] if b]
        if len(xs) >= 30: b7[d] = mid(xs)
    if not b7: return None
    rows = []; ev = {"young": [], "rest": []}; span = [None, None]
    for s, ser in series.items():
        cr = crates.get(items[s]["c"])
        if not cr or not cr.get("end"): continue
        ds = sorted(ser); first = True
        for i, d in enumerate(ds):
            prev = ds[max(0, i - 14):i]; p = ser[d]
            if len(prev) < 5: continue
            hi_day = max(prev, key=lambda x: ser[x]); hi = ser[hi_day]; low = p <= (1 - DROP) * hi
            f7 = at(ser, d, 7); p7 = at(ser, d, -7)
            if f7 and d in b7: rows.append((items[s]["c"], d, pace(b7[d]), (p / p7) / (1 + b7[d]) - 1 if p7 else None, low, f7 / p - 1))
            if low and first:
                first = False
                if gap(d, ds[-1]) >= 10:                       # needs ten days of prices after it to be judged
                    got = [gap(d, x) for x in ds[i + 1:] if ser[x] >= BACK * hi]
                    ev["young" if cr.get("start") and gap(cr["start"], hi_day) <= 7 else "rest"].append(got[0] if got else None)
                    span = [min(span[0] or d, d), max(span[1] or d, d)]
    def stats(X, base=None):
        n = len(X)
        if not n: return {"n": 0}
        o = {"n": n, "up": round(sum(1 for r in X if r[5] >= 0.05) / n, 2), "down": round(sum(1 for r in X if r[5] <= -0.05) / n, 2),
             "deep": round(sum(1 for r in X if r[5] <= -0.15) / n, 2), "mid": round(mid([r[5] for r in X]), 3)}
        if base:
            by = {}
            for r in X: by.setdefault(r[0], []).append(r[5])
            cs = [v for v in by.values() if len(v) >= 6]
            o["crates"] = [sum(1 for v in cs if sum(1 for x in v if x <= -0.05) / len(v) >= 2 * base["down"]), len(cs)]
        return o
    states = {}
    for k in ("cold", "mild", "hot"):
        X = [r for r in rows if r[2] == k]; dd = sorted({r[1] for r in X}); base = stats(X)
        states[k] = {"days": len(dd), "runs": sum(1 for i, d in enumerate(dd) if i == 0 or gap(dd[i - 1], d) > 2), "base": base,
                     "top": stats([r for r in X if r[3] is not None and r[3] >= AHEAD], base), "dip": stats([r for r in X if r[4]])}
    def dips(E):
        got = sorted(x for x in E if x is not None)
        return {"n": len(E), "share": round(len(got) / len(E), 2) if E else None, "days": got[len(got) // 2] if got else None, "q3": got[min(len(got) - 1, int(len(got) * 0.75))] if got else None}
    last = max(b7)
    return {"cuts": CUTS, "ahead": AHEAD, "drop": DROP, "back": BACK, "now": [pace(b7[last]), round(b7[last], 3), last], "states": states,
            "rebound": {"from": span[0], "to": span[1], "young": dips(ev["young"]), "rest": dips(ev["rest"])}}

def build():
    C = json.load(open(os.path.join(store.ROOT, "catalog.json"))); items, crates = C["items"], C["crates"]
    hist = store.history(400); day0 = datetime.date.fromisoformat
    days = sorted({d for it in hist.values() for d in it})
    series = {s: {d: v["p"] for d, v in h.items() if v.get("p")} for s, h in hist.items() if s in items and items[s].get("c")}
    size, rates = {}, {}
    for s, c in items.items():
        if c.get("c"): size[c["c"]] = size.get(c["c"], 0) + 1
    # the crate's floor on each day: the middle of the cheaper half of its prices that day
    floors = {}
    for d in days:
        by = {}
        for s, ser in series.items():
            if d in ser: by.setdefault(items[s]["c"], []).append(ser[d])
        for k, ps in by.items():
            ps.sort(); half = ps[:max(1, len(ps) // 2)]; floors[(k, d)] = half[len(half) // 2]
    pools = {}; market = {}
    def at(ser, d, back):
        want = (day0(d) + datetime.timedelta(days=back)).isoformat()
        if want in ser: return ser[want]
        for off in (1, -1):                                   # a missing day: take a neighbour
            alt = (day0(want) + datetime.timedelta(days=off)).isoformat()
            if alt in ser: return ser[alt]
        return None
    # the market's own move over each 7-day window: the middle change of every crate item that has both ends
    for d in days:
        xs = sorted(f / ser[d] - 1 for ser in series.values() if d in ser for f in [at(ser, d, HORIZON)] if f)
        if len(xs) >= 30: market[d] = xs[len(xs) // 2]
    # The same again over three days and over two weeks, to say when a lean shows up and whether it lasts.
    other = {h: {} for h in OTHER}; pools_h = {h: {} for h in OTHER}
    for h in OTHER:
        for d in days:
            xs = sorted(f / ser[d] - 1 for ser in series.values() if d in ser for f in [at(ser, d, h)] if f)
            if len(xs) >= 30: other[h][d] = xs[len(xs) // 2]
    for s, ser in series.items():
        c = items[s]; cr = crates.get(c["c"])
        if not cr or not cr.get("end"): continue
        tier = "rare" if float(c.get("r", "0").rstrip("%") or 0) < 100 / size[c["c"]] - 1e-9 else "common"
        for d, p in ser.items():
            if cr.get("start") and d < cr["start"]: continue
            fut = at(ser, d, HORIZON); fl = floors.get((c["c"], d))
            if not fut or not fl or d not in market: continue
            past = at(ser, d, -7); pm = market.get((day0(d) - datetime.timedelta(days=7)).isoformat())
            mv = move_of((p / past) / (1 + pm) - 1 if past and pm is not None else None)       # the past week, against the market too
            key = (phase_of(d, cr), tier, level_of(p, fl), mv); chg = (fut / p) / (1 + market[d]) - 1
            keys = (key, key[:3], key[:2], key[:1], (key[0], key[1], "any", key[3]))     # the last: every price level, same recent move
            for k in keys:
                pools.setdefault("|".join(k), []).append((chg, s, c["c"], fut / p - 1))
            for h in OTHER:
                fh = at(ser, d, h)
                if fh and d in other[h]:
                    for k in keys: pools_h[h].setdefault("|".join(k), []).append(((fh / p) / (1 + other[h][d]) - 1, s, c["c"]))
    out = {}
    def brief(rows):                 # [typical move, share that rose, share that fell, crates agreeing, crates counted, items]
        xs = sorted(r[0] for r in rows); n = len(xs); mid = xs[min(n - 1, int(0.5 * (n - 1) + 0.5))]; by = {}
        for r in rows: by.setdefault(r[2], []).append(r[0])
        meds = [sorted(v)[len(v) // 2] for v in by.values() if len(v) >= 5]
        return [round(mid, 3), round(sum(1 for x in xs if x > 0.02) / n, 2), round(sum(1 for x in xs if x < -0.02) / n, 2), sum(1 for m in meds if (m >= 0.02 if mid > 0 else m <= -0.02)), len(meds), len({r[1] for r in rows})]
    for k, rows in pools.items():
        xs = sorted(r[0] for r in rows); n = len(xs); q = lambda f: xs[min(n - 1, int(f * (n - 1) + 0.5))]
        by = {}
        for r in rows: by.setdefault(r[2], []).append(r[0])
        meds = [sorted(v)[len(v) // 2] for v in by.values() if len(v) >= 5]; mid = q(0.5)
        same = sum(1 for m in meds if (m >= 0.02 if mid > 0 else m <= -0.02))
        out[k] = {"agree": [same, len(meds)], "mid": round(q(0.5), 3), "q1": round(q(0.25), 3), "q3": round(q(0.75), 3), "up": round(sum(1 for x in xs if x > 0.02) / n, 2), "down": round(sum(1 for x in xs if x < -0.02) / n, 2),
                  "days": n, "items": len({r[1] for r in rows}), "crates": len({r[2] for r in rows})}
        ns = sorted(r[3] for r in rows)                   # the same days in mesos: the typical change, and the share that ended 5% or more lower
        out[k]["nom"] = [round(ns[len(ns) // 2], 3), round(sum(1 for x in ns if x <= -0.05) / n, 2)]
        t = {str(h): brief(pools_h[h][k]) for h in OTHER if len(pools_h[h].get(k, [])) >= 20}
        if t: out[k]["t"] = t
    return {"v": 1, "horizon": HORIZON, "minItems": MIN_ITEMS, "cycle": cycles(series, items, crates, days, at),
            "from": days[0] if days else None, "to": days[-1] if days else None,
            "market": {d: round(v, 3) for d, v in sorted(market.items())[-21:]}, "pools": out}

if __name__ == "__main__":
    M = build(); json.dump(M, open(os.path.join(store.ROOT, "model.json"), "w"), separators=(",", ":"))
    P = M["pools"]; full = [k for k in P if k.count("|") == 3 and "|any|" not in k]
    print("model built from %s to %s: %d pools, %d with all four parts, %d of those resting on %d items or more" % (M["from"], M["to"], len(P), len(full), sum(1 for k in full if P[k]["items"] >= MIN_ITEMS), MIN_ITEMS))
    cy = M.get("cycle")
    if cy:
        print("market over the past week: %+.0f%% (%s) as of %s" % (cy["now"][1] * 100, cy["now"][0], cy["now"][2]))
        f = lambda v: "n=%d: %.0f%% up, %.0f%% lower, typical %+.0f%%" % (v["n"], v["up"] * 100, v["down"] * 100, v["mid"] * 100) if v.get("n") else "none"
        for k, v in cy["states"].items(): print("  %-4s %2d days in %d stretches | all %s | ran ahead %s crates %s | dipped %s" % (k, v["days"], v["runs"], f(v["base"]), f(v["top"]), v["top"].get("crates"), f(v["dip"])))
        print("  rebounds %s to %s: %s" % (cy["rebound"]["from"], cy["rebound"]["to"], {k: cy["rebound"][k] for k in ("young", "rest")}))
    if "--show" in sys.argv:
        for k in sorted(P, key=lambda k: (k.count("|"), k)): v = P[k]; print("%-32s mid %+5.0f%%  half between %+4.0f%% and %+4.0f%%  rose %3.0f%% fell %3.0f%%  %4d days %3d items %d crates" % (k, v["mid"] * 100, v["q1"] * 100, v["q3"] * 100, v["up"] * 100, v["down"] * 100, v["days"], v["items"], v["crates"]))
