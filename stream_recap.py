#!/usr/bin/env python3
"""Post-stream recap: clean a live-shopping order export and compute GMV.

Usage:  python3 stream_recap.py orders.csv [--start 19:00] [--hours 3] [--out out_dir]

GMV here = qty * unit_price - discount, for orders that were kept
(status == completed). Cancelled and refunded orders are excluded from
net GMV but reported separately so nothing disappears silently.
"""
import argparse, csv, json, os, re, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

ET = timezone(timedelta(hours=-5))  # stream ran in US Eastern (EST, -05:00)


def parse_ts(raw):
    raw = raw.strip()
    try:
        return datetime.fromisoformat(raw).astimezone(ET), None
    except ValueError:
        pass
    for fmt in ("%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=ET), f"timestamp '{raw}' parsed as {fmt}, assumed ET"
        except ValueError:
            continue
    return None, f"unparseable timestamp '{raw}'"


def money(raw):
    clean = re.sub(r"[^0-9.\-]", "", raw or "")
    return (float(clean) if clean else None), (clean != (raw or "").strip())


def run(path, start_hm="19:00", hours=3):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8-sig")))
    log = []          # (rule, order_id, detail)
    seen = {}
    kept, cancelled, refunded = [], [], []

    for r in rows:
        oid = r["order_id"].strip()
        # 1. exact duplicates (same id and every field identical) -> keep first
        sig = tuple(v.strip() for v in r.values())
        if oid in seen:
            if seen[oid] == sig:
                log.append(("duplicate_dropped", oid, "exact duplicate row"))
                continue
            log.append(("id_conflict", oid, "same order_id, different contents; kept both"))
        seen[oid] = sig

        # 2. test orders
        if "TEST" in oid.upper() or "test order" in r["product_name"].lower():
            log.append(("test_excluded", oid, r["product_name"]))
            continue

        # 3. status normalisation
        status = r["status"].strip().lower()
        if status != r["status"]:
            log.append(("status_normalised", oid, f"'{r['status']}' -> '{status}'"))

        # 4. timestamps
        ts, note = parse_ts(r["timestamp"])
        if note:
            log.append(("timestamp_fixed" if ts else "timestamp_bad", oid, note))
        if ts is None:
            continue

        # 5. money fields
        price, fixed = money(r["unit_price"])
        if fixed:
            log.append(("price_cleaned", oid, f"'{r['unit_price']}' -> {price:.2f}"))
        disc, fixed = money(r["discount"])
        if fixed:
            log.append(("discount_cleaned", oid, f"'{r['discount']}' -> {disc}"))
        disc = disc or 0.0

        # 6. quantity
        q = r["qty"].strip()
        if not q.isdigit() or int(q) <= 0:
            log.append(("qty_imputed", oid, f"qty '{q}' -> 1 (line had price and no discount; 1 is the modal qty)"))
            q = "1"
        qty = int(q)

        gross = qty * price
        if disc > gross or disc < 0:
            log.append(("discount_out_of_range", oid, f"discount {disc} vs gross {gross}"))
            disc = min(max(disc, 0), gross)

        rec = dict(order_id=oid, ts=ts, buyer=r["buyer_id"].strip(), pid=r["product_id"].strip(),
                   name=r["product_name"].strip(), qty=qty, price=price, discount=disc,
                   gross=gross, net=round(gross - disc, 2), status=status)
        {"completed": kept, "cancelled": cancelled, "refunded": refunded}.get(status, cancelled).append(rec)
        if status not in ("completed", "cancelled", "refunded"):
            log.append(("unknown_status", oid, status))

    # timeline
    day = (kept or cancelled or refunded)[0]["ts"].date()
    h, m = map(int, start_hm.split(":"))
    start = datetime(day.year, day.month, day.day, h, m, tzinfo=ET)
    nblocks = hours * 6
    block = lambda ts: int((ts - start).total_seconds() // 600)

    blocks = [dict(i=i, start=(start + timedelta(minutes=10 * i)).strftime("%H:%M"),
                   end=(start + timedelta(minutes=10 * i + 10)).strftime("%H:%M"),
                   gmv=0.0, orders=0, units=0, discount=0.0, lost_cancel=0.0, lost_refund=0.0,
                   by_product=defaultdict(float)) for i in range(nblocks)]
    for rec in kept + cancelled + refunded:
        b = block(rec["ts"])
        if not 0 <= b < nblocks:
            log.append(("outside_stream", rec["order_id"], rec["ts"].isoformat()))
            continue
        B = blocks[b]
        if rec["status"] == "completed":
            B["gmv"] += rec["net"]; B["orders"] += 1; B["units"] += rec["qty"]; B["discount"] += rec["discount"]
            B["by_product"][rec["name"]] += rec["net"]
        elif rec["status"] == "refunded":
            B["lost_refund"] += rec["net"]
        else:
            B["lost_cancel"] += rec["net"]
    for B in blocks:
        B["by_product"] = {k: round(v, 2) for k, v in sorted(B["by_product"].items(), key=lambda x: -x[1])}
        for k in ("gmv", "discount", "lost_cancel", "lost_refund"):
            B[k] = round(B[k], 2)

    prod = defaultdict(lambda: dict(gmv=0.0, units=0, orders=0, discount=0.0, refunded=0.0, cancelled=0.0))
    for rec in kept:
        p = prod[rec["name"]]; p["gmv"] += rec["net"]; p["units"] += rec["qty"]; p["orders"] += 1; p["discount"] += rec["discount"]
    for rec in refunded: prod[rec["name"]]["refunded"] += rec["net"]
    for rec in cancelled: prod[rec["name"]]["cancelled"] += rec["net"]
    products = sorted(({"name": k, **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in prod.items()),
                      key=lambda x: -x["gmv"])

    total = round(sum(r["net"] for r in kept), 2)
    summary = dict(
        rows_in_file=len(rows), completed_orders=len(kept),
        cancelled_orders=len(cancelled), refunded_orders=len(refunded),
        net_gmv=total,
        gross_before_discounts=round(sum(r["gross"] for r in kept), 2),
        discounts=round(sum(r["discount"] for r in kept), 2),
        cancelled_value=round(sum(r["net"] for r in cancelled), 2),
        refunded_value=round(sum(r["net"] for r in refunded), 2),
        placed_gmv_incl_cancel_refund=round(total + sum(r["net"] for r in cancelled + refunded), 2),
        units=sum(r["qty"] for r in kept),
        buyers=len({r["buyer"] for r in kept}),
        aov=round(total / len(kept), 2),
    )
    return dict(summary=summary, blocks=blocks, products=products,
                cleaning=[dict(rule=a, order_id=b, detail=c) for a, b, c in log],
                cleaning_counts=dict(Counter(a for a, _, _ in log))), kept


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv"); ap.add_argument("--start", default="19:00")
    ap.add_argument("--hours", type=int, default=3); ap.add_argument("--out", default="recap_out")
    a = ap.parse_args()
    res, kept = run(a.csv, a.start, a.hours)
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "recap.json"), "w"), indent=2, default=str)
    with open(os.path.join(a.out, "gmv_by_10min.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["block_start", "block_end", "net_gmv", "orders", "units", "discounts", "cancelled_value", "refunded_value"])
        for B in res["blocks"]:
            w.writerow([B["start"], B["end"], f'{B["gmv"]:.2f}', B["orders"], B["units"], f'{B["discount"]:.2f}', f'{B["lost_cancel"]:.2f}', f'{B["lost_refund"]:.2f}'])
    with open(os.path.join(a.out, "cleaning_log.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["rule", "order_id", "detail"]); w.writeheader(); w.writerows(res["cleaning"])
    s = res["summary"]
    print(f"Net GMV ${s['net_gmv']:,.2f} from {s['completed_orders']} orders · top: " +
          ", ".join(f"{p['name']} ${p['gmv']:,.0f}" for p in res["products"][:3]))
    print("Cleaning:", res["cleaning_counts"])
