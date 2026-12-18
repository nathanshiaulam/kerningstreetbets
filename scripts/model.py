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
                pools.setdefault("|".join(k), []).append((chg, s, c["c"]))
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
        t = {str(h): brief(pools_h[h][k]) for h in OTHER if len(pools_h[h].get(k, [])) >= 20}
        if t: out[k]["t"] = t
    return {"v": 1, "horizon": HORIZON, "minItems": MIN_ITEMS,
            "from": days[0] if days else None, "to": days[-1] if days else None,
            "market": {d: round(v, 3) for d, v in sorted(market.items())[-21:]}, "pools": out}

if __name__ == "__main__":
    M = build(); json.dump(M, open(os.path.join(store.ROOT, "model.json"), "w"), separators=(",", ":"))
    P = M["pools"]; full = [k for k in P if k.count("|") == 3 and "|any|" not in k]
    print("model built from %s to %s: %d pools, %d with all four parts, %d of those resting on %d items or more" % (M["from"], M["to"], len(P), len(full), sum(1 for k in full if P[k]["items"] >= MIN_ITEMS), MIN_ITEMS))
    if "--show" in sys.argv:
        for k in sorted(P, key=lambda k: (k.count("|"), k)): v = P[k]; print("%-32s mid %+5.0f%%  half between %+4.0f%% and %+4.0f%%  rose %3.0f%% fell %3.0f%%  %4d days %3d items %d crates" % (k, v["mid"] * 100, v["q1"] * 100, v["q3"] * 100, v["up"] * 100, v["down"] * 100, v["days"], v["items"], v["crates"]))
