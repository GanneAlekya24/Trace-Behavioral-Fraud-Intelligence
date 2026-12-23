"""Triage agent: links related cases into fraud rings and ranks them.

Alerts for the same customer are already grouped into one case (cases/build.py). Fraud rings span several
customers, so this step links cases whose payments used the same device or IP address as another customer's case.
Shared payees are not used: many unrelated victims pay the same big accounts, and linking on them chained almost
every case into one huge "ring". Device and IP links kept each ring to one fraud scheme when checked on our data. Each linked group is one ring: its cases share a ring_id (the ring's lowest case number), and the
ring counts towards priority, so investigators see the whole ring together instead of one customer at a time.

Priority of an open or escalated case = its own priority + 2 per other case in its ring (max +10)
+ 5 if the ring already contains confirmed fraud. Capped at 100. Decided cases keep the priority they had.
"""
from collections import defaultdict

from sqlalchemy import Connection, text

from ..cases.build import priority

MAX_CASES_PER_ENTITY = 50  # a device or IP shared by more cases than this is probably public (e.g. a mobile network), not a ring


class _Groups:
    """Union-find: which cases end up connected."""

    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, a: int) -> int:
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def join(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def ring_bonus(ring_size: int, has_confirmed: bool) -> float:
    if ring_size < 2:
        return 0.0
    return min(10.0, 2.0 * (ring_size - 1)) + (5.0 if has_confirmed else 0.0)


def find_rings(rows: list[tuple]) -> dict[int, list[int]]:
    """rows: (case_id, customer_id, device_id, ip_address) per alert -> ring id -> its cases."""
    users: dict[tuple[str, str], set[int]] = defaultdict(set)
    owners: dict[tuple[str, str], set[str]] = defaultdict(set)
    g = _Groups()
    for case_id, customer, device, ip in rows:
        g.find(case_id)
        for entity in (("device", device), ("ip", ip)):
            if entity[1]:
                users[entity].add(case_id)
                owners[entity].add(customer)
    for entity, linked in users.items():
        if len(owners[entity]) >= 2 and len(linked) <= MAX_CASES_PER_ENTITY:  # shared by different customers
            first, *rest = sorted(linked)
            for other in rest:
                g.join(first, other)
    rings: dict[int, list[int]] = defaultdict(list)
    for case_id in list(g.parent):
        rings[g.find(case_id)].append(case_id)
    return rings


def link_rings(c: Connection) -> dict[str, int]:
    """Recomputes rings and priorities for all cases. Safe to repeat; fast enough to run after every new alert."""
    rows = c.execute(text("""select x.case_id, k.customer_id, t.device_id, t.ip_address
        from case_alerts x join cases k using (case_id) join transactions t using (txn_id)""")).all()
    cases = {r["case_id"]: r for r in c.execute(text(
        "select case_id, status, priority, max_risk, n_alerts, total_amount, ring_id, ring_size from cases")).mappings()}
    updates = []
    rings = find_rings(rows)
    for ring, ids in rings.items():
        size = len(ids)
        bonus = ring_bonus(size, any(cases[i]["status"] == "confirmed" for i in ids if i in cases))
        for i in ids:
            k = cases.get(i)
            if k is None:
                continue
            p = k["priority"]
            if k["status"] in ("open", "escalated"):
                p = min(100.0, round(priority(k["max_risk"], k["n_alerts"], float(k["total_amount"])) + bonus, 1))
            new = dict(i=i, ring=ring if size > 1 else None, size=size, p=p)
            if (new["ring"], size, p) != (k["ring_id"], k["ring_size"], k["priority"]):
                updates.append(new)
    if updates:
        c.execute(text("update cases set ring_id = :ring, ring_size = :size, priority = :p where case_id = :i"), updates)
    linked = [ids for ids in rings.values() if len(ids) > 1]
    return dict(rings=len(linked), cases_in_rings=sum(len(r) for r in linked), ring_updates=len(updates))
