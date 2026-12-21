"""Per-item tracking: builds the movement history and chart data for one product.
In preview mode the movements are generated sample data that always reconcile with
the item's current stock. In real mode, replace `movements()` with a Turso query on
inventory_transactions; `summarize()` stays the same."""
import random
from datetime import date, timedelta
from . import preview_data as d, store

PERIODS = [(30, "Last 30 days"), (90, "Last 90 days"), (180, "Last 6 months"), (365, "Last 12 months"), (0, "All time")]
DESTS = ["Kampala training centre", "Mukono outreach site", "Buhoma workshop", "Kanungu field office", "Kabale women's group"]
PEOPLE = ["Grace Wanjiru", "Mary Njeri", "Sarah", "Esther K."]
MIN_LEVEL = {"RF001": 3, "RF002": 15, "RF003": 50, "RF004": 10, "RF005": 5}
IN, OUT = ("Received", "Returned"), ("Issued", "Damaged")

def item(code):
    r = store.get_item(code)
    if r:
        return {"code": r["code"], "name": r["name"], "category": r["category"], "available": r["qty"],
                "status": store.status_of(r), "min_level": r["min_level"], "location": r["location"] or "-", "real": True}
    for c, name, cat, qty, status in d.items():
        if c == code:
            return {"code": c, "name": name, "category": cat, "available": qty, "status": status,
                    "min_level": MIN_LEVEL.get(c, 5), "location": "Main store"}
    return None

def movements(it):
    """Oldest-first list of events plus the opening balance."""
    if it.get("real"):
        evs = [{"date": date.fromisoformat(t["date"]), "type": t["type"], "qty": t["qty"], "balance": t["balance"],
                "who": t["who"], "place": t["place"]} for t in store.txns_for(it["code"])]
        if not evs:
            return [], it["available"]
        f = evs[0]
        return evs, (f["balance"] - f["qty"] if f["type"] in IN else f["balance"] + f["qty"])
    rng, today = random.Random(it["code"]), date.today()
    after, day, evs = it["available"], 0, []
    scale = max(3, it["available"] // 4)
    for _ in range(14):
        day += rng.randint(4, 14)
        t = rng.choice(["Issued", "Issued", "Issued", "Received", "Returned", "Damaged"])
        q = rng.randint(1, scale)
        if t == "Damaged":
            q = min(q, 2)
        if t in IN:
            if after <= 0:
                t = "Issued"
            else:
                q = min(q, after)
        who, place = rng.choice(PEOPLE), rng.choice(DESTS)
        if t == "Received":
            who, place = "Admin", "Supplier delivery"
        elif t == "Damaged":
            place = "Damage report"
        evs.append({"date": today - timedelta(days=day), "type": t, "qty": q, "balance": after, "who": who, "place": place})
        after = after - q if t in IN else after + q
    evs.reverse()
    return evs, after

def _top(counter, n=6):
    return sorted(counter.items(), key=lambda kv: -kv[1])[:n]

def detail(code, days=180):
    it = item(code)
    if not it:
        return None
    evs, opening = movements(it)
    today = date.today()
    cutoff = today - timedelta(days=days) if days else None
    before = [e for e in evs if cutoff and e["date"] < cutoff]
    sel = [e for e in evs if not cutoff or e["date"] >= cutoff]
    start = before[-1]["balance"] if before else opening

    tot = {t: sum(e["qty"] for e in sel if e["type"] == t) for t in IN + OUT}
    # reconciliation over ALL events: opening + in - out must equal stock on hand
    reconciles = opening + sum(e["qty"] for e in evs if e["type"] in IN) - sum(e["qty"] for e in evs if e["type"] in OUT) == it["available"]

    level = [["Start", start]] + [[e["date"].strftime("%d %b"), e["balance"]] for e in sel]
    months = []
    if sel:
        cy, cm = sel[0]["date"].year, sel[0]["date"].month
        while (cy, cm) <= (today.year, today.month):
            months.append((cy, cm)); cm += 1
            if cm > 12: cy, cm = cy + 1, 1
    def by_month(types):
        return [sum(e["qty"] for e in sel if e["type"] in types and (e["date"].year, e["date"].month) == k) for k in months]
    dest, ppl = {}, {}
    for e in sel:
        if e["type"] == "Issued":
            dest[e["place"]] = dest.get(e["place"], 0) + e["qty"]
            ppl[e["who"]] = ppl.get(e["who"], 0) + e["qty"]
    td, tp = _top(dest), _top(ppl)
    charts = {"level": level, "min": it["min_level"],
              "months": [date(a, b, 1).strftime("%b %Y") for a, b in months],
              "received": by_month(("Received",)), "issued": by_month(("Issued",)), "damaged": by_month(("Damaged",)),
              "dest": td, "people": tp}
    table = [{**e, "date": e["date"].strftime("%d/%m/%Y"), "sign": "+" if e["type"] in IN else "−"} for e in reversed(sel)]
    return {"item": it, "totals": tot, "charts": charts, "table": table, "reconciles": reconciles,
            "opening": opening, "has_data": bool(sel)}
