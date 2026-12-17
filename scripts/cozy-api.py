#!/usr/bin/env python3
"""Read Cozy Markets' Data API once and update the site's data files.

Cozy rebuilds its numbers four times a day (00:00, 06:00, 12:00 and 18:00 UTC). GitHub's scheduler often
starts a job hours late or skips it, so .github/workflows/cozy.yml starts this script every hour and the
script itself decides whether a new file is due: it asks Cozy only once the time Cozy gave for its next
update has passed. Most hourly starts therefore end here without any request. The API is described at https://cozy.markets/developers. How this script keeps to
its usage rules:

  - At most one request per run, to /usual-prices, and none at all until Cozy's next file is due: about
    four requests a day. The saved ETag is sent back, so an unchanged file costs Cozy nothing and changes
    nothing here. No retries: on any error the run ends and the next hourly start tries again.
  - The key comes from the COZY_API_KEY environment variable (a repository secret). It is never printed,
    written to a file, or sent anywhere but Cozy.
  - Only the items this site tracks are kept: the cash items in data/catalog.json, plus upgrade scrolls,
    throwing stars and cash-shop items, picked out by the game's own item id (KINDS below). Equips and
    everything else are dropped. Cozy's full file is never written to disk or committed, because the
    rules ask that the whole data set not be shared for download.
  - The site credits Cozy with a "Prices from Cozy Markets" link, using the attribution in the response.

usage: COZY_API_KEY=... python3 scripts/cozy-api.py            (the real thing)
       COZY_FORCE=1 ... python3 scripts/cozy-api.py             (ask even if no new file is due: a run started by hand)
       python3 scripts/cozy-api.py --file sample.json           (a saved response, for testing; no network)
"""
import sys, os, json, re, gzip, datetime, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import store
DATA = store.ROOT
URL = "https://cozy.markets/trade-api/dev/v1/usual-prices"
META = os.path.join(DATA, "cozy-meta.json")
# Kinds of item added to the catalog on sight, by the game's item id: [first id, one past the last, kind, label]
KINDS = [(2040000, 2050000, "scroll", "Scroll"), (2070000, 2080000, "star", "Throwing star"), (5000000, 6000000, "shop", "Cash shop")]
AGENT = "kerningstreetbets price refresh (+https://github.com/nathanshiaulam/kerningstreetbets)"

def fetch(etag):
    key = os.environ.get("COZY_API_KEY", "").strip()
    if not key: sys.exit("COZY_API_KEY is not set. Add it as a repository secret (Settings > Secrets and variables > Actions).")
    world = os.environ.get("COZY_WORLD", "").strip().lower()
    req = urllib.request.Request(URL + ("?world=" + world if world else ""), headers={"Authorization": "Bearer " + key, "Accept-Encoding": "gzip", "User-Agent": AGENT})
    if etag: req.add_header("If-None-Match", etag)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            if r.headers.get("Content-Encoding") == "gzip": body = gzip.decompress(body)
            return json.loads(body), r.headers.get("ETag")
    except urllib.error.HTTPError as e:
        if e.code == 304: return None, etag
        why = {401: "the key was not accepted (check the secret holds your newest key)", 403: "the app is no longer approved", 429: "too many requests this minute",
               503: "Cozy's data is not ready yet"}.get(e.code, "unexpected answer")
        sys.exit("Cozy answered %d: %s. Nothing was changed; the next scheduled run will try again." % (e.code, why))
    except Exception as e:
        sys.exit("Could not reach Cozy (%s). Nothing was changed." % type(e).__name__)

