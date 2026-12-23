"""Realistic everyday behaviour, plus a few harmless 'look-alike' events (hard negatives)."""
from datetime import timedelta

import numpy as np
import pandas as pd

from .records import COLS, txn_row
from .world import CITIES, World

CH = np.array(["UPI", "CARD", "NEFT", "INTL"], dtype=object)
FOREIGN = ["US", "GB", "SG", "AE", "DE"]


def _customer_frame(w: World, c: dict) -> pd.DataFrame | None:
    cfg, rng = w.cfg, w.rng
    end = cfg.start + timedelta(days=cfg.days)
    start = w.active_from.get(c["customer_id"], cfg.start)
    span = (end - start).total_seconds() / 86400
    if span < 1:
        return None
    n = int(rng.poisson(c["rate"] * span))
    if n == 0:
        return None
    m_id = np.array([m["merchant_id"] for m in w.merchants], dtype=object)
    m_cat = np.array([m["category"] for m in w.merchants], dtype=object)
    m_mult = np.array([m["mult"] for m in w.merchants])
    m_city = np.array([m["city"] for m in w.merchants], dtype=object)

    secs = rng.integers(0, int(span), n) * 86400 + rng.choice(24, n, p=c["hour_p"]) * 3600 + rng.integers(0, 3600, n)
    ts = np.datetime64(start, "s") + secs.astype("timedelta64[s]")
    chi = rng.choice(4, n, p=c["ch_p"])
    use_m = (chi == 1) | ((chi == 0) & (rng.random(n) < .5))
    mi = np.where(rng.random(n) < .85, c["fav"][rng.integers(0, len(c["fav"]), n)], rng.integers(0, len(m_id), n))
    amount = np.round(c["median"][chi] * np.where(use_m, m_mult[mi], 1.0) * np.exp(rng.normal(0, .6, n)), 2)

    pay = np.array(c["payees"], dtype=object)
    rec = pay[rng.integers(0, len(pay), n)]
    new = rng.random(n) < .10
    rec[new] = [f"EXT{x:06d}" for x in rng.integers(0, 10**6, int(new.sum()))]
    is_rec = ~use_m & (chi <= 2) & (chi != 1)
    recipient = np.where(is_rec, rec, None)

    intl = chi == 3
    country = np.where(intl, rng.choice(FOREIGN, n), "IN").astype(object)
    mid = np.where(use_m, m_id[mi], None)
    cat = np.where(use_m, m_cat[mi], np.where(intl, "intl_online", None))

    dev = np.where((rng.random(n) < .08) & bool(c["secondary"]), c["secondary"] or "", c["primary"]).astype(object)
    scen = np.full(n, "normal", dtype=object)
    if span > 20 and rng.random() < .015:  # benign: customer switches to a new phone
        cut = np.datetime64(start + timedelta(days=float(rng.uniform(10, span - 10))), "s")
        new_dev = w.new_device(c["customer_id"])
        after = ts >= cut
        dev[after & (dev == c["primary"])] = new_dev
        scen[after & (ts < cut + np.timedelta64(3, "D")) & (dev == new_dev)] = "benign_device_change"
    physical = (chi == 1) & use_m & (m_city[mi] != "ONLINE")
    dev = np.where(physical, None, dev)
    ip = np.where(physical, None, np.where(rng.random(n) < .6, c["home_ip"], c["mobile_ip"]))
    travel = CITIES[int(rng.integers(0, len(CITIES)))][0]
    city = np.where(physical, m_city[mi], np.where(rng.random(n) < .03, travel, c["city"]))
    status = np.where(rng.random(n) < .015, "declined", "approved")

    return pd.DataFrame(dict(
        ts=ts, customer_id=c["customer_id"], account_id=c["account_id"], channel=CH[chi], amount=amount,
        currency="INR", merchant_id=mid, merchant_category=cat, recipient_account=recipient, device_id=dev,
        ip_address=ip, city=city, country=country, status=status, is_fraud=False, scenario=scen, campaign_id=""))


def _benign_events(w: World, c: dict) -> list[dict]:
    """Legit behaviour that *looks* risky: a big purchase, or a foreign holiday."""
    cfg, rng = w.cfg, w.rng
    rows: list[dict] = []
    if not c["has_card"]:
        return rows
    t0 = w.active_from.get(c["customer_id"], cfg.start) + timedelta(days=float(rng.uniform(5, cfg.days - 10)))
    if rng.random() < .01:  # one-off big purchase (wedding jewellery, laptop...)
        m = w.merchants_in(["electronics", "jewellery"]) or w.merchants[:1]
        for k in range(int(rng.integers(1, 3))):
            rows.append(txn_row(t0 + timedelta(hours=k * 2), c, "CARD", c["median"][1] * rng.uniform(8, 15),
                                scenario="benign_big_purchase", merchant=m[int(rng.integers(0, len(m)))],
                                device=c["primary"], ip=c["home_ip"]))
    if rng.random() < .006:  # holiday abroad
        country = str(rng.choice(FOREIGN))
        for k in range(int(rng.integers(4, 10))):
            rows.append(txn_row(t0 + timedelta(hours=float(rng.uniform(0, 120))), c, "CARD",
                                c["median"][1] * rng.uniform(.8, 4), scenario="benign_foreign_travel",
                                city="Abroad", country=country))
    return rows


def generate_normal(w: World) -> pd.DataFrame:
    frames = [f for c in w.customers if (f := _customer_frame(w, c)) is not None]
    extra = [r for c in w.customers for r in _benign_events(w, c)]
    if extra:
        frames.append(pd.DataFrame(extra, columns=COLS))
    return pd.concat(frames, ignore_index=True)
