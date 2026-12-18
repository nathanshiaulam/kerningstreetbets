/* Kerning Street Bets: market rules.
   Turns crate dates, price history and listing counts into a plan for any item that has no hand-set
   plan, builds the portfolio value series, and ranks the Good buys screens. These are rules of thumb
   drawn from how earlier crates behaved, and every result says so. Loaded before the page script;
   everything here runs later, when the page calls it. */
(function () {
  "use strict";
  const DAY = 864e5;
  const iso = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  const addDays = (s, n) => { const d = new Date(s + "T12:00:00"); d.setDate(d.getDate() + n); return iso(d); };
  const daysBetween = (a, b) => Math.round((new Date(b + "T12:00:00") - new Date(a + "T12:00:00")) / DAY);
  const round = (n) => { const k = n >= 1e6 ? 5e4 : n >= 1e5 ? 5e3 : 1e3; return Math.round(n / k) * k; };
  let stats = null, statsFor = null;

  // Per crate: the price most of its common items sit at, and the listing count that marks its scarcest tenth.
  function crateStats() {
    if (stats && statsFor === prices.asOf + Object.keys(catalog).length) return stats;
    const by = {};
    const odds = {}, size = {};
    for (const s in catalog) {
      const c = catalog[s], pr = prices.items[s]; if (!c.c) continue;
      size[c.c] = (size[c.c] || 0) + 1; const r = parseFloat(c.r); if (r > 0) (odds[c.c] = odds[c.c] || []).push(r);
      if (!pr || !(pr.p > 0)) continue; (by[c.c] = by[c.c] || []).push(pr);
    }
    stats = {};
    for (const k in by) {
      const ps = by[k].map((x) => x.p).sort((a, b) => a - b), half = ps.slice(0, Math.max(1, ps.length >> 1));
      const ls = by[k].map((x) => x.l).filter((x) => x > 0).sort((a, b) => a - b);
      // An even share of the crate, by published drop rate (2% in a 50-piece crate). Pieces that drop less often
      // than that are the rare ones. Only worked out when nearly every item in the crate has a rate saved.
      const rs = odds[k] || [], common = rs.length >= size[k] * 0.9 ? 100 / size[k] : null;
      stats[k] = { floor: half[half.length >> 1], scarce: ls.length >= 10 ? ls[Math.floor(ls.length / 10)] : 0, n: ps.length, common };
    }
    // The reference bucket: the pieces of each crate that are trash beyond argument. Of the pieces that could
    // be trash at all (see `plain`), it is the cheapest third, less any with under a quarter of the usual listings, since a
    // thinly listed piece is scarce and not trash. Its middle price and middle change over the week are what
    // every other piece is measured against. A crate with too few such pieces has no bucket and no trash.
    const mid = (a) => { a = a.slice().sort((x, y) => x - y); const n = a.length; return n ? (n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2) : null; };
    for (const k in stats) {
      const st = stats[k], cand = [];
      for (const s in catalog) { const c = catalog[s], pr = prices.items[s]; if (c.c === k && pr && pr.p > 0 && plain(c, pr, st)) cand.push(pr); }
      if (cand.length < 6) continue;
      cand.sort((a, b) => a.p - b.p);
      const usual = mid(cand.map((x) => x.l || 0)), core = cand.slice(0, Math.max(4, Math.round(cand.length / 3))).filter((x) => (x.l || 0) >= usual * 0.25);
      if (core.length < 3) continue;
      const moves = core.map((x) => trend7(x)).filter((x) => x != null);
      st.junk = { p: mid(core.map((x) => x.p)), t: moves.length >= 3 ? mid(moves) : null, n: core.length };
    }
    statsFor = prices.asOf + Object.keys(catalog).length;
    return stats;
  }
  // Change over about a week, from saved history where it reaches back far enough, else Cozy's own 7-day figure.
  function trend7(pr, today) {
    if (!pr) return null;
    const h = parseHist(pr.h);
    if (h.length >= 2) {
      // a week back from the newest saved day (saved days are UTC, so the reader's own date can be a day behind)
      const last = h[h.length - 1], cut = addDays(last[0], -7); let old = h[0];
      for (const x of h) if (x[0] <= cut) old = x;
      if (old !== last && daysBetween(old[0], last[0]) >= 3 && old[1] > 0) return (pr.p || last[1]) / old[1] - 1;
    }
    return typeof pr.tr === "number" ? pr.tr : null;
  }
  // "Trash": a crate item nobody would miss, the kind to trade in for Aurora Stamps.
  // First, what could be trash at all (`plain`): it drops at least as often as an even share of its crate (a
  // rarer piece is never trash, however cheap) and is not an accessory: face and eye pieces, earrings and
  // rings have held premiums before, so they are a sell, not stamp fodder.
  // Then it has to behave like the crate's reference bucket (see crateStats): priced within 6% of the
  // bucket's middle price or under it, and not rising faster than the bucket, give or take 10 points on the
  // week. Comparing with the bucket, and not with a fixed "has not risen" rule, is what keeps the test
  // honest when the whole market moves: trash that rises 30% with everything else is still trash, and a
  // cheap piece rising faster than the trash has buyers of its own. A piece that has risen less than the
  // trash and now costs the same has only lost a premium, so it counts.
  const ACCESSORY = /face|eye|earring|ring/i, TRASH_PRICE = 1.06, TRASH_MOVE = 0.10;
  function plain(c, pr, st) {
    if (!c || !c.c || c.plan || c.buy || c.sell || ACCESSORY.test(c.f || "")) return false;
    if (st.common) return parseFloat(c.r) >= st.common - 1e-9;
    if (parseFloat(c.r) < 2) return false;                        // a saved rate from a rare tier rules it out even without the full table
    return !(st.scarce && pr.l > 0 && pr.l <= st.scarce);
  }
  // Returns the bucket it matched ({ p, t, n }) or false.
  function trash(c, pr, today) {
    if (!c || !c.c || !pr || !(pr.p > 0)) return false;
    const st = crateStats()[c.c]; if (!st || !st.junk || !plain(c, pr, st)) return false;
    const j = st.junk; if (pr.p > j.p * TRASH_PRICE) return false;
    if (j.t == null) return j;                                    // the bucket has no week of history yet: price alone
    const t = trend7(pr, today); return t != null && t - j.t <= TRASH_MOVE ? j : false;
  }
  const pctTxt = (x) => Math.round(Math.abs(x) * 100) + "%";

  /* ---------- the generic model ----------
     data/model.json (built by scripts/model.py) says what crate items in a given situation went on to do
     over the next week, measured against the market. Nothing below knows any item by name: an item's
     situation is looked up, and the signal and its wording come from what the lookup returns. */
  function situation(c, pr, today) {
    const cr = c && c.c ? crates[c.c] : null, st = c && c.c ? crateStats()[c.c] : null;
    if (!cr || !st || !cr.end || !pr || !(pr.p > 0)) return null;
    const left = daysBetween(today, cr.end);
    const phase = left > 14 ? "open" : left > 3 ? "closing" : left >= 0 ? "last" : -left <= 10 ? "fresh" : -left <= 30 ? "settled" : "old";
    const r = parseFloat(c.r), tier = st.common ? (r < st.common - 1e-9 ? "rare" : "common") : (r < 2 ? "rare" : "common");
    const level = pr.p <= st.floor * 1.3 ? "floor" : pr.p <= st.floor * 4 ? "mid" : "high";
    // the item's own last week, with the market's move over the same week taken out
    const tr = trend7(pr, today), mk = marketWeek(); let move = "na";
    if (tr != null) { const x = (1 + tr) / (1 + (mk || 0)) - 1; move = x <= -0.1 ? "down" : x >= 0.1 ? "up" : "flat"; }
    return { phase, tier, level, move, cr, st, left };
  }
  // The newest full week the model has for the market as a whole (the middle 7-day change of all crate items).
  function marketWeek() {
    const m = typeof model !== "undefined" && model && model.market ? Object.keys(model.market).sort() : [];
    return m.length ? model.market[m[m.length - 1]] : null;
  }
  // Looks the situation up, falling back to a broader pool when the exact one rests on too few items. `phase`
  // may be given to ask about a different stage of the crate's life (what happens after it closes).
  function forecast(c, pr, today, phase) {
    if (typeof model === "undefined" || !model || !model.pools) return null;
    const s = situation(c, pr, today); if (!s) return null;
    const ph = phase || s.phase, parts = [ph, s.tier, s.level, phase ? null : s.move].filter(Boolean), need = model.minItems || 8;
    for (const two of [true, false]) for (let n = parts.length; n >= 1; n--) {
      const v = model.pools[parts.slice(0, n).join("|")];
      if (v && v.items >= need && (!two || v.crates >= 2)) return Object.assign({ used: n, phase: ph, sit: s, thin: !two }, v);
    }
    return null;
  }
  // A wider pool for the same item: every price level with the same recent move ("any"), or the first n parts.
  function wider(f, how) {
    const s = f.sit, key = how === "any" ? [f.phase, s.tier, "any", s.move].join("|") : [f.phase, s.tier, s.level].slice(0, how).join("|"), v = model.pools[key];
    return v && v.items >= (model.minItems || 8) && v.crates >= 2 ? Object.assign({ used: how === "any" ? 4 : how, anyLevel: how === "any", phase: f.phase, sit: s, thin: false }, v) : null;
  }
  const PHASE_TXT = { open: "while their crate still had more than two weeks to run", closing: "in a crate's last two weeks", last: "in the last days before their crate closed", fresh: "in the ten days after their crate closed", settled: "two to four weeks after their crate closed", old: "more than a month after their crate closed" };
  const LEVEL_TXT = { floor: "priced at their crate's floor", mid: "priced up to four times their crate's floor", high: "priced more than four times their crate's floor" };
  const MOVE_TXT = { down: "that had just fallen against the market", up: "that had just risen against the market", flat: "that had been steady", na: "in their first week" };
  // One sentence of evidence: what the pool did, how wide the spread was, and how much it rests on.
  function evidence(f) {
    const s = f.sit, who = (f.used >= 2 ? (s.tier === "rare" ? "Rarer items" : "Common items") : "Crate items") + (f.used >= 3 && !f.anyLevel ? " " + LEVEL_TXT[s.level] : "") + (f.used >= 4 ? " " + MOVE_TXT[s.move] : "");
    const side = (x) => pctTxt(x) + (x >= 0 ? " ahead" : " behind");
    return who + ", " + PHASE_TXT[f.phase] + ", went on to " + (f.mid >= 0.005 ? "beat the market by a typical " + pctTxt(f.mid) : f.mid <= -0.005 ? "trail the market by a typical " + pctTxt(f.mid) : "move with the market") +
      " over the next week (middle half: " + side(f.q1) + " to " + side(f.q3) + "). Based on " + f.items + " items from " + f.crates + (f.crates === 1 ? " crate." : " crates" + (f.agree && f.agree[1] >= 2 && Math.abs(f.mid) >= 0.02 ? ", " + f.agree[0] + " of " + f.agree[1] + " of which went that way on their own." : "."));
  }
  // A lean counts only when the typical move is 5% or more, most of the pool went that way, at least three
  // crates are behind it, and three quarters of those crates went that way when taken one at a time. One
  // crate with a big move can carry a pool by itself, and that is not a pattern.
  const backed = (f) => f && !f.thin && f.agree && f.agree[1] >= 3 && f.agree[0] / f.agree[1] >= 0.75;
  const strongUp = (f) => backed(f) && f.mid >= 0.05 && f.up >= 0.55, strongDown = (f) => backed(f) && f.mid <= -0.05 && f.down >= 0.55;
  const leans = (f) => f && Math.abs(f.mid) >= 0.05 && (f.mid > 0 ? f.up : f.down) >= 0.55;

  // The same pool over three days ("3") or two weeks ("14"), shaped like the week pool so the same tests apply.
  const over = (f, h) => { const t = f && f.t && f.t[h]; return t ? { mid: t[0], up: t[1], down: t[2], agree: [t[3], t[4]], items: t[5], thin: f.thin } : null; };
  const twoWeeks = (f, two) => "Over two weeks the same kind of item went on to " + (two.mid >= 0 ? "beat" : "trail") + " the market by a typical " + pctTxt(two.mid) + " (" + two.agree[0] + " of " + two.agree[1] + " crates went that way on their own).";
  // ----- Tops and rebounds (scripts/model.py, "cycle") -----
  // What comes next depends on the pace of the whole market over the past week, so every test here reads the
  // numbers for today's pace. A sell is a call that the price is near a top; a fall on its own is not one.
  const cyc = () => (typeof model !== "undefined" && model && model.cycle && model.cycle.states) ? model.cycle : null;
  const PACE_TXT = { cold: "flat or falling", mild: "rising steadily", hot: "rising fast" };
  // The item's last week against the market's. `now` is a fresher price than the saved one, when there is one.
  function ahead(pr, today, now) {
    const cy = cyc(), tr = trend7(now ? Object.assign({}, pr, { p: now }) : pr, today);
    return cy && tr != null ? (1 + tr) / (1 + cy.now[1]) - 1 : null;
  }
  // How far the item stands under its own high of the two weeks before the newest saved day.
  function under(pr, now) {
    const h = parseHist(pr.h); if (h.length < 6) return null;
    const last = h[h.length - 1], cut = addDays(last[0], -14); let hi = null, n = 0;
    for (const x of h.slice(0, -1)) if (x[0] >= cut) { n++; if (!hi || x[1] > hi[1]) hi = x; }
    const p = now || pr.p || last[1];
    return hi && n >= 5 && p > 0 ? { hi: hi[1], day: hi[0], gap: p / hi[1] - 1 } : null;
  }
  const topCounts = (st) => { const t = st.top, b = st.base; return t && t.n >= 40 && t.down >= 0.35 && t.down >= 2 * b.down && t.crates && t.crates[1] >= 3 && t.crates[0] / t.crates[1] >= 0.5; };
  const dipCounts = (st) => { const d = st.dip; return d && d.n >= 40 && d.up >= 0.6 && d.down <= 0.2; };
  const basis = (st, v) => v.n + " item-days over " + st.days + " days, in " + st.runs + (st.runs === 1 ? " stretch" : " separate stretches");
  function topOf(pr, today, now) {
    const cy = cyc(), st = cy && cy.states[cy.now[0]], a = ahead(pr, today, now);
    if (!st || a == null || a < cy.ahead || !topCounts(st)) return null;
    const t = st.top, b = st.base;
    return { a, note: "It has run " + pctTxt(a) + " ahead of the market over the week, while the market itself is " + PACE_TXT[cy.now[0]] + " (" + (cy.now[1] >= 0 ? "up " : "down ") + pctTxt(cy.now[1]) + "). " +
      "At that pace, " + pctTxt(t.down) + " of items that far ahead were 5% or more lower a week later (" + pctTxt(t.deep) + " by 15% or more), against " + pctTxt(b.down) + " of items in general, and their typical change was " + (t.mid >= 0 ? "+" : "-") + pctTxt(t.mid) + " against " + (b.mid >= 0 ? "+" : "-") + pctTxt(b.mid) + ". " +
      "That is what a top has looked like, so this is the time to take the profit. Based on " + basis(st, t) + "." };
  }
  function dipOf(c, pr, today, now, s) {
    const cy = cyc(), st = cy && cy.states[cy.now[0]], u = under(pr, now);
    if (!st || !u || u.gap > -cy.drop || !dipCounts(st)) return null;
    // a launch price is not a high to wait for: supply keeps arriving while the crate is open
    const launch = !!s.cr.start && daysBetween(s.cr.start, u.day) <= 7;
    if (launch && s.left >= 0) return null;
    // once the crate has closed, a launch-week high is judged on what other launch-week highs did
    const d = st.dip, rb = cy.rebound && (launch ? cy.rebound.young : cy.rebound.rest), target = cy.back * u.hi;
    if (launch && !(rb && rb.n >= 20 && rb.share >= 0.6)) return null;
    return { target, days: rb && rb.q3 ? rb.q3 : 10, note: "It is " + pctTxt(u.gap) + " under its two-week high of " + kfmt(u.hi) + ", and the market has been " + PACE_TXT[cy.now[0]] + " this week (" + (cy.now[1] >= 0 ? "up " : "down ") + pctTxt(cy.now[1]) + "). " +
      "After weeks like that, " + pctTxt(d.up) + " of items this far under their high were 5% or more higher a week later and " + pctTxt(d.down) + " were lower (" + basis(st, d) + "). " +
      (rb && rb.n >= 20 ? "Followed one by one, " + pctTxt(rb.share) + " of " + rb.n + (launch ? " items whose high was a launch-week price, like this one, and" : " items past their crate's first week") + " that dropped this far got back to within 10% of the old high, typically in " + rb.days + " days. " : "") +
      "So selling here would be selling a dip: hold, and sell at about " + kfmt(target) + ". One caution: dipped items have not risen faster than everything else, so this rests on the market picking up again, as it did after each earlier dip." };
  }
  // A pool that trailed the market counts as a reason to sell only if its items also got cheaper in mesos.
  const cheaper = (f) => f && f.nom && f.nom[0] <= -0.03 && f.nom[1] >= 0.5;
  const inMesos = (f) => f && f.nom ? " In mesos the typical change was " + (f.nom[0] >= 0 ? "+" : "-") + pctTxt(f.nom[0]) + ", and " + pctTxt(f.nom[1]) + " ended 5% or more lower." : "";
  // A plan for any item, from the model alone. Same shape as a catalog entry, so the page treats both alike.
  function autoPlan(c, pr, today, now) {
    const out = { auto: true };
    if (!pr || !(pr.p > 0)) return out;
    const s = situation(c, pr, today);
    if (!s) { out.note = c && c.c ? "No crate dates are saved for this item, so there is nothing to base a signal on." : "Not from a Mystery Fashion Crate, so supply never ends. Sell whenever you want the mesos."; return out; }
    const p = pr.p, cr = s.cr, name = cr.name, f = forecast(c, pr, today);
    out.fc = f;
    const junk = trash(c, pr, today);
    if (junk) {
      out.note = "It is priced like the clearest trash of the " + name + " (about " + kfmt(junk.p) + ")" + (junk.t != null ? " and has not risen faster than it over the week (the trash is " + (junk.t >= 0 ? "up " : "down ") + pctTxt(junk.t) + ")" : "") + ", so there is nothing to wait for.";
      // Trash has one deadline. Any unworn crate item trades in for an Aurora Stamp, and trash prices have
      // followed what a stamp is worth, so the day the stamp shop closes that support goes.
      const au = crates.AURORA;
      if (au && au.end && today <= au.end) { out.by = au.end; out.note += " One thing sets a deadline: any unworn crate item trades in for an Aurora Stamp, trash prices have followed what a stamp is worth, and the stamp shop closes after " + shortDate(au.end) + "."; }
      return out;
    }
    // a top first: an item that has run well ahead of a market that is itself running hot
    const top = topOf(pr, today, now);
    if (top) { out.plan = "sell"; out.top = true; out.note = top.note; return out; }
    const dip = dipOf(c, pr, today, now, s);
    const rebound = () => { out.plan = "keep"; out.rebound = true; out.target = dip.target; out.holdTo = addDays(today, dip.days); out.note = dip.note; return out; };
    if (!f) { if (dip) return rebound(); out.note = "There is not enough price history for items in this situation to say which way it leans."; return out; }
    if (s.phase === "closing" || s.phase === "last") {
      // while the crate is open, the question is what the same kind of item did once its crate had closed
      const after = forecast(c, pr, today, "fresh");
      if (strongUp(after)) {
        // the rise the model saw came in the week after the close, so the plan is to hold through it
        out.plan = "bounce"; out.sellFrom = addDays(cr.end, 7); out.e = cr.end; out.fc = after;
        out.note = "The " + name + " ends " + shortDate(cr.end) + ". " + evidence(after);
        return out;
      }
      if (leans(after) && after.mid > 0 && !strongUp(f) && !strongDown(f)) { out.none = true; out.fc = after; out.note = "No signal. The " + name + " ends " + shortDate(cr.end) + ", and the past leans towards a rise after a close, but too few crates agree for it to count as a pattern. " + evidence(after); return out; }
    }
    const two = over(f, 14);
    // Items of this kind kept getting cheaper in mesos (a new crate's pieces while it is still open, mostly).
    // That is not a dip to wait out: the best price for now is today's.
    if (strongDown(f) && cheaper(f)) { out.plan = "sell"; out.note = evidence(f) + inMesos(f) + " So the price is unlikely to be better next week than it is now." + (two && two.mid <= f.mid - 0.03 ? " " + twoWeeks(f, two) : ""); return out; }
    if (dip) return rebound();
    if (strongUp(f)) {
      // how long to hold: two weeks when the lead kept growing past the first week, one week otherwise
      const more = strongUp(two) && two.mid >= f.mid + 0.03;
      out.plan = "keep"; out.holdTo = addDays(today, more ? 14 : 7); if (s.phase === "fresh") out.reviewBy = addDays(cr.end, 10);
      out.note = evidence(f) + (two ? " " + twoWeeks(f, two) + (more ? "" : two.mid <= f.mid - 0.03 ? " The gain came in the first week, so that is the time to sell." : "") : "");
      return out;
    }
    // Trailing the market is not a fall: in a rising market most of these still gained in mesos, so it is no reason to sell.
    if (strongDown(f)) { out.none = true; out.note = "No signal. " + evidence(f) + inMesos(f) + " Trailing a rising market is not the same as falling, so this is not a reason to sell; it only says there may be better places for the mesos."; return out; }
    // nothing over one week, but a clear lean over two: act on the longer view
    if (strongUp(two)) { out.plan = "keep"; out.holdTo = addDays(today, 14); out.note = "Over one week the past does not lean. " + twoWeeks(f, two) + " " + evidence(f); return out; }
    // The closest pool leans but too few crates are behind it. Look at wider pools for the same kind of item:
    // every price level with the same recent move, then every move at this level, then the whole tier. A wider
    // pool counts only when it is backed in its own right and leans the same way.
    if (leans(f) && !backed(f) && f.used >= 3) {
      for (const how of (f.used >= 4 ? ["any", 3, 2] : [2])) {
        const w = wider(f, how); if (!w || (w.mid > 0) !== (f.mid > 0)) continue;
        const tail = " Items exactly like this one lean the same way, but there are too few of them to count on their own.";
        if (strongDown(w) && cheaper(w)) { out.plan = "sell"; out.fc = w; out.note = evidence(w) + inMesos(w) + " So the price is unlikely to be better next week than it is now." + tail; return out; }
        if (strongUp(w)) { out.plan = "keep"; out.holdTo = addDays(today, 7); out.fc = w; out.note = evidence(w) + tail; return out; }
      }
    }
    // no signal: say whether that is because nothing leaned, or because something leaned but is not backed widely enough
    out.none = true;
    out.note = (leans(f) && !backed(f) ? "No signal: the past leans one way, but too few crates agree for it to count as a pattern. " : "No signal: the past does not lean either way. ") + evidence(f);
    return out;
  }
  function planFor(c, pr, today, now) {
    if (c && (c.plan || c.buy || c.sell)) return c;       // a hand-set plan still wins, though none is saved now
    return Object.assign({}, c || {}, autoPlan(c, pr, today, now));
  }

  // Value of today's holdings on each past day. Days an item has no price yet use its first known price.
  function portfolioSeries(views, days) {
    const items = views.filter((v) => v.p != null).map((v) => ({ q: v.h.qty, h: v.hist.length ? v.hist : [[todayStr(), v.p]], p: v.p }));
    const set = new Set(); for (const it of items) for (const x of it.h) set.add(x[0]);
    const today = todayStr(); set.add(today);
    let dates = [...set].sort(); if (days) { const cut = addDays(today, -days); dates = dates.filter((d) => d >= cut); }
    return dates.map((d) => {
      let t = 0;
      for (const it of items) { let v = it.h[0][1]; for (const x of it.h) { if (x[0] <= d) v = x[1]; else break; } if (d === today) v = it.p; t += v * it.q; }
      return [d, t];
    });
  }

  // Good buys: each screen is one reason the market may be underpricing something.
  function goodBuys(today) {
    const st = crateStats(), out = { zone: [], watch: [], ending: [], dip: [], climb: [], scarce: [] };
    for (const s in catalog) {
      const c = catalog[s], pr = prices.items[s]; if (!pr || !(pr.p > 0)) continue;
      const p = pr.p, tr = trend7(pr, today), row = { slug: s, c, pr, p, tr };
      if (c.buy && c.plan !== "sell") {
        // A hand-set buy level puts the item on exactly one screen: in its zone, or waiting above it.
        const hit = p <= c.buy, over = Math.max(1, Math.round((p / c.buy - 1) * 100));
        out[hit ? "zone" : "watch"].push(Object.assign({ why: (hit ? "At or under the buy level of " + full(c.buy) + " set for it." : "Buy level " + full(c.buy) + ". Today's price is " + over + "% above it.") + (c.note ? " " + c.note : ""), score: c.buy / p }, row));
        continue;
      }
      if (c.plan === "sell") continue;
      const cr = c.c ? crates[c.c] : null, k = c.c ? st[c.c] : null; if (!cr || !k) continue;
      const mult = p / k.floor, left = daysBetween(today, cr.end);
      if (left >= 0 && left <= 7 && mult >= 1.5 && (tr == null || tr <= 0.05))
        out.ending.push(Object.assign({ why: "Its crate ends " + shortDate(cr.end) + ", so no new copies after that" + (tr != null && tr < -0.05 ? ", and it is down " + pctTxt(tr) + " this week." : ".") + " Earlier crates hit their low mid-window and rose into the end.", score: mult * (1 - (tr || 0)) }, row));
      else if (left < 0 && left >= -10 && tr != null && tr <= -0.2 && mult >= 2)
        out.dip.push(Object.assign({ why: "Down " + pctTxt(tr) + " in the week after its crate ended. Winners from earlier crates dipped 20 to 26% here and recovered in about 8 days. Weak items did not, so judge the look.", score: -tr * mult }, row));
      else if (left < -10 && tr != null && tr >= 0.1 && mult >= 2)
        out.climb.push(Object.assign({ why: "Supply ended " + shortDate(cr.end) + " and it is up " + pctTxt(tr) + " this week. Nothing new can be opened, so each sale thins what is left.", score: tr * Math.log(mult + 1) }, row));
      else if (pr.l > 0 && k.scarce && pr.l <= k.scarce && mult <= 1.3 && left < 0)
        out.scarce.push(Object.assign({ why: "Only " + full(pr.l) + " listings seen, among the fewest in its crate, yet it costs the same as the commons. Either overlooked or unwanted: look at it in game first.", score: k.scarce / pr.l }, row));
    }
    for (const k in out) out[k].sort((a, b) => b.score - a.score);
    return out;
  }
  const SCREENS = [
    ["zone", "In its buy zone", "Items with a hand-set buy level that are trading at or below it."],
    ["watch", "Above its buy level", "Items with a hand-set buy level that cost more than it today, closest first."],
    ["ending", "Crate ends within a week", "Rarer items whose supply is about to stop."],
    ["dip", "Dipped right after its crate ended", "The pattern earlier winners showed before recovering."],
    ["climb", "Old crate, still climbing", "No new supply, and buyers are paying more each week."],
    ["scarce", "Scarce but priced like a common", "The least obvious ones. Few copies exist, but nobody has bid them up."],
  ];
  function renderBuys() {
    const root = $("#buysBody"); if (!root) return;
    const g = goodBuys(todayStr()); root.replaceChildren();
    let any = false;
    for (const [key, title, sub] of SCREENS) {
      const rows = g[key].slice(0, 8); if (!rows.length) continue; any = true;
      const sec = el("section", { class: "panel card" }, el("h3", { text: title }), el("p", { text: sub }));
      const list = el("div", { class: "buy-list" });
      for (const r of rows) list.append(el("div", { class: "buy" },
        el("div", { class: "nm" }, el("b", { text: r.c.n }), el("span", null, r.c.c ? el("i", { class: "tag", style: "font-style:normal", text: r.c.c }) : null, r.why)),
        el("div", { class: "num" }, el("b", { text: kfmt(r.p) }), r.tr != null ? el("span", { class: "delta " + (r.tr > 0 ? "up" : r.tr < 0 ? "down" : "flat"), text: (r.tr > 0 ? "▲ " : r.tr < 0 ? "▼ " : "") + pctTxt(r.tr) + " in 7 days" }) : el("span", { class: "delta flat", text: "no trend yet" }))));
      sec.append(list); if (g[key].length > rows.length) sec.append(el("div", { class: "msg", text: (g[key].length - rows.length) + " more match this screen." }));
      root.append(sec);
    }
    if (!any) root.append(el("section", { class: "panel card" }, el("p", { text: "Nothing passes the screens at today's prices." })));
  }

  /* ---------- asking price: how long a listing is likely to wait ---------- */
  // An estimate, centred on today's price `p0`, from two records:
  //   share(x)   share of recent sales that went at x or higher. The middle half of sale prices (the
  //              tracker's `q`, around its sale median `sp`) fixes how fast that share falls as x rises; the
  //              tails follow a log-logistic curve. A band tighter than 4% each way is widened to 4%, because
  //              prices that bunch on a round number make the saved band look narrower than sales are.
  //   sellRate   share of the listings Cozy has seen that ended in a sale (`sd` / `l`). Most shops ask more
  //              than buyers pay, so this is usually low.
  //   daily(x)   chance a listing at x sells in a day. The typical shop is taken to ask at the top of the
  //              middle half of sale prices and to sell at sellRate a day; the odds then move with x exactly
  //              as the odds of a sale being at x or higher do. It cannot beat the pace of sales (`v`).
  //   wait(x), chance(x, days)   the days by which half of such listings have sold, and the chance it has sold by then.
  // The weak points are the assumed asking price of the typical shop and treating a listing Cozy saw as
  // one day on sale, so the wait is rough; the direction and steepness come from the sale records.
  function sellModel(pr, p0) {
    if (!pr || !(p0 > 0) || !pr.q || !(pr.q[0] > 0) || !(pr.q[1] > 0) || !(pr.l >= 100) || !(pr.sd >= 5) || pr.sd >= pr.l) return null;
    const sp = pr.sp > 0 ? pr.sp : p0, MIN = Math.log(1.04), L3 = Math.log(3), rate = pr.sd / pr.l, base = rate / (1 - rate);
    const up = Math.max(MIN, Math.log(Math.max(pr.q[1], sp) / sp)), dn = Math.max(MIN, Math.log(sp / Math.min(pr.q[0], sp)));
    const tilt = (x) => { const d = Math.log(x / p0); return Math.exp(L3 * d / (d >= 0 ? up : dn)); };   // odds against a sale being at x or higher
    const share = (x) => 1 / (1 + tilt(x));
    const cap = pr.v > 0 ? 1 - Math.exp(-pr.v) : 0.98;
    const daily = (x) => { const odds = 3 * base / tilt(x); return Math.min(cap, odds / (1 + odds)); };
    const wait = (x) => -Math.LN2 / Math.log(1 - daily(x));        // days by which half of such listings have sold
    const chance = (x, days) => 1 - Math.pow(1 - daily(x), days);
    // the highest price that still has an even chance of selling within `days`
    const priceFor = (days) => { let lo = p0 * 0.4, hi = p0 * 2.5; for (let i = 0; i < 44; i++) { const mid = Math.sqrt(lo * hi); if (chance(mid, days) >= 0.5) lo = mid; else hi = mid; } return lo; };
    return { p0, perDay: pr.v || 0, listed: pr.l, sold: pr.sd, rate, lo: p0 * Math.exp(-dn), hi: p0 * Math.exp(up), share, daily, wait, chance, priceFor };
  }

  window.KSBMarket = { planFor, autoPlan, marketPace: () => { const cy = cyc(), st = cy && cy.states[cy.now[0]]; return st ? { pace: cy.now[0], text: PACE_TXT[cy.now[0]], move: cy.now[1], day: cy.now[2], base: st.base, days: st.days, runs: st.runs } : null; }, forecast, situation, marketWeek, trend7, crateStats, trash, portfolioSeries, goodBuys, renderBuys, addDays, sellModel };
})();
