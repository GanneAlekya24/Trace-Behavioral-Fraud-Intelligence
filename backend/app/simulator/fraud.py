"""The five injected fraud scenarios. Each takes a start time, so the same code serves
batch generation now and the live 'inject an attack' demo button in Phase 7."""
from datetime import datetime, timedelta
from typing import Callable

from .records import txn_row
from .world import CITIES, World


def _mins(w: World, lo: float, hi: float) -> timedelta:
    return timedelta(minutes=float(w.rng.uniform(lo, hi)))


def _upi_or_neft(amount: float) -> str:
    return "UPI" if amount <= 100_000 else "NEFT"  # UPI is capped at 1 lakh


def account_takeover(w: World, start: datetime, victim: str | None = None) -> list[dict]:
    """Normal customer, suddenly: new device, new place, night time, big transfers to new payees."""
    r = w.rng
    cid = victim or w.take(1)[0]
    c, camp = w.cust[cid], w.campaign("ATO")
    dev, abroad = w.new_device(attacker=True), r.random() < .4
    ip = w.new_ip("foreign" if abroad else "vpn")
    city = "Abroad" if abroad else CITIES[int(r.integers(0, len(CITIES)))][0]
    live = [m for m in w.ring_mules if m["start"] < start]  # link to already-active mule rings
    t = start.replace(hour=int(r.integers(1, 5)), minute=int(r.integers(0, 60)))
    rows = []
    for _ in range(int(r.integers(2, 6))):
        ch = str(r.choice(["INTL", "NEFT", "UPI"], p=[.3, .4, .3]))
        amt = r.uniform(30_000, 150_000) if ch != "UPI" else r.uniform(25_000, 95_000)
        rec = (str(r.choice(live[int(r.integers(0, len(live)))]["accounts"])) if live and r.random() < .5 else f"EXT{r.integers(0, 10**6):06d}")
        rows.append(txn_row(t, c, ch, amt, scenario="account_takeover", campaign=camp, fraud=True,
                            recipient=rec if ch != "INTL" else None, device=dev, ip=ip, city=city,
                            country=str(r.choice(["US", "AE", "SG"])) if ch == "INTL" else ("IN" if not abroad else "AE")))
        t += _mins(w, 3, 40)
    w.flag("customer", cid, "account_takeover", camp, "victim", rows[0]["ts"])
    w.flag("device", dev, "account_takeover", camp, "attacker_device", rows[0]["ts"])
    w.flag("ip", ip, "account_takeover", camp, "attacker_ip", rows[0]["ts"])
    return rows


def mule_ring(w: World, start: datetime, n_mules: int = 10, n_victims: int | None = None) -> list[dict]:
    """Scam victims pay mule accounts, which quickly pass the money on and cash out."""
    r = w.rng
    camp = w.campaign("RNG")
    mules = w.take(n_mules)
    victims = w.take(n_victims or int(r.integers(15, 26)))
    devs = [w.new_device(attacker=True) for _ in range(3)]  # devices shared across the ring
    ips = [w.new_ip("vpn") for _ in range(2)]
    accts = [w.cust[m]["account_id"] for m in mules]
    w.ring_mules.append(dict(campaign=camp, accounts=accts, start=start))
    for m in mules:
        w.flag("customer", m, "mule_ring", camp, "mule", start)
    for d in devs:
        w.flag("device", d, "mule_ring", camp, "ring_device", start)
    for i in ips:
        w.flag("ip", i, "mule_ring", camp, "ring_ip", start)
    rows: list[dict] = []

    def forward(mule: str, t: datetime, amount: float, hops: int) -> None:
        c = w.cust[mule]
        amount *= .92  # mule keeps a cut
        last = hops == 0
        nxt = f"EXT{r.integers(0, 10**6):06d}" if last else str(r.choice([a for a in accts if a != c["account_id"]]))
        t = t + _mins(w, 5, 90)
        rows.append(txn_row(t, c, _upi_or_neft(amount), amount, scenario="mule_ring", campaign=camp, fraud=True,
                            recipient=nxt, device=str(r.choice(devs)), ip=str(r.choice(ips))))
        if not last:
            forward(next(m for m in mules if w.cust[m]["account_id"] == nxt), t, amount, hops - 1)

    for v in victims:
        vc = w.cust[v]
        w.flag("customer", v, "mule_ring", camp, "victim", start)
        for _ in range(int(r.integers(1, 3))):
            t = start + timedelta(days=float(r.uniform(0, 45)), hours=float(r.uniform(8, 20)))
            amt, k = r.uniform(15_000, 95_000), int(r.integers(0, len(mules)))
            rows.append(txn_row(t, vc, "UPI", amt, scenario="mule_ring", campaign=camp, fraud=True,
                                recipient=accts[k], device=vc["primary"], ip=vc["home_ip"]))
            forward(mules[k], t, amt, int(r.integers(1, 3)))
    return rows


