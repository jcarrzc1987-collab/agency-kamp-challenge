"""Turn stream_recap.py output into the data files behind the dashboard ({rows, meta})."""
import json, os
from collections import Counter
from datetime import datetime, timedelta
from stream_recap import run, ET

SRC = "data/kamp-live-orders-sample.csv"
res, kept = run(SRC)
code = open("stream_recap.py").read()
me = open(__file__).read()
meta = [{"label": "stream_recap.py", "value": code, "type": "code", "lang": "python"},
        {"label": "build_data.py", "value": me, "type": "code", "lang": "python"},
        {"label": "Input", "value": "kamp-live-orders-sample.csv (2,002 data rows)"}]
os.makedirs("output/dashboard", exist_ok=True)
dump = lambda name, rows: json.dump({"rows": rows, "meta": meta}, open(f"output/dashboard/{name}.json", "w"), indent=1)

start = datetime(2026, 11, 14, 19, 0, tzinfo=ET)
first = {}
for r in sorted(kept, key=lambda r: r["ts"]):
    first.setdefault(r["buyer"], r["ts"])
newb = Counter(int((t - start).total_seconds() // 600) for t in first.values())

# flash sale: Paint Marker orders carrying the 25% discount
pm = [r for r in kept if r["pid"] == "P107"]
sale = [r for r in pm if abs(r["discount"] - 0.25 * r["gross"]) < 0.01]
s0, s1 = min(r["ts"] for r in sale), max(r["ts"] for r in sale)
win = (s1 - s0).total_seconds() / 60
ins = [r for r in pm if s0 <= r["ts"] <= s1]
out = [r for r in pm if not s0 <= r["ts"] <= s1]

blocks = []
for B in res["blocks"]:
    top = next(iter(B["by_product"].items()))
    blocks.append(dict(block=B["start"], end=B["end"], net_gmv=B["gmv"], orders=B["orders"], units=B["units"],
                       discounts=B["discount"], cancelled_value=B["lost_cancel"], refunded_value=B["lost_refund"],
                       top_product=top[0], top_product_gmv=top[1], new_buyers=newb[B["i"]],
                       flash_sale="yes" if B["start"] in ("20:30", "20:40") else "no"))
dump("blocks", blocks)

tot = res["summary"]["net_gmv"]
prods = []
for i, p in enumerate(res["products"], 1):
    placed = p["gmv"] + p["refunded"] + p["cancelled"]
    prods.append(dict(rank=i, product=p["name"], net_gmv=p["gmv"], share_pct=round(100 * p["gmv"] / tot, 1),
                      units=p["units"], orders=p["orders"], discounts=p["discount"],
                      refunded_value=p["refunded"], cancelled_value=p["cancelled"],
                      refund_rate_pct=round(100 * p["refunded"] / placed, 1),
                      gmv_if_refunds_kept=round(p["gmv"] + p["refunded"], 2)))
dump("products", prods)

why = {
    "test_excluded": ("Excluded", "Marked 'TEST ORDER do not ship', placed 19 min before the stream, buyer B0000. Not a sale.", -12.0),
    "duplicate_dropped": ("Dropped 2nd copy", "Same order ID and every field identical: an export double-write, not a second purchase. It was refunded anyway.", 0.0),
    "price_cleaned": ("Fixed", "'$6.00' is the same $6 list price as every other Sticker Sheet row; stripped the symbol.", 6.0),
    "status_normalised": ("Fixed", "' Completed ' is 'completed' with stray spaces and a capital; counting it as kept.", 19.0),
    "qty_imputed": ("Kept as qty 1, flagged", "Blank quantity on a completed $6 order with no discount. 1 is by far the most common quantity, and dropping a completed sale understates GMV. Worst case error: a few dollars.", 6.0),
    "timestamp_fixed": ("Fixed", "US-style '11/14/2026 08:47 PM' with no time zone; read it as Eastern like the rest. It sits between orders at 20:47:00 and 20:47:13, which confirms it.", 6.0),
}
clean = []
for c in res["cleaning"]:
    d, w, impact = why[c["rule"]]
    clean.append(dict(order_id=c["order_id"], issue=c["detail"], decision=d, reason=w, gmv_effect=impact))
for st, n, v, reason in [
    ("cancelled", res["summary"]["cancelled_orders"], res["summary"]["cancelled_value"],
     "Never paid or shipped. Excluded from GMV; shown on the chart as lost value."),
    ("refunded", res["summary"]["refunded_orders"], res["summary"]["refunded_value"],
     "Money went back to the buyer, so it is not sales. Excluded from GMV but tracked per product, because refunds point at product problems."),
]:
    clean.append(dict(order_id=f"{n} orders", issue=f"status = {st}", decision="Excluded",
                      reason=reason, gmv_effect=-v))
dump("cleaning", clean)

s = res["summary"]
p2, p3 = prods[1], prods[2]
summary = dict(**s,
               stream_minutes=180,
               gmv_per_min=round(tot / 180, 2),
               cancel_refund_share_pct=round(100 * (s["cancelled_value"] + s["refunded_value"]) / s["placed_gmv_incl_cancel_refund"], 1),
               peak_block=max(blocks, key=lambda b: b["net_gmv"])["block"],
               peak_block_gmv=max(b["net_gmv"] for b in blocks),
               low_block=min(blocks, key=lambda b: b["net_gmv"])["block"],
               low_block_gmv=min(b["net_gmv"] for b in blocks),
               first_hour_gmv=round(sum(b["net_gmv"] for b in blocks[:6]), 2),
               second_hour_gmv=round(sum(b["net_gmv"] for b in blocks[6:12]), 2),
               third_hour_gmv=round(sum(b["net_gmv"] for b in blocks[12:]), 2),
               new_buyers_first_2h=sum(b["new_buyers"] for b in blocks[:12]),
               new_buyers_last_hour=sum(b["new_buyers"] for b in blocks[12:]),
               new_buyers_per_block_first_2h=round(sum(b["new_buyers"] for b in blocks[:12]) / 12, 0),
               new_buyers_per_block_last_hour=round(sum(b["new_buyers"] for b in blocks[12:]) / 6, 0),
               repeat_buyers=sum(1 for v in Counter(r["buyer"] for r in kept).values() if v > 1),
               sale_start=s0.strftime("%H:%M"), sale_end=s1.strftime("%H:%M"),
               sale_minutes=round(win, 0),
               sale_orders=len(ins), sale_units=sum(r["qty"] for r in ins),
               sale_gmv=round(sum(r["net"] for r in ins), 2),
               sale_discount=round(sum(r["discount"] for r in ins), 2),
               sale_units_per_min=round(sum(r["qty"] for r in ins) / win, 1),
               base_units_per_min=round(sum(r["qty"] for r in out) / (180 - win), 1),
               sale_lift_x=round((sum(r["qty"] for r in ins) / win) / (sum(r["qty"] for r in out) / (180 - win)), 1),
               p2_p3_gap=round(p2["net_gmv"] - p3["net_gmv"], 2),
               top_product=prods[0]["product"], top_share_pct=prods[0]["share_pct"],
               top_blocks_led=sum(1 for b in blocks if b["top_product"] == prods[0]["product"]),
               easel_refund_rate_pct=next(p["refund_rate_pct"] for p in prods if p["product"].startswith("Mini Easel")),
               avg_refund_rate_pct=round(100 * s["refunded_value"] / s["placed_gmv_incl_cancel_refund"], 1),
               rows_cleaned=len(res["cleaning"]))
dump("summary", [summary])
print(json.dumps(summary, indent=1))
