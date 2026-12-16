# KAMP Live: stream recap

Analysis of a 3-hour live shopping stream (Sat Nov 14, 7:00–10:00 PM ET) for a made-up arts and crafts brand. The input is about 2,000 order rows in `data/kamp-live-orders-sample.csv`.

**Net GMV: $42,130.45** from 1,801 completed orders, 1,010 buyers and 2,586 units. Discounts given were $892.55.

## GMV per 10-minute block

GMV = qty × unit price − discount, for completed orders only. Times are Eastern, the stream's own clock.

| Block (ET) | Net GMV | Orders | Cancelled | Refunded |
|---|---:|---:|---:|---:|
| 7:00 | $1,468.50 | 63 | $162.00 | $29.10 |
| 7:10 | $2,308.90 | 110 | $161.80 | $54.00 |
| 7:20 | $2,341.65 | 95 | $167.40 | $110.10 |
| 7:30 | $3,113.05 | 118 | $114.70 | $166.00 |
| 7:40 | $2,687.60 | 105 | $56.00 | $56.10 |
| 7:50 | $2,364.10 | 103 | $111.00 | $354.65 |
| 8:00 | $2,306.35 | 105 | $97.00 | $68.00 |
| 8:10 | $2,681.25 | 107 | $239.00 | $236.00 |
| 8:20 | $2,747.70 | 116 | $159.60 | $160.00 |
| **8:30** | **$3,219.55** | 152 | $367.80 | $239.00 |
| 8:40 | $3,086.10 | 137 | $38.15 | $75.40 |
| 8:50 | $2,010.80 | 87 | $104.00 | $254.80 |
| 9:00 | $2,060.20 | 76 | $157.20 | $155.00 |
| 9:10 | $1,804.45 | 83 | $36.70 | $134.00 |
| 9:20 | $1,486.60 | 77 | $86.35 | $93.80 |
| 9:30 | $1,896.45 | 91 | $126.00 | $91.65 |
| 9:40 | $2,124.00 | 79 | $241.00 | $105.00 |
| 9:50 | $2,423.20 | 97 | $94.20 | $200.00 |

Full table: `output/gmv_by_10min.csv`.

## Top 3 products by GMV

1. **Watercolor Pan Kit**: $12,142.20 (28.8% of GMV). It was the best seller in 16 of the 18 blocks.
2. **Glitter Gel Pen Set (24 ct)**: $6,299.40
3. **Mini Easel Bundle**: $6,286.60

Second and third are only $12.80 apart. If refunds counted as sales, the Easel would pass the Gel Pens, because it had the highest refund rate (9.0% of placed value against 5.5% overall). So the order of #2 and #3 depends on how refunds are treated.

## How the messy rows were handled

| Issue | Rows | Decision | Why |
|---|---|---|---|
| Cancelled orders | 111 ($2,519.90) | Excluded from GMV | Never paid or shipped. Still reported as lost value. |
| Refunded orders | 88 ($2,582.60) | Excluded from GMV | The money went back to the buyer. Still tracked per product, since refunds point at product problems. |
| Exact duplicate row (`KO-10301`) | 1 | Dropped the second copy | Same order ID and every field identical, so it's an export double-write, not a second purchase. |
| Test order (`KO-TEST1`) | 1 | Excluded | Marked "TEST ORDER do not ship", placed before the stream, buyer `B0000`. |
| Price written as `$6.00` (`KO-10700`) | 1 | Stripped the symbol | Same $6 list price as every other Sticker Sheet row. |
| Status ` Completed ` (`KO-10900`) | 1 | Trimmed and lowercased | Same as `completed`, with stray spaces and a capital letter. |
| Timestamp `11/14/2026 08:47 PM` (`KO-11300`) | 1 | Parsed and read as Eastern | No time zone given. Its order number sits between orders placed at 8:47, which fits. |
| Blank quantity (`KO-11100`) | 1 | Kept as qty 1 and flagged | A completed $6 order with no discount. 1 is by far the most common quantity, and dropping a completed sale understates GMV. Worst-case error is a few dollars. |

Counting every order placed, cancelled and refunded included, gives $47,232.95. Choosing between that and $42,130.45 is the main judgment call. All the other fixes together move the total by less than $40. Every decision is logged row by row in `output/cleaning_log.csv`.

## Note to the host: what to push next stream

1. **Open with the Watercolor Pan Kit.** The first block was the slowest of the night, so put the hero product first while people are arriving.
2. **Run the flash sale again, but move it.** 25% off Paint Markers (8:35–8:44 PM) sold markers about 7× faster than the rest of the night: 75 units and $900 kept for $300 in discounts. It ran when sales were already strong. Try it during the 9:10–9:30 dip to see whether it can lift a slow patch.
3. **Plan the third hour for regulars.** First-time buyers fell from about 70 per block to about 29 after 8:50, and the third hour kept $11,795 against $16,052 in the second. Add-ons and bundles for people who already bought fit that audience better. Ending at 2½ hours is another option.
4. **Show more of the Mini Easel Bundle before pushing it.** It is the priciest item and a top-3 seller, but it had the highest refund rate.

These patterns come from one stream. Changing one thing at a time next stream will show what actually works.

## Run it after every stream

```bash
python3 stream_recap.py path/to/export.csv --start 19:00 --hours 3 --out output/
```

The script uses only the Python standard library. It writes:

- `gmv_by_10min.csv`: net GMV, orders, units, discounts, and cancelled and refunded value per block
- `cleaning_log.csv`: every fix it made, and why
- `recap.json`: totals, product ranking and blocks, all in one file

Its rules look for kinds of problems, not for these particular order IDs, so they work on a new export:

- exact duplicate rows
- test orders
- currency symbols in prices
- stray spaces and capitals in statuses
- blank or zero quantities
- other timestamp formats
- discounts larger than the line
- orders outside the stream window
- unknown statuses

`build_dashboard_data.py` turns the same results into the data files in `output/dashboard/` that feed the interactive dashboard.

## Dashboard code

`dashboard/index.html` is the page code of the interactive recap dashboard: the 10-minute chart, new-buyer chart, product podium and tables. It is built for Claude's dashboard viewer, which provides the `dash` and `d3` objects and loads the data files in `output/dashboard/`, so it does not run on its own if opened directly in a browser.
