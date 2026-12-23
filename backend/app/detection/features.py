"""Point-in-time feature engine.

Transactions are fed in time order. For each one we first *measure* it against everything seen so far,
then *learn* from it. Because measuring happens before learning, a feature can never see the future, and
because training and live scoring both call `process`, they can never calculate a feature differently.
"""
import heapq
import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, NamedTuple

from .graph_snapshot import GraphSnapshot, build_snapshot

HOUR, DAY = 3600.0, 86400.0
CHANNELS = ("UPI", "CARD", "NEFT", "INTL")
MIN_HISTORY = 5             # below this, "new device" etc. means nothing: everything is new to a new customer
FAMILIAR_AFTER = 14 * DAY   # a device/IP used by a customer for this long is treated as their own
SNAPSHOT_EVERY = 7 * DAY    # community + PageRank refresh
HUB_DEGREE = 60             # don't walk through very busy nodes: everyone is linked through them

BEHAVIOR_FEATURES = [
    "amt_log", "amt_z", "amt_vs_max", "amt_vs_income", "hour_rarity", "is_night", "device_new", "device_age_h",
    "ip_new", "city_new", "country_new", "is_foreign", "channel_rarity", "payee_new", "merchant_new",
    "txn_1h", "txn_24h", "velocity_ratio", "amt_24h_ratio", "declines_1h", "small_1h", "new_payees_24h",
    "sequence_surprise", "hours_since_last", "history_n", "account_age_days", "credit_used_24h", "credit_used_7d",
    "spend_growth",
]
GRAPH_FEATURES = [
    "txn_hops_to_fraud", "acct_hops_to_fraud", "device_flagged", "ip_flagged", "recipient_flagged", "device_accounts",
    "ip_accounts", "recipient_shared_device", "ring_accounts", "recipient_senders_7d", "recipient_senders",
    "inflow_24h", "pass_through", "pagerank_recipient", "fraud_rank_acct", "fraud_rank_recipient",
    "community_size", "community_flag_share",
]
FEATURES = BEHAVIOR_FEATURES + GRAPH_FEATURES
NO_PATH = 3  # hop value meaning "no link to confirmed fraud within 2 steps"


def epoch(ts: datetime) -> float:
    return ts.replace(tzinfo=timezone.utc).timestamp()


def acct(i: str) -> str: return f"account:{i}"
def dev(i: str) -> str: return f"device:{i}"
def ipn(i: str) -> str: return f"ip:{i}"


@dataclass(slots=True)
class RunningStat:
    """Mean and variance without storing every value (Welford's method)."""
    n: int = 0
    mean: float = 0.0
    m2: float = 0.0

    def add(self, x: float) -> None:
        self.n += 1
        d = x - self.mean
        self.mean += d / self.n
        self.m2 += d * (x - self.mean)

    @property
    def var(self) -> float:
        return self.m2 / self.n if self.n else 0.0


class Recent(NamedTuple):
    ts: float
    amount: float
    approved: bool
    channel: str
    payee_new: bool


@dataclass(slots=True)
class CustomerState:
    """Everything TRACE remembers about one customer's normal behaviour."""
    n: int = 0
    first_ts: float = 0.0
    last_ts: float = 0.0
    last_token: str = ""
    max_amount: float = 0.0
    total: float = 0.0
    amounts: dict[str, RunningStat] = field(default_factory=dict)     # per channel, log(amount)
    channels: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    hours: list[int] = field(default_factory=lambda: [0] * 24)
    devices: dict[str, float] = field(default_factory=dict)           # id -> first seen
    ips: dict[str, float] = field(default_factory=dict)
    cities: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    countries: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    payees: set[str] = field(default_factory=set)
    merchants: set[str] = field(default_factory=set)
    transitions: dict[str, dict[str, int]] = field(default_factory=dict)
    recent: deque[Recent] = field(default_factory=deque)              # last 30 days


class TxnLinks(NamedTuple):
    """Kept per transaction so a later fraud confirmation knows which entities to flag."""
    account: str
    recipient: str | None
    device: str | None   # only when the device was NOT already familiar for this customer
    ip: str | None       # same


