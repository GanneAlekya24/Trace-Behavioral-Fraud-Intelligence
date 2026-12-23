"""The bank's legacy rules: fixed thresholds, the same for every customer. They run beside TRACE, unchanged,
so we can show what they miss. They see simple facts and counters, never TRACE's profiles, graph or model."""
from dataclasses import dataclass
from typing import Any, Callable

F = dict[str, float]


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    description: str
    severity: int  # 1 low, 2 medium, 3 high
    check: Callable[[dict[str, Any], F], bool]


RULES: list[Rule] = [
    Rule("R01", "Large transfer", "Single transfer of ₹1,00,000 or more", 2,
         lambda t, f: t["channel"] in ("UPI", "NEFT") and t["amount"] >= 100_000),
    Rule("R02", "Large international payment", "International payment of ₹50,000 or more", 3,
         lambda t, f: t["channel"] == "INTL" and t["amount"] >= 50_000),
    Rule("R03", "Foreign card use", "Card used outside India for ₹5,000 or more", 2,
         lambda t, f: t["channel"] == "CARD" and t["country"] != "IN" and t["amount"] >= 5_000),
    Rule("R04", "Rapid transactions", "6 or more transactions within one hour", 2,
         lambda t, f: f["txn_1h"] >= 6),
    Rule("R05", "Repeated declines", "Transaction after 3 or more declines within one hour", 3,
         lambda t, f: f["declines_1h"] >= 3),
    Rule("R06", "Late-night high value", "₹50,000 or more between midnight and 5 am", 2,
         lambda t, f: f["is_night"] > 0 and t["amount"] >= 50_000),
    Rule("R07", "High value to new payee", "₹50,000 or more to a first-time payee", 2,
         lambda t, f: f["payee_new"] > 0 and t["amount"] >= 50_000),
    Rule("R08", "New device, high value", "₹25,000 or more from a first-time device", 3,
         lambda t, f: f["device_new"] > 0 and t["amount"] >= 25_000),
    Rule("R09", "New account, high value", "₹25,000 or more from an account under 30 days old", 2,
         lambda t, f: f["account_age_days"] < 30 and t["amount"] >= 25_000),
    Rule("R10", "High-risk merchant", "₹10,000 or more at a gift-card or forex merchant", 2,
         lambda t, f: t["merchant_category"] in ("gift_cards", "forex_wallet") and t["amount"] >= 10_000),
    Rule("R11", "Just under the UPI limit", "UPI payment between ₹90,000 and ₹1,00,000", 1,
         lambda t, f: t["channel"] == "UPI" and 90_000 <= t["amount"] < 100_000),
    Rule("R12", "Credit limit used in a day", "80% or more of the credit limit spent within 24 hours", 3,
         lambda t, f: f["credit_used_24h"] >= .8),
]
BY_ID = {r.rule_id: r for r in RULES}


def evaluate_rules(t: dict[str, Any], f: F) -> list[str]:
    t = {**t, "amount": float(t["amount"])}
    return [r.rule_id for r in RULES if r.check(t, f)]


def rule_priority(hits: list[str]) -> int:
    """How a rules-only team would order its queue: total severity."""
    return sum(BY_ID[h].severity for h in hits)
