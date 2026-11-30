#!/usr/bin/env python3
"""The flat-file store behind Kerning Street Bets' price history. No database, only JSON in data/.

  data/recent.json            every read from the last 4 days, untouched
      lists.items[slug]  = [[t, price, listed, sold], ...]        one row per read of Cozy's crate lists
      sales.items[slug]  = [[t, usual, low, ask, high, last, n, mid, q1, q3, min, max, span, newest, c60, c360, c1440], ...]
                                                                  one row per read of the item's own page
      t is minutes since 1970 (UTC). From the time in "api_from" on, "listed" and "sold" are Cozy's Data API
      counts of listings and sales seen over the past week. Before it they are running totals typed from
      the site's lists, where the difference between two reads is what was listed and sold in between.

  data/history/YYYY-MM.json   one value per item per day, kept for about four months
      days = ["2026-11-28", ...]   items[slug] = { p, l, sd, m, q1, q3 }, each a list lined up with days
      p  last usual price of the day        l, sd  the running totals at the day's last read
      m, q1, q3  middle and quartiles of the sale prices on the item's page, when it was read that day
      Days are UTC. A day with no read holds null.

Older reads are dropped from recent.json once they are 4 days old; by then their day is in history.
"""
import json, os, glob, datetime

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
RECENT = os.path.join(ROOT, "recent.json")
HIST = os.path.join(ROOT, "history")
KEEP_MIN = 4 * 1440          # recent.json window
KEEP_MONTHS = 5              # history files kept (this month and the four before it)
LIST_COLS = ["t", "p", "l", "sd"]
SALE_COLS = ["t", "usual", "low", "ask", "high", "last", "n", "mid", "q1", "q3", "min", "max", "span", "newest", "c60", "c360", "c1440"]
SERIES = ["p", "l", "sd", "m", "q1", "q3"]

def minutes(stamp):
    """ISO time (2026-11-29T22:24:00Z) -> minutes since 1970."""
    d = datetime.datetime.strptime(stamp[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=datetime.timezone.utc)
    return int(d.timestamp() // 60)

def stamp_of(t):
    return datetime.datetime.fromtimestamp(t * 60, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")

def day_of(t):
    return datetime.datetime.fromtimestamp(t * 60, datetime.timezone.utc).strftime("%Y-%m-%d")

def _dump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w"), separators=(",", ":"))

def load_recent():
    if os.path.exists(RECENT): return json.load(open(RECENT))
    return {"v": 1, "lists": {"cols": LIST_COLS, "items": {}}, "sales": {"cols": SALE_COLS, "items": {}}}

def load_month(month):
    path = os.path.join(HIST, month + ".json")
    if os.path.exists(path): return json.load(open(path))
    return {"v": 1, "days": [], "items": {}}

def _set(H, slug, day, **vals):
    """Write one item's values for one day into a month file held in memory."""
    if day not in H["days"]:
        H["days"].append(day); H["days"].sort()
        at = H["days"].index(day)
        for it in H["items"].values():
            for s in it.values():
                if len(s) > at: s.insert(at, None)
    at = H["days"].index(day); it = H["items"].setdefault(slug, {})
    for k, v in vals.items():
        if v is None: continue
        s = it.setdefault(k, [])
        while len(s) <= at: s.append(None)
        s[at] = v

def _save(months, R):
    for m, H in months.items():
        for it in H["items"].values():
            for s in it.values():
                while s and s[-1] is None: s.pop()
        _dump(H, os.path.join(HIST, m + ".json"))
    newest = max((r[-1][0] for part in ("lists", "sales") for r in R[part]["items"].values() if r), default=0)
    for part in ("lists", "sales"):
        items = R[part]["items"]
        for slug in list(items):
            items[slug] = [r for r in items[slug] if r[0] > newest - KEEP_MIN]
            if not items[slug]: del items[slug]
    _dump(R, RECENT)
    files = sorted(glob.glob(os.path.join(HIST, "*.json")))
    for old in files[:-KEEP_MONTHS]: os.remove(old)

def record_lists(stamp, rows, weekly=False):
    """rows = {slug: (price, listed, sold)} from one read. weekly=True marks a read from Cozy's Data API,
    whose two counts cover the past week; earlier reads, typed from the site's lists, held running totals."""
    t = minutes(stamp); day = day_of(t); R = load_recent(); months = {day[:7]: load_month(day[:7])}
    if weekly and not R.get("api_from"): R["api_from"] = t
    for slug, (p, l, sd) in rows.items():
        seq = R["lists"]["items"].setdefault(slug, [])
        if seq and seq[-1][0] >= t:
            if seq[-1][0] == t: seq[-1] = [t, p, l, sd]
            else: seq.append([t, p, l, sd]); seq.sort()
        else: seq.append([t, p, l, sd])
        if seq[-1][0] == t: _set(months[day[:7]], slug, day, p=p, l=l, sd=sd)      # only the day's newest read
    _save(months, R)

def record_sales(stamp, rows):
    """rows = {slug: [usual, low, ask, high, last, n, mid, q1, q3, min, max, span, newest, c60, c360, c1440]}."""
    t = minutes(stamp); day = day_of(t); R = load_recent(); months = {day[:7]: load_month(day[:7])}
    for slug, v in rows.items():
        seq = R["sales"]["items"].setdefault(slug, [])
        seq[:] = [r for r in seq if r[0] != t]; seq.append([t] + list(v)); seq.sort()
        if v[5]: _set(months[day[:7]], slug, day, m=v[6], q1=v[7], q3=v[8])
    _save(months, R)

def seed_price(slug, day, p):
    """Back-fill a daily price that was saved before this store existed. Never overwrites."""
    H = load_month(day[:7])
    it = H["items"].get(slug, {}); s = it.get("p", [])
    if day in H["days"] and len(s) > H["days"].index(day) and s[H["days"].index(day)] is not None: return False
    _set(H, slug, day, p=p); _dump(H, os.path.join(HIST, day[:7] + ".json")); return True

# ---- reading -------------------------------------------------------------------------------------
def history(days=120):
    """{slug: {day: {p, l, sd, m, q1, q3}}} for the last `days` days, across month files."""
    out = {}; cut = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).strftime("%Y-%m-%d")
    for path in sorted(glob.glob(os.path.join(HIST, "*.json"))):
        H = json.load(open(path))
        for slug, it in H["items"].items():
            for k, s in it.items():
                for i, v in enumerate(s):
                    if v is None or H["days"][i] < cut: continue
                    out.setdefault(slug, {}).setdefault(H["days"][i], {})[k] = v
    return out