def card_testing(w: World, start: datetime) -> list[dict]:
    """Stolen card: a burst of tiny, often-declined online charges, then a big purchase."""
    r = w.rng
    cid = w.take(1, lambda c: c["has_card"])[0]
    c, camp = w.cust[cid], w.campaign("CTS")
    dev, ip = w.new_device(attacker=True), w.new_ip("foreign")
    online = w.merchants_in(["ecommerce", "entertainment", "gift_cards", "telecom", "electronics"])
    t, rows = start.replace(hour=int(r.integers(0, 6))), []
    for _ in range(int(r.integers(8, 31))):
        rows.append(txn_row(t, c, "CARD", int(r.integers(1, 50)), scenario="card_testing", campaign=camp, fraud=True,
                            merchant=online[int(r.integers(0, len(online)))], device=dev, ip=ip, city="Abroad",
                            country="US", status="declined" if r.random() < .55 else "approved"))
        t += timedelta(seconds=float(r.uniform(5, 40)))
    big = w.merchants_in(["electronics", "gift_cards"])
    for _ in range(int(r.integers(1, 4))):
        t += _mins(w, 2, 15)
        rows.append(txn_row(t, c, "CARD", r.uniform(5_000, 60_000), scenario="card_testing", campaign=camp, fraud=True,
                            merchant=big[int(r.integers(0, len(big)))], device=dev, ip=ip, city="Abroad", country="US"))
    w.flag("customer", cid, "card_testing", camp, "victim", rows[0]["ts"])
    w.flag("device", dev, "card_testing", camp, "attacker_device", rows[0]["ts"])
    w.flag("ip", ip, "card_testing", camp, "attacker_ip", rows[0]["ts"])
    return rows


def device_farm(w: World, start: datetime, n_accounts: int | None = None) -> list[dict]:
    """Many freshly opened accounts run from one device, passing small sums in circles."""
    r = w.rng
    camp = w.campaign("FRM")
    ids = w.take(n_accounts or int(r.integers(12, 19)))
    dev, ips = w.new_device(attacker=True), [w.new_ip("vpn"), w.new_ip("vpn")]
    shop = w.merchants_in(["gift_cards", "ecommerce", "forex_wallet"])[:3]
    w.flag("device", dev, "device_farm", camp, "farm_device", start)
    for i in ips:
        w.flag("ip", i, "device_farm", camp, "farm_ip", start)
    accts = [w.cust[i]["account_id"] for i in ids]
    rows: list[dict] = []
    for cid in ids:
        c = w.cust[cid]
        opened = start - timedelta(days=int(r.integers(1, 4)))
        w.active_from[cid] = opened  # account is brand new: no earlier history
        c["account_opened"] = opened
        w.flag("customer", cid, "device_farm", camp, "farm_account", start)
        for _ in range(int(r.integers(12, 26))):
            t, k = start + timedelta(days=float(r.uniform(0, 20)), hours=float(r.uniform(0, 24))), r.random()
            amt = float(r.choice([499, 999, 1500, 1999, 2500]))
            kw = dict(scenario="device_farm", campaign=camp, fraud=True, device=dev if r.random() < .85 else c["primary"],
                      ip=str(r.choice(ips)))
            if k < .6:
                rows.append(txn_row(t, c, "UPI", amt, recipient=str(r.choice([a for a in accts if a != c["account_id"]])), **kw))
            elif k < .85:
                rows.append(txn_row(t, c, "UPI", amt / 4, merchant=shop[int(r.integers(0, len(shop)))], **kw))
            else:
                rows.append(txn_row(t, c, "UPI", amt, recipient=f"EXT{r.integers(0, 10**6):06d}", **kw))
    return rows


def bust_out(w: World, burst: datetime, buildup_days: int = 42) -> list[dict]:
    """Looks like a good customer for weeks, then maxes the credit card in a few days."""
    r = w.rng
    cid = w.take(1, lambda c: c["has_card"] and c["credit_limit"] > 0)[0]
    c, camp = w.cust[cid], w.campaign("BST")
    rows: list[dict] = []
    online = w.merchants_in(["ecommerce", "food_delivery", "utilities", "travel"])
    for wk in range(buildup_days // 7):  # growing spend
        for _ in range(3 + wk * 2):
            t = burst - timedelta(days=buildup_days - wk * 7 - float(r.uniform(0, 7)))
            rows.append(txn_row(t, c, "CARD", c["credit_limit"] * r.uniform(.005, .02) * (1 + wk * .4),
                                scenario="bust_out_buildup", campaign=camp, merchant=online[int(r.integers(0, len(online)))],
                                device=c["primary"], ip=c["home_ip"]))
    hot = w.merchants_in(["electronics", "gift_cards", "forex_wallet", "travel", "ecommerce"])
    n = int(r.integers(12, 26))
    parts = r.dirichlet(r.uniform(1, 3, n)) * c["credit_limit"] * r.uniform(.85, 1.0)
    for p in parts:
        rows.append(txn_row(burst + timedelta(days=float(r.uniform(0, 4))), c, "CARD", p, scenario="bust_out", campaign=camp,
                            fraud=True, merchant=hot[int(r.integers(0, len(hot)))], device=c["primary"], ip=c["home_ip"]))
    w.flag("customer", cid, "bust_out", camp, "bust_out_account", burst)
    return rows


SCENARIOS: dict[str, Callable[..., list[dict]]] = {
    "account_takeover": account_takeover, "mule_ring": mule_ring, "card_testing": card_testing,
    "device_farm": device_farm, "bust_out": bust_out,
}


def plan_scenarios(w: World) -> list[dict]:
    """Schedule every campaign across the window. Rings start early so later attacks can link to them."""
    r, cfg = w.rng, w.cfg
    day = lambda lo, hi: cfg.start + timedelta(days=float(r.uniform(lo, hi) * cfg.days))  # noqa: E731
    n, rows = cfg.counts(), []
    for _ in range(n["mule_ring"]):
        rows += mule_ring(w, day(.15, .35))
    for _ in range(n["device_farm"]):
        rows += device_farm(w, day(.25, .70))
    for _ in range(n["bust_out"]):
        rows += bust_out(w, day(.45, .90), buildup_days=min(42, int(cfg.days * .3)))
    for _ in range(n["card_testing"]):
        rows += card_testing(w, day(.20, .97))
    for _ in range(n["account_takeover"]):
        rows += account_takeover(w, day(.40, .97))
    return rows