def main():
    meta = json.load(open(META)) if os.path.exists(META) else {}
    if len(sys.argv) > 2 and sys.argv[1] == "--file": data, etag = json.load(open(sys.argv[2])), None
    else:
        due = meta.get("next_update_at")
        if due and not os.environ.get("COZY_FORCE"):
            wait = (datetime.datetime.strptime(due[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc) - datetime.datetime.now(datetime.timezone.utc)).total_seconds() + 600
            if wait > 0: print("Cozy's next file is due at %s; nothing to fetch for another %d minutes" % (due[:16], wait // 60)); return
        data, etag = fetch(meta.get("etag"))
    if data is None: print("Cozy says nothing has changed since", meta.get("updated_at"), "- no files touched"); return
    rows = data.get("items") or []
    # What Cozy sends for each item: the field names, and the values of any field with only a few of them
    # (a category or kind field would show here). Names only, so the log gives away nothing of the data.
    if rows:
        keys = sorted({k for r in rows for k in r}); print("top-level fields:", sorted(data.keys())); print("item fields:", keys)
        for k in keys:
            vals = {}
            for r in rows:
                v = r.get(k)
                if isinstance(v, (str, bool)) or v is None: vals[v] = vals.get(v, 0) + 1
            if 1 < len(vals) <= 15: print("  %s: %s" % (k, ", ".join("%s %d" % (x, n) for x, n in sorted(vals.items(), key=lambda t: -t[1]))))
    if data.get("source") != "Cozy Markets" or len(rows) < 100: sys.exit("The response does not look like the usual-prices file. Nothing was changed.")
    C = json.load(open(os.path.join(DATA, "catalog.json"))); P = json.load(open(os.path.join(DATA, "prices.json")))
    items, pr = C["items"], P["items"]
    if rows:
        keys = sorted({k for r in rows for k in r})
        # Trial: does "no stats recorded" pick out cash equips? Known crate items against everything else.
        known = {c.get("id") for c in items.values() if c.get("c")}; names_in = {c["n"].lower() for c in items.values()}
        bare = lambda r: all(r.get(k) in (None, 0, "", [], {}) for k in ("avg_stats", "clean_slots", "clean_usual", "clean_listings", "clean_sales", "avg_stats_usual"))
        eq = [r for r in rows if 1000000 <= (r.get("game_id") or 0) < 2000000]
        kn = [r for r in rows if r["item_id"] in known]
        print("trial: known crate items %d, of them with a game id in the equip range %d, bare %d" % (len(kn), sum(1 for r in kn if 1000000 <= (r.get("game_id") or 0) < 2000000), sum(1 for r in kn if bare(r))))
        print("trial: game ids of known crate items outside the equip range:", sorted({(r.get("game_id") or 0) // 10000 for r in kn if not 1000000 <= (r.get("game_id") or 0) < 2000000})[:30])
        rest = [r for r in eq if r["item_id"] not in known]
        print("trial: other equip-range items %d, bare %d" % (len(rest), sum(1 for r in rest if bare(r))))
        cand = [r for r in rest if bare(r) and r["name"].lower() not in names_in]
        print("trial: bare equip-range items not in the catalog (%d): %s" % (len(cand), "; ".join(sorted(r["name"] for r in cand)[:140])))
        print("trial: one known crate item's fields:", {k: (kn[0].get(k) if k not in ("usual", "listings", "sales", "clean_usual") else "..") for k in keys} if kn else None)
    by_id = {r["item_id"]: r for r in rows}; by_name = {}
    for r in rows: by_name.setdefault(r["name"].lower(), []).append(r)
    now = datetime.datetime.now(datetime.timezone.utc); stamp = now.strftime("%Y-%m-%dT%H:%M:00Z"); tag = now.strftime("%y%m%d")
    reads, missing, twins, moves = {}, [], [], []
    # scrolls, stars and cash-shop items join the catalog the first time Cozy lists them
    slugify = lambda t: re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", t.lower()))
    have = {c.get("id") for c in items.values()}; names = {c["n"].lower() for c in items.values()}; added = {}
    for r in rows:
        g = r.get("game_id")
        kind = next((k for k in KINDS if g is not None and k[0] <= g < k[1]), None)
        if not kind or r["item_id"] in have or r["name"].lower() in names: continue
        slug = slugify(r["name"]) + ("-" + r["gender"] if r.get("gender") else "")
        if not slug or slug in items: slug = (slug or "item") + "-" + str(r["item_id"])
        items[slug] = {"n": r["name"], "k": kind[2], "f": kind[3], "id": r["item_id"]}; added[kind[2]] = added.get(kind[2], 0) + 1
    for slug, c in items.items():
        r = by_id.get(c.get("id"))
        if not r:
            same = by_name.get(c["n"].lower(), [])
            if len(same) > 1: twins.append(c["n"]); continue      # two items share the name (men's and women's): needs an id set by hand
            if not same: missing.append(c["n"]); continue
            r = same[0]; c["id"] = r["item_id"]
        g = r.get("game_id")
        if not c.get("k") and not c.get("c"):                      # a cash item already in the catalog: note its kind
            kind = next((k for k in KINDS if g is not None and k[0] <= g < k[1]), None)
            if kind: c["k"] = kind[2]; c.setdefault("f", kind[3])
        if not (r.get("usual") or 0) > 0: continue
        q = pr.setdefault(slug, {}); old = q.get("p"); p = int(r["usual"])
        if old and q.get("t"): moves.append((p / old - 1, c["n"], old, p))
        pts = dict(x.split(":") for x in q.get("h", "").split()) if q.get("h") else {}
        pts[tag] = str(p); q["h"] = " ".join("%s:%s" % kv for kv in sorted(pts.items())[-45:])
        q.update({"p": p, "t": stamp, "l": int(r.get("listings") or 0), "sd": int(r.get("sales") or 0), "b": r.get("basis"), "w": r.get("window")})
        reads[slug] = (p, q["l"], q["sd"])
    P["asOf"] = stamp; P["cozy"] = stamp
    P["source"] = "Cozy Markets usual prices (Data API, made %s); tracker sale records alongside" % (data.get("updated_at") or "")[:16]
    P["credit"] = {"text": "Prices from Cozy Markets", "url": "https://cozy.markets", "made": data.get("updated_at"), "next": data.get("next_update_at"), "world": data.get("world")}
    json.dump(C, open(os.path.join(DATA, "catalog.json"), "w"), separators=(",", ":")); json.dump(P, open(os.path.join(DATA, "prices.json"), "w"), separators=(",", ":"))
    store.record_lists(stamp, reads, weekly=True)
    if etag is not None or not meta:
        json.dump({"etag": etag, "updated_at": data.get("updated_at"), "next_update_at": data.get("next_update_at"), "world": data.get("world"), "in_file": len(rows), "kept": len(reads), "read_at": stamp},
                  open(META, "w"), separators=(",", ":"))
    moves.sort()
    print("Cozy file made %s, world %s: %d items in it, %d kept for this site" % (data.get("updated_at"), data.get("world"), len(rows), len(reads)))
    kinds = {}
    for slug in reads: kinds[items[slug].get("k") or ("crate" if items[slug].get("c") else "cash")] = kinds.get(items[slug].get("k") or ("crate" if items[slug].get("c") else "cash"), 0) + 1
    print("kept by kind:", ", ".join("%s %d" % kv for kv in sorted(kinds.items())), "| new to the catalog:", added or "none")
    print("prices: %d down, %d up, %d unchanged" % (sum(1 for m in moves if m[0] <= -0.005), sum(1 for m in moves if m[0] >= 0.005), sum(1 for m in moves if abs(m[0]) < 0.005)))
    for m in moves[:5] + moves[::-1][:5]:
        if abs(m[0]) >= 0.05: print("  %s %d -> %d (%+.0f%%)" % (m[1], m[2], m[3], m[0] * 100))
    if missing: print("not in Cozy's file (%d): %s" % (len(missing), ", ".join(sorted(missing)[:40])))
    if twins: print("name shared by two Cozy items, skipped (%d): %s" % (len(twins), ", ".join(sorted(twins)[:40])))

if __name__ == "__main__":
    main()
