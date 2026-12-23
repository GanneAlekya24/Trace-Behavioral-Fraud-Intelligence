"""The simulated world: customers, devices, merchants, and bookkeeping of fraud truth."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import numpy as np

from .config import SimConfig

CITIES = [("Mumbai", "MH", 14), ("Delhi", "DL", 14), ("Bengaluru", "KA", 12), ("Hyderabad", "TS", 9),
          ("Chennai", "TN", 8), ("Kolkata", "WB", 7), ("Pune", "MH", 6), ("Ahmedabad", "GJ", 5),
          ("Jaipur", "RJ", 4), ("Lucknow", "UP", 4), ("Kochi", "KL", 3), ("Chandigarh", "CH", 3),
          ("Indore", "MP", 3), ("Nagpur", "MH", 3), ("Visakhapatnam", "AP", 3)]
FIRST = ["Aarav", "Vivaan", "Aditya", "Rohan", "Karan", "Arjun", "Rahul", "Sneha", "Priya", "Ananya",
         "Divya", "Kavya", "Meera", "Pooja", "Neha", "Siddharth", "Ishaan", "Lakshmi", "Ravi", "Suresh"]
LAST = ["Sharma", "Reddy", "Patel", "Iyer", "Nair", "Singh", "Gupta", "Mehta", "Rao", "Das",
        "Khan", "Joshi", "Verma", "Kumar", "Chopra", "Banerjee", "Menon", "Naidu", "Shetty", "Bose"]
# (category, weight, amount multiplier, mostly online?)
CATEGORIES = [("grocery", 22, .6, 0), ("food_delivery", 14, .5, 1), ("fuel", 8, 1.2, 0), ("utilities", 8, 2.0, 1),
              ("telecom", 6, .8, 1), ("travel", 6, 5.0, 1), ("ecommerce", 14, 1.5, 1), ("electronics", 4, 8.0, 1),
              ("jewellery", 2, 12.0, 0), ("fashion", 6, 2.0, 0), ("pharmacy", 5, .7, 0),
              ("entertainment", 3, .6, 1), ("gift_cards", 1, 3.0, 1), ("forex_wallet", 1, 6.0, 1)]
# segment: weight, age range, income range, txns/day, channel probs [UPI,CARD,NEFT,INTL], medians [UPI,CARD,NEFT,INTL]
SEGMENTS = {
    "salaried":  (.42, (24, 55), (30e3, 150e3), .35, [.62, .28, .095, .005], [420, 1800, 12000, 9000]),
    "student":   (.12, (18, 25), (5e3, 20e3),   .30, [.85, .14, .005, .005], [180, 900, 4000, 3000]),
    "business":  (.16, (28, 60), (80e3, 500e3), .60, [.50, .20, .28, .02],  [900, 3000, 45000, 40000]),
    "senior":    (.10, (60, 80), (20e3, 80e3),  .15, [.45, .30, .24, .01],  [300, 1500, 9000, 8000]),
    "homemaker": (.20, (26, 60), (10e3, 60e3),  .25, [.60, .36, .035, .005], [380, 1600, 8000, 6000]),
}
HOUR_BASE = np.array([.2, .1, .1, .1, .2, .5, 1, 2, 3, 4, 4.5, 5, 5.5, 5, 4.5, 4, 4, 4.5, 5.5, 6, 5.5, 4, 2, .8])
ANDROID = ["Samsung Galaxy M34", "Redmi Note 12", "OnePlus Nord CE3", "Realme 11", "Vivo Y200"]
IOS = ["iPhone 13", "iPhone 14", "iPhone 15"]


@dataclass
class World:
    cfg: SimConfig
    rng: np.random.Generator
    customers: list[dict] = field(default_factory=list)
    cust: dict[str, dict] = field(default_factory=dict)
    merchants: list[dict] = field(default_factory=list)
    devices: list[dict] = field(default_factory=list)
    active_from: dict[str, datetime] = field(default_factory=dict)
    fraud_entities: list[dict] = field(default_factory=list)
    ring_mules: list[dict] = field(default_factory=list)  # live mule rings other scenarios can pay into
    used: set[str] = field(default_factory=set)
    pool: list[str] = field(default_factory=list)
    _camp: dict[str, int] = field(default_factory=dict)

    # --- helpers used by every scenario ---
    def take(self, n: int, pred: Callable[[dict], bool] | None = None) -> list[str]:
        """Reserve n not-yet-used customers (optionally matching pred) for a scenario."""
        out: list[str] = []
        for cid in self.pool:
            if cid in self.used or (pred and not pred(self.cust[cid])):
                continue
            out.append(cid)
            self.used.add(cid)
            if len(out) == n:
                return out
        raise ValueError(f"Not enough free customers (wanted {n}); increase n_customers")

    def campaign(self, prefix: str) -> str:
        self._camp[prefix] = self._camp.get(prefix, 0) + 1
        return f"{prefix}-{self._camp[prefix]:03d}"

    def flag(self, etype: str, eid: str, scenario: str, campaign: str, role: str, ts: datetime) -> None:
        self.fraud_entities.append(dict(entity_type=etype, entity_id=eid, scenario=scenario,
                                        campaign_id=campaign, role=role, first_fraud_ts=ts))

    def new_ip(self, kind: str, city_idx: int = 0) -> str:
        r = self.rng
        first = {"home": 49 + city_idx, "mobile": 106 + city_idx, "vpn": 185, "foreign": int(r.choice([45, 91, 103, 194]))}[kind]
        return f"{first}.{r.integers(0, 256)}.{r.integers(0, 256)}.{r.integers(1, 255)}"

    def new_device(self, owner: str = "", attacker: bool = False) -> str:
        r = self.rng
        did = f"D{len(self.devices) + 1:07d}"
        if attacker and r.random() < .5:
            os_, model = "android", "Generic Emulator"
        elif r.random() < .75:
            os_, model = "android", str(r.choice(ANDROID))
        else:
            os_, model = "ios", str(r.choice(IOS))
        self.devices.append(dict(device_id=did, customer_id=owner, os=os_, model=model))
        return did

    def merchants_in(self, categories: list[str]) -> list[dict]:
        return [m for m in self.merchants if m["category"] in categories and m["city"] == "ONLINE"]


def build_world(cfg: SimConfig) -> World:
    rng = np.random.default_rng(cfg.seed)
    w = World(cfg=cfg, rng=rng)
    # merchants
    cw = np.array([c[1] for c in CATEGORIES], float)
    cw /= cw.sum()
    cityw = np.array([c[2] for c in CITIES], float)
    cityw /= cityw.sum()
    for i in range(cfg.n_merchants):
        cat, _, mult, online_p = CATEGORIES[rng.choice(len(CATEGORIES), p=cw)]
        online = rng.random() < (.85 if online_p else .08)
        w.merchants.append(dict(merchant_id=f"M{i + 1:05d}", category=cat, mult=mult,
                                city="ONLINE" if online else CITIES[rng.choice(len(CITIES), p=cityw)][0]))
    # customers
    seg_names = list(SEGMENTS)
    seg_p = np.array([SEGMENTS[s][0] for s in seg_names])
    for i in range(cfg.n_customers):
        seg = seg_names[rng.choice(len(seg_names), p=seg_p)]
        _, age_r, inc_r, rate, ch_p, med = SEGMENTS[seg]
        ci = int(rng.choice(len(CITIES), p=cityw))
        city, state, _ = CITIES[ci]
        cid = f"C{i + 1:06d}"
        primary = w.new_device(cid)
        secondary = w.new_device(cid) if rng.random() < .25 else ""
        has_card = bool(rng.random() < .65)
        local = [j for j, m in enumerate(w.merchants) if m["city"] in (city, "ONLINE")]
        hour_w = np.roll(HOUR_BASE, 2 if seg == "student" else int(rng.integers(-1, 2))) * rng.uniform(.8, 1.2, 24)
        c = dict(customer_id=cid, account_id=f"ACC{10_000_000 + i}", name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                 age=int(rng.integers(*age_r)), segment=seg, city=city, state=state, city_idx=ci,
                 monthly_income=int(rng.uniform(*inc_r)), phone=f"9{rng.integers(10**8, 10**9)}",
                 account_type="current" if seg == "business" else "savings",
                 account_opened=cfg.start.replace(year=cfg.start.year - int(rng.integers(1, 9))),
                 has_card=has_card, credit_limit=int(rng.choice([50e3, 100e3, 200e3, 400e3])) if has_card else 0,
                 primary=primary, secondary=secondary, home_ip=w.new_ip("home", ci), mobile_ip=w.new_ip("mobile", ci),
                 rate=rate * rng.uniform(.6, 1.5), ch_p=np.array(ch_p), median=np.array(med) * rng.uniform(.6, 1.6),
                 hour_p=hour_w / hour_w.sum(), fav=np.array(rng.choice(local, 12, replace=False)), payees=[])
        w.customers.append(c)
        w.cust[cid] = c
    # regular payees: other customers (60%) or external accounts (40%)
    for c in w.customers:
        for _ in range(int(rng.integers(3, 9))):
            if rng.random() < .6:
                c["payees"].append(w.customers[int(rng.integers(0, len(w.customers)))]["account_id"])
            else:
                c["payees"].append(f"EXT{rng.integers(0, 10**6):06d}")
    w.pool = [w.customers[i]["customer_id"] for i in rng.permutation(len(w.customers))]
    return w
