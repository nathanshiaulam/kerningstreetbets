# Kerning Street Bets

A portfolio tracker for MapleStory Classic World cash items: what you hold, what it is worth, and when to sell.

- `index.html` is the portfolio app. It is served by GitHub Pages.
- `data/prices.json` holds the latest price and a short history per item. `data/catalog.json` holds item names, crates, and the sell plan for each.
- `scripts/refresh-prices.mjs` refreshes prices from a public tracker on a schedule (`.github/workflows/prices.yml`) and writes `data/refresh-log.json` so each run can be checked.
- Prices marked with a `t` field came from Cozy Markets and are kept for 18 hours before the tracker may replace them.

## Market rules

`market.js` gives every crate item a plan when no hand-set plan exists in the catalog. It uses the crate's end date, about a week of price change, the price most commons in that crate sit at, and listing counts. The same data drives the portfolio value chart and the Good buys page (`#buys`). Hand-set plans in `data/catalog.json` always win, and automatic signals are labelled as automatic.

## Inventory scanner

`scan-core.js` and `scan.js` read a shared MapleStory window (or uploaded screenshots) in the browser. Nothing is uploaded.

- Frames with no tooltip build a map of the inventory: the grid is found from the red line under the tabs, each slot is fingerprinted, and scrolled views are stitched by their overlapping rows.
- Scrolling is followed frame by frame. Between full looks (about six a second) a quick path reads only the inventory's corner of each frame, and only when it changed, so a fast scroll is still seen one or two rows at a time. A view is placed where most of its slots agree with the map; a few may disagree (the pointer over one, a half-covered edge).
- If the list still jumps further than a view can be matched, the new place starts its own stretch of rows. The page says there is a gap, and the stretches join as soon as scrolling back shows how they overlap.
- A scan can stay open while the inventory changes (items sold, moved, pulled from crates). A slot's old reading is retired once a different one has been seen at two or more screen positions and the old one has not been seen for a few frames; a pointer parked on one spot only ever gives a slot one position, so it cannot retire a real reading. Two stretches that share many items at one offset and nowhere else are joined even when too many slots differ for the usual test, each slot keeping its newest reading. Before this, a changed inventory left two stretches of the same rows and every item was counted twice.
- The scanner learns icons from your own scans. The first time an item is named by a hover, the pick-list or a typed name, its slot picture is saved in the browser (`ksb.icons.v1`, up to 500) and names that item on sight from then on. This covers a new crate before any outside icon source has it, and it survives the item leaving the portfolio. Clearing a row's name forgets its picture, typing a new one replaces it, and "Forget learned icons" clears them all. Learned icons stay in that browser; they are not part of the portfolio export.
- The scan panel shows what the scan is worth so far, before any sync: every named, sellable kind at the price the portfolio would give it, with mesos on hand added when they are set, and each row shows its price. Unnamed kinds and kinds with no price are left out and counted in the note.
- When a slot's picture fits more than one icon about equally (rings from the same set share a picture, as do the two Auto Move skills), the row gets a pick-list of the candidates in place of the name box, nearest first, with "None of these" to type a name. Hovering the item in game still settles it.
- A slot counts as seen only when the white lines around it are visible, so a slot partly under a tooltip or the pointer is left as "not seen clearly" instead of being misread. A line also counts when it is tinted or painted over in a bright colour: the game puts a yellow-orange frame on a highlighted slot, and glowing icons (flames, sparkles) spill onto the lines beside them. The exception is the few icons wider than a slot (Tania Sword, Dark Musician Headphones, Cherub's Bow), which cover the line beside them: that line is excused when the slot on either side of it matches one of those icons in the dictionary. The same excuse covers icons from 30 px across that the game draws off-centre so they reach one line (Fluffy Cat Hood), but only when the rest of the box is showing and the icon matches the dictionary closely.
- An item is counted only once its slot has been seen in a view that held still, or at two screen positions as the list moved. A reading seen a single time in passing is not counted and cannot contradict a later view, and views are placed by trusted readings. So a frame caught half-way through a redraw cannot add items or shift the rows after it; the cost is that a very fast scroll loses its place (low beep, "gap in the scan") or leaves slots under "Not read yet" until they are scrolled over again. Every captured frame is read (30 a second).
- Slots that were never read are shown in a "Not read yet" box above the list, each with its row, its slot and the picture the scanner saw there, and are outlined on the preview while they are in view. The counts line says "every slot in these rows read" when there are none.
- When the list rests with never-seen slots under the item pop-up, the page says so and double-beeps, since the player is looking at the game. The list refreshes whenever any slot changes.
- Frames with a tooltip give a name: the left-most tooltip is the hovered item, its name line is read with Tesseract, and its icon is matched to the slots in the map.
- Quantities come from the map, not from hovers, so hovering an item twice, or hovering its second copy, changes nothing. Only unworn items (red badge) are counted.
- Synced rows keep their icon, and that icon names the same item on the next scan without a hover.

`fonts/` holds Sedgwick Ave Display, Big Shoulders Stencil and Figtree (SIL Open Font License 1.1), served with the site. The brick wall, taped bills and stickers are drawn in CSS; the site uses no game artwork.

`vendor/tesseract/` holds Tesseract.js 7.0.0, its LSTM WebAssembly cores and the English model, all Apache-2.0 (licences alongside).

Your portfolio is stored in your browser, not in this repository. Use Export in the app to back it up.

Prices from [Cozy Markets](https://cozy.markets), with sale records from the MapleStory Classic tracker. This is an independent fan project: it is not Cozy Markets, and it is not made, run or endorsed by Cozy Markets, Nexon or any tracker.

## Where an item sits

The Good buys page has a lookup for any cash item (`#buys/<slug>` links straight to one). It shows the item against its own saved history, its crate, and what it sells for. The price job keeps the tracker's record of sales for every item (`q` the middle half of sale prices, `sp` the sale median, `st` the share of listings that sold, `v` sales a day). `sh` is a hand-read comparison of asking prices and sale prices from one Cozy item page, with the time it was read.

The item panel has an **Asking price** block: a slider from 15% under today's price to 30% over, showing the share of recent sales at that price or higher, the time by which half of such listings sell, and the chance of a sale within 1, 3 and 7 days. It is an estimate (`sellModel` in `market.js`) built from two records. The tracker's middle half of sale prices (`q`) sets how fast the share of sales falls as the price rises. Cozy's count of listings seen against sales seen (`l`, `sd`) gives the share of listings that sell at all; a listing at the top of the usual sale range is given that chance per day, and the odds move with price the way sale prices are spread. The two weak points are the assumed asking price of the typical shop and treating one listing Cozy saw as one day on sale, so the waits are rough. The suggested price is the highest with an even chance of selling within 3 days, or within 1 day when the price is falling.

Some items also carry recent sales read from their own Cozy Markets page: the last sale, the middle and range of the sales read, and sometimes the middle and cheapest listing. They arrive two ways. A read saved with the prices (`sh` in `data/prices.json`, merged by `scripts/merge-sold.py`) reaches everyone; nothing reads those pages on a schedule, so it exists only for items someone looked up by hand. Or you paste a copied item page into the item panel ("Use the latest sales from Cozy Markets"), which stays in your browser. The newer of the two wins.

For 12 hours after a read, **the middle of the last eight sales stands in for the usual price**: in the row, the totals, the gain on what you paid and the asking-price slider. Cozy's usual price covers about a day of sales and is rebuilt every six hours, so it lags when an item moves; the last few sales do not. The row is tagged when recent sales run 5% or more away from the usual price, the price source says which price is shown, and a Hold or Sell now signal is marked "falling" or "rising" when recent sales have moved 7% or more against it.

The header shows when Cozy prices were last read (`cozy` in `data/prices.json`) beside a "Prices from Cozy Markets" link. They come from Cozy's [Data API](https://cozy.markets/developers): Cozy rebuilds its numbers at 00:00, 06:00, 12:00 and 18:00 UTC. GitHub's scheduler often starts jobs hours late or skips them, so `.github/workflows/cozy.yml` starts `scripts/cozy-api.py` every hour and the script asks Cozy only once the time Cozy gave for its next file has passed: about four requests a day, however many times it is started. A run started by hand from the Actions tab always asks. Each request sends back the saved ETag so an unchanged file costs nothing, and nothing is retried. The key is the repository secret `COZY_API_KEY` and is never written anywhere. Only tracked items are kept: the cash items in `data/catalog.json`, plus upgrade scrolls, throwing stars and cash-shop items, which join the catalog by the game's item id (`k` is `scroll`, `star` or `shop`). Equips and everything else are dropped, and Cozy's full file is not saved or committed, in line with its usage rules. Nothing reads Cozy's web pages automatically.

Buy levels (`buy` in the catalog) are hand-set for a short watch list and each note says when its level was set. An item at or under its level shows under "In its buy zone"; the rest show under "Above its buy level" with the gap. The levels follow one rule: for a price that is holding, the level is the bottom of the middle half of recent sales (`q`), so a buy there beats three in four recent buyers. For a price that fell 3% or more since the previous day, the level sits two more days of that daily drop below today's price, so an item is never in its zone only because it is falling. Levels go stale within a day or two in a moving market and need resetting after a fresh price read.

Holdings tagged TRASH are crate items to trade in for Aurora Stamps without regret. The test has two steps. First, what could be trash at all: the item drops at least as often as an even share of its crate (2% in a 50-piece crate; `r` in the catalog), is not an accessory (face or eye piece, earrings, ring; `f` in the catalog, from ms-classic.com's crate pages), and has no hand-set plan. Second, it has to behave like its crate's **reference bucket**: the cheapest third of those items, less any with under a quarter of the usual listings (a thinly listed piece is scarce, not trash). An item is trash when it is priced within 6% of the bucket's middle price or under it, and has not risen faster than the bucket over the week by more than 10 points. Measuring against the bucket, and not against a fixed "has not risen" rule, keeps the test working when the whole market moves: trash that rises 30% along with everything else is still trash, while a cheap piece rising faster than the trash has buyers of its own. A crate with too few plain items to form a bucket has no trash. A crate without its rates falls back to price alone, leaves out its least-listed tenth, and tags items TRASH? instead. All seven crates have their rates saved and each table adds to 100%. Nexon's own rate pages render in the browser and can't be read by a plain fetch, so the tables came from sites that reproduce them: maplestory-classic.com (Founder's, Aurora), meowdb.com (Nov 18, and a partial Nov 4 listing completed by elimination), gms-hub.com (Grand Launch) and mmoexp.com (Halloween).

## Price store

Every read of Cozy Markets is kept in flat JSON files, written by `scripts/store.py`:

- `data/recent.json` holds each read from the last 4 days as it was taken: the usual price and Cozy's "listings" and "sales" counts.
- `data/history/YYYY-MM.json` holds one value per item per day (last price, the two running totals, and the middle and quartiles of sale prices), for about four months. Older months are deleted.

When the counts only grow between two reads, their difference is what was sold and listed in between. `scripts/query.py` answers the usual questions from these files in a few lines each:

```
python3 scripts/query.py status
python3 scripts/query.py item "Tania Sword"
python3 scripts/query.py names "Tania Sword, Angel Halo"
python3 scripts/query.py movers --hours 24
python3 scripts/query.py fast --crate TANIA
python3 scripts/query.py movers --kind scroll
python3 scripts/query.py demand
python3 scripts/query.py gaps
python3 scripts/query.py crates
```

`scripts/cozy-api.py` feeds the store on every run. `scripts/merge-cozy.py <folder> [time]` does the same for crate lists typed in by hand.

## Holdings list

The list can be sorted by value, price, change since the previous reading, gain, rarity (the crate drop rate, rarest first), name or crate, in either direction; the choice is remembered in the browser. Each item can carry what you paid for one copy ("Paid each" in the item panel, accepting `650k`, `1.2m` or a plain number). It is saved by item under `cost` in the browser's portfolio, so it survives a fresh scan and travels with an exported file. With a cost entered, the row, the item panel and the header show the gain against today's price, and a recorded sale shows its profit.

On wide screens the item panel scrolls on its own and its form sits directly under the price.

The Profit and loss panel adds up every item with a cost: what you paid, what it is worth now, the gain on items still held, and the profit on recorded sales, with one bar per item to the right of the line when it is up and to the left when it is down. Items with no cost are counted as left out. A plan for saving this on a server (purchase lots, profit over time, the same portfolio on every device) is written up separately; nothing is saved outside the browser yet.

## Signals

No item has a hand-written plan. Every signal comes from `data/model.json`, built by `scripts/model.py` and rebuilt by the Cozy job whenever prices change.

For every crate item on every past day, the script notes the item's situation (where its crate is in its life, rare or common, its price against the crate's floor, its last week) and how its price moved over the next 7 days **against the market**: the middle 7-day change of all crate items over the same days is taken out first. Days in the same situation are pooled. The page (`market.js`) looks an item's situation up and words the result:

- **Hold**, **Hold to a date** or **Sell now** needs a typical move of 5% or more, most of the pool going that way, at least three crates behind it, and three quarters of those crates going that way on their own.
- **Sell at a top, hold a dip.** A sell signal is a call that the price is near a top, never a reaction to a fall. The model (`cycle` in `data/model.json`) splits history by the market's pace over the week before (flat or falling, rising steadily, rising fast) and measures, in mesos, what items did next.
  - *Take profit*: the item has run 30% or more ahead of the market over the week, and at today's pace such items ended 5%+ lower a week later at least twice as often as items in general (and at least 35% of the time, in most crates).
  - *Hold for rebound*: the item is 20% or more under its own two-week high, and at today's pace most items that far under were higher a week later. The panel gives the target (90% of the old high). A launch-week high in a crate that is still open is never treated as a high to wait for.
  - *Sell now* is left for items of a kind that kept getting cheaper in mesos (mostly a new crate's pieces while it is open). A group that only trailed a rising market gives no sell signal.
  - The page shows the market's pace and how much history it rests on. Dipped items have not risen faster than the rest, so a rebound depends on the market picking up again.
- **Wider pools.** When the closest group of past items leans one way but too few crates are behind it, the signal looks at wider groups of the same kind of item (every price level with the same recent move, then every move at that level, then the whole tier) and uses one only if it is backed in its own right and leans the same way. The item's panel says when a signal rests on a wider group.
- **List at.** With a fresh read of an item's sales, its panel shows a price just under the middle of the last eight sales, for selling soon.
- **Timing.** The model also measures each kind of situation over three days and over two weeks. A Hold carries a date: two weeks out when the lead kept growing past the first week, one week otherwise, and the item's panel says which. When one week shows no lean but two weeks do, the signal follows the longer view ("Hold to" a date two weeks out, or "Sell this week"). The signal is worked out afresh each day, so a Hold date moves on while the lean is still there.
- **Sell by** a date is trash while the Aurora stamp shop is open: any unworn crate item trades in for a stamp, trash prices have followed what a stamp is worth, and that support ends when the shop closes.
- **Sell anytime** is a crate item that passes the trash test above (or an item from no crate, whose supply never ends). Being near the floor is not enough: a cheap item that does not match its crate's trash goes to the model like any other.
- **No signal** is everything else, with the evidence shown either way.

The history is short (eight weeks, four closed crates, and a period in which every crate's floor rose from about 20k to 50k), so most items get no signal today. That is the honest reading, and it sharpens as more crates close.

The headline figure is the items at their latest prices plus the mesos on hand, with the split shown under it and the mesos as a striped segment of the bar. The mesos box takes `1,250,000`, `1.25m` or `650k`; recording a sale adds the sale price to it.

Under the signal bar, "By crate" shows how the item value is spread across crates, largest first, with each crate's share, value, item count and whether it has closed. Mesos on hand are not part of it. Clicking a crate shows only that crate in the holdings list (click it again, or the chip that appears, to clear it), and it combines with the signal filters. The signal bar and its legend are clickable the same way, and "No signal" is its own bucket, separate from "Sell anytime".

## Adding a new crate

New crate pieces reach the catalog on their own. The Cozy job adds any cash equip it has not seen: Cozy's file has no category, but it records stats and upgrade slots for ordinary equips and none for cash ones, and that picks them out. It saves the item's price, Cozy id, game id and the day it appeared. (The tracker job also adds cash items by name, but the tracker can lag a new crate by days.) The icon job then gives each piece a scanner signature: from the tracker's picture, or failing that from meowdb.com's icon CDN by game id (one request at a time, two seconds apart, each icon once ever, stopping for the run at any refusal), or from maplestory.io. (Cozy Markets' own icon files were tried on 2026-12-18 and refused the job's first request with a 403, so the job does not ask them.) Classic World numbers most cash equips its own way, so that second source only covers some; until a piece has a signature the scanner needs a hover to name it. The icon job runs daily and is also started by the tracker job whenever it adds items. What those jobs cannot know is which crate a piece belongs to and its drop rate, and the signals need both. That part is one command, from the rates Nexon publishes for the crate:

    python3 scripts/add-crate.py "DEC 2" --name "Dec 2 crate" --start 2026-12-02 --end 2026-12-15 crates/dec-2.txt

The file lists `Name | slot | rate` per line (see `crates/dec-2.txt`). The script refuses a list whose rates do not add up to 100%, fills in pieces already in the catalog, and adds the rest. `--end` is the last day of sale in Pacific time.