class FeatureEngine:
    def __init__(self, customers: dict[str, dict[str, Any]]):
        """customers: customer_id -> {segment, monthly_income, credit_limit, account_opened (datetime)}"""
        self.ref = customers
        self.cust: dict[str, CustomerState] = {}
        self.clock = 0.0
        # population-level baselines, used while a customer's own history is short
        self.pop_amount: dict[tuple[str, str], RunningStat] = defaultdict(RunningStat)
        self.pop_token: dict[str, int] = defaultdict(int)
        self.pop_channel: dict[str, int] = defaultdict(int)
        # entity graph
        self.adj: dict[str, set[str]] = defaultdict(set)
        self.users: dict[str, set[str]] = defaultdict(set)     # device/ip node -> accounts
        self.infra: dict[str, set[str]] = defaultdict(set)     # account -> device/ip nodes
        self.last_use: dict[tuple[str, str], float] = {}
        self.inbound: dict[str, deque] = defaultdict(deque)    # account -> (ts, sender, amount), last 7 days
        self.senders: dict[str, set[str]] = defaultdict(set)
        self.transfers: deque = deque()                        # (ts, src, dst, amount) for snapshots
        # confirmed fraud, known only from its confirmation time onwards
        self.flagged: dict[str, float] = {}
        self.links: dict[str, TxnLinks] = {}
        self._pending: list[tuple[float, str]] = []
        self.confirmed: set[str] = set()
        self.snapshot = GraphSnapshot()
        self._next_snapshot = 0.0

    # ---------- confirmed fraud ----------
    def schedule_confirmation(self, txn_id: str, confirmed_at: float) -> None:
        if txn_id not in self.confirmed:
            heapq.heappush(self._pending, (confirmed_at, txn_id))

    def _apply_confirmations(self, now: float) -> None:
        while self._pending and self._pending[0][0] <= now:
            at, txn_id = heapq.heappop(self._pending)
            link = self.links.get(txn_id)
            if link is None or txn_id in self.confirmed:
                continue
            self.confirmed.add(txn_id)
            # The paying customer is usually the victim, so we flag where the money went and any
            # unfamiliar device/IP used, never the victim's own phone.
            for node in (link.recipient, link.device, link.ip):
                if node:
                    self.flagged.setdefault(node, at)

    # ---------- main entry point ----------
    def process(self, t: dict[str, Any]) -> list[float]:
        now = epoch(t["ts"])
        self.clock = max(self.clock, now)
        self._apply_confirmations(now)
        if now >= self._next_snapshot:
            self.snapshot = build_snapshot(self.transfers, self.last_use, self.flagged, now)
            self._next_snapshot = now + SNAPSHOT_EVERY
        c = self.cust.get(t["customer_id"])
        if c is None:
            c = self.cust[t["customer_id"]] = CustomerState(first_ts=now, last_ts=now)
        while c.recent and c.recent[0].ts < now - 30 * DAY:
            c.recent.popleft()
        out = self._behavior(t, c, now) + self._graph(t, c, now)
        self._learn(t, c, now)
        return out

    # ---------- behaviour ----------
    def _behavior(self, t: dict, c: CustomerState, now: float) -> list[float]:
        ref = self.ref.get(t["customer_id"], {})
        amount, ch, hour = float(t["amount"]), t["channel"], t["ts"].hour
        known = c.n >= MIN_HISTORY
        la = math.log(amount)

        # usual amount: the customer's own average, blended with similar customers while history is short
        pop = self.pop_amount[(ref.get("segment", ""), ch)]
        own = c.amounts.get(ch) or RunningStat()
        k = 5.0
        prior_mean, prior_var = (pop.mean, max(pop.var, .25)) if pop.n >= 20 else (la, 1.0)
        mean = (own.n * own.mean + k * prior_mean) / (own.n + k)
        var = (own.n * own.var + k * prior_var) / (own.n + k) + .05
        amt_z = (la - mean) / math.sqrt(var)

        near = c.hours[hour - 1] + c.hours[hour] + c.hours[(hour + 1) % 24]
        hour_rarity = -math.log((near + 1.0) / (c.n + 8.0))
        total_ch = sum(self.pop_channel.values()) or 1
        ch_prior = (self.pop_channel[ch] + 1) / (total_ch + 4)
        channel_rarity = -math.log((c.channels.get(ch, 0) + 5 * ch_prior) / (c.n + 5))

        d, ip = t.get("device_id"), t.get("ip_address")
        device_age = (now - c.devices[d]) / HOUR if d in c.devices else 0.0
        payee, merchant = t.get("recipient_account"), t.get("merchant_id")
        payee_new = bool(payee) and payee not in c.payees

        n1 = n24 = declines = small = new_payees = 0
        s24 = s7 = s30 = card24 = card7 = 0.0
        for r in c.recent:
            age = now - r.ts
            if age <= DAY:
                n24 += 1
                new_payees += r.payee_new
                if age <= HOUR:
                    n1 += 1
                    declines += not r.approved
                    small += r.amount < 100
            if r.approved:
                s30 += r.amount
                if age <= 7 * DAY:
                    s7 += r.amount
                    card7 += r.amount if r.channel == "CARD" else 0
                    if age <= DAY:
                        s24 += r.amount
                        card24 += r.amount if r.channel == "CARD" else 0
        days = max((now - c.first_ts) / DAY, 7.0)
        limit = ref.get("credit_limit") or 0
        is_card = ch == "CARD"
        token = _token(t)
        follows = c.transitions.get(c.last_token, {})
        total_tok = sum(self.pop_token.values()) or 1
        tok_prior = (self.pop_token[token] + 1) / (total_tok + 20)
        surprise = -math.log((follows.get(token, 0) + 5 * tok_prior) / (sum(follows.values()) + 5))
        opened = ref.get("account_opened")

        return [
            la, amt_z,
            amount / c.max_amount if c.max_amount else 1.0,
            amount / max(ref.get("monthly_income") or 1, 1),
            hour_rarity, float(hour < 5),
            float(bool(d) and known and device_age < 24), math.log1p(device_age) if d else -1.0,
            float(bool(ip) and known and (ip not in c.ips or now - c.ips[ip] < DAY)),
            float(known and t.get("city") not in c.cities), float(known and t.get("country") not in c.countries),
            float((t.get("country") or "IN") != "IN"), channel_rarity,
            float(payee_new and known), float(bool(merchant) and known and merchant not in c.merchants),
            n1 + 1, n24 + 1,
            (n24 + 1) / (c.n / days + 1.0),
            (s24 + amount) / (c.total / days + 500.0),
            declines, small, new_payees + payee_new, surprise,
            min((now - c.last_ts) / HOUR, 720.0), c.n,
            min((t["ts"] - opened).total_seconds() / DAY, 1000.0) if opened else 1000.0,
            (card24 + amount) / limit if is_card and limit else 0.0,
            (card7 + amount) / limit if is_card and limit else 0.0,
            ((s7 + amount) / 7) / (max(s30 - s7, 0.0) / 23 + 500.0),
        ]

    # ---------- graph ----------
    def _graph(self, t: dict, c: CustomerState, now: float) -> list[float]:
        a = acct(t["account_id"])
        d = dev(t["device_id"]) if t.get("device_id") else None
        i = ipn(t["ip_address"]) if t.get("ip_address") else None
        payee = t.get("recipient_account")
        r = acct(payee) if payee and payee != t["account_id"] else None
        amount, snap = float(t["amount"]), self.snapshot

        ring: set[str] = {a}
        for node in (*self.infra.get(a, ()), d, i):
            if node:
                ring |= self.users.get(node, set())
        rcpt_shared = max((len(self.users[n]) for n in self.infra.get(r, ())), default=0) if r else 0

        inflow = sum(amt for ts, _, amt in self.inbound.get(a, ()) if now - ts <= DAY)
        senders7 = len({s for ts, s, _ in self.inbound.get(r, ()) if now - ts <= 7 * DAY} | {a}) if r else 0
        return [
            self._hops([n for n in (r, d, i) if n], block=a), self._hops([a]),
            float(d in self.flagged), float(i in self.flagged), float(r in self.flagged),
            len(self.users.get(d, set()) | {a}) if d else 0,
            len(self.users.get(i, set()) | {a}) if i else 0,
            rcpt_shared, len(ring), senders7, len(self.senders.get(r, set()) | {a}) if r else 0,
            math.log1p(inflow), min(amount / inflow, 5.0) if r and inflow > 0 else 0.0,
            snap.pagerank.get(r, 0.0) if r else 0.0,
            snap.fraud_rank.get(a, 0.0), snap.fraud_rank.get(r, 0.0) if r else 0.0,
            *snap.community_stats(a),
        ]

    def _hops(self, start: list[str], block: str | None = None, depth: int = 2) -> int:
        """Shortest number of links from these entities to confirmed fraud (0 = it is itself confirmed)."""
        seen, frontier = set(start), start
        if block:
            seen.add(block)
        for dist in range(depth + 1):
            if any(n in self.flagged for n in frontier):
                return dist
            if dist == depth:
                break
            nxt = []
            for n in frontier:
                links = self.adj.get(n, ())
                if len(links) <= HUB_DEGREE:
                    nxt += [m for m in links if m not in seen]
            frontier = list(set(nxt))
            seen.update(frontier)
        return NO_PATH

    # ---------- learning ----------
    def _learn(self, t: dict, c: CustomerState, now: float) -> None:
        ref = self.ref.get(t["customer_id"], {})
        amount, ch, ok = float(t["amount"]), t["channel"], t["status"] == "approved"
        payee, token, a = t.get("recipient_account"), _token(t), acct(t["account_id"])
        payee_new = bool(payee) and payee not in c.payees
        c.recent.append(Recent(now, amount, ok, ch, payee_new))
        c.n += 1
        c.last_ts = max(c.last_ts, now)
        c.channels[ch] += 1
        c.hours[t["ts"].hour] += 1
        c.cities[t.get("city")] += 1
        c.countries[t.get("country")] += 1
        if c.last_token:
            row = c.transitions.setdefault(c.last_token, {})
            row[token] = row.get(token, 0) + 1
        c.last_token = token
        self.pop_token[token] += 1
        self.pop_channel[ch] += 1
        if t.get("merchant_id"):
            c.merchants.add(t["merchant_id"])

        strangers: dict[str, str | None] = {"d": None, "i": None}
        for key, raw, node, known in (("d", t.get("device_id"), dev, c.devices), ("i", t.get("ip_address"), ipn, c.ips)):
            if not raw:
                continue
            first = known.setdefault(raw, now)
            n = node(raw)
            if now - first < FAMILIAR_AFTER:
                strangers[key] = n
            self.adj[a].add(n)
            self.adj[n].add(a)
            self.users[n].add(a)
            self.infra[a].add(n)
            self.last_use[(a, n)] = now

        r = acct(payee) if payee and payee != t["account_id"] else None
        self.links[t["txn_id"]] = TxnLinks(a, r, strangers["d"], strangers["i"])
        if not ok:
            return  # declined: no money moved, so amounts and money links are not updated
        stat = c.amounts.setdefault(ch, RunningStat())
        stat.add(math.log(amount))
        self.pop_amount[(ref.get("segment", ""), ch)].add(math.log(amount))
        c.total += amount
        c.max_amount = max(c.max_amount, amount)
        if r:
            c.payees.add(payee)
            self.adj[a].add(r)
            self.adj[r].add(a)
            self.senders[r].add(a)
            q = self.inbound[r]
            q.append((now, a, amount))
            while q and q[0][0] < now - 7 * DAY:
                q.popleft()
            self.transfers.append((now, a, r, amount))

    # ---------- readable profile for the UI and the AI agents ----------
    def profile(self, customer_id: str) -> dict[str, Any] | None:
        c = self.cust.get(customer_id)
        if c is None:
            return None
        iso = lambda x: datetime.fromtimestamp(x, timezone.utc).replace(tzinfo=None).isoformat()  # noqa: E731
        days = max((c.last_ts - c.first_ts) / DAY, 1.0)
        return dict(
            transactions=c.n, first_seen=iso(c.first_ts), last_seen=iso(c.last_ts),
            txns_per_week=round(c.n / days * 7, 2), max_amount=round(c.max_amount, 2),
            typical_amount={ch: round(math.exp(s.mean), 2) for ch, s in c.amounts.items()},
            usual_range={ch: [round(math.exp(s.mean - 1.64 * math.sqrt(s.var + .05)), 2),
                              round(math.exp(s.mean + 1.64 * math.sqrt(s.var + .05)), 2)] for ch, s in c.amounts.items()},
            channels=dict(c.channels), hours=list(c.hours),
            cities={str(k): v for k, v in c.cities.items()}, countries={str(k): v for k, v in c.countries.items()},
            devices=[dict(device_id=k, first_seen=iso(v), linked_accounts=len(self.users[dev(k)]),
                          flagged=dev(k) in self.flagged) for k, v in c.devices.items()],
            ips=[dict(ip_address=k, first_seen=iso(v), linked_accounts=len(self.users[ipn(k)]),
                      flagged=ipn(k) in self.flagged) for k, v in c.ips.items()],
            known_payees=len(c.payees), known_merchants=len(c.merchants))


def _token(t: dict) -> str:
    """One 'word' in a customer's transaction sequence, e.g. grocery -> fuel -> P2P."""
    return t.get("merchant_category") or ("INTL" if t["channel"] == "INTL" else "P2P")
