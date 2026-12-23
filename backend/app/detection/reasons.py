"""Turn network facts and model contributions (SHAP values) into plain-English reason codes.

A reason is shown only if (a) it counts towards the score and (b) the fact behind it is genuinely unusual,
so an investigator never sees 'amount is normal' as a reason."""
import math
from typing import Any, Callable

F = dict[str, float]


def inr(x: float) -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567"""
    s = str(int(round(x)))
    if len(s) <= 3:
        return f"₹{s}"
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + parts + [tail])


def _age(hours: float) -> str:
    if hours < 1:
        return "for the first time" if hours < 1 / 60 else "less than an hour ago"
    n, unit = (round(hours), "hour") if hours < 48 else (round(hours / 24), "day")
    return f"{n} {unit}{'' if n == 1 else 's'} ago"


def _device_age(t: dict, f: F) -> str | None:
    hours = math.expm1(f["device_age_h"]) if f["device_age_h"] >= 0 else None
    if hours is None or hours > 72 or f["history_n"] < 5:
        return None
    return "This device has never been used by the customer before" if hours < 1 / 60 else \
        f"The customer's link to this device is very recent (first used {_age(hours)})"


def _hop(n: float, who: str) -> str | None:
    return {1: f"{who} is directly linked to confirmed fraud", 2: f"{who} is two links away from confirmed fraud"}.get(int(n))


Template = Callable[[dict[str, Any], F], str | None]
T: dict[str, tuple[str, Template]] = {
    "amt_z": ("UNUSUAL_AMOUNT", lambda t, f: f"{inr(t['amount'])} is far above this customer's usual {t['channel']} amount" if f["amt_z"] > 2 else None),
    "amt_vs_max": ("HIGHEST_EVER", lambda t, f: f"Amount is {f['amt_vs_max']:.1f}x the largest payment this customer has ever made" if f["amt_vs_max"] > 1.2 and f["history_n"] >= 5 else None),
    "amt_vs_income": ("ABOVE_INCOME", lambda t, f: f"Amount is {f['amt_vs_income'] * 100:.0f}% of the customer's monthly income" if f["amt_vs_income"] > .5 else None),
    "hour_rarity": ("UNUSUAL_TIME", lambda t, f: f"The customer rarely transacts around {t['ts']:%H:%M}" if f["hour_rarity"] > 2.8 and f["history_n"] >= 10 else None),
    "is_night": ("NIGHT_TIME", lambda t, f: f"Made in the middle of the night ({t['ts']:%H:%M})" if f["is_night"] else None),
    "device_new": ("NEW_DEVICE", _device_age),
    "device_age_h": ("NEW_DEVICE", _device_age),
    "ip_new": ("NEW_NETWORK", lambda t, f: "Internet address not seen for this customer before today" if f["ip_new"] else None),
    "city_new": ("NEW_LOCATION", lambda t, f: f"First activity from {t['city']}" if f["city_new"] else None),
    "country_new": ("NEW_COUNTRY", lambda t, f: f"First activity involving country {t['country']}" if f["country_new"] else None),
    "is_foreign": ("FOREIGN", lambda t, f: f"Transaction involves a foreign country ({t['country']})" if f["is_foreign"] else None),
    "channel_rarity": ("RARE_CHANNEL", lambda t, f: f"The customer rarely or never uses {t['channel']}" if f["channel_rarity"] > 2.5 else None),
    "payee_new": ("NEW_PAYEE", lambda t, f: "First payment to this recipient" if f["payee_new"] else None),
    "merchant_new": ("NEW_MERCHANT", lambda t, f: "First purchase at this merchant" if f["merchant_new"] else None),
    "new_payees_24h": ("MANY_NEW_PAYEES", lambda t, f: f"{f['new_payees_24h']:.0f} new recipients within 24 hours" if f["new_payees_24h"] >= 2 else None),
    "txn_1h": ("BURST", lambda t, f: f"{f['txn_1h']:.0f} transactions within one hour" if f["txn_1h"] >= 3 else None),
    "txn_24h": ("BUSY_DAY", lambda t, f: f"{f['txn_24h']:.0f} transactions within 24 hours" if f["txn_24h"] >= 5 else None),
    "velocity_ratio": ("VELOCITY", lambda t, f: f"{f['txn_24h']:.0f} transactions in 24 hours, well above this customer's normal pace" if f["velocity_ratio"] > 3 else None),
    "amt_24h_ratio": ("SPEND_SPIKE", lambda t, f: f"Money out in 24 hours is {f['amt_24h_ratio']:.0f}x the customer's daily average" if f["amt_24h_ratio"] > 10 else None),
    "declines_1h": ("DECLINES", lambda t, f: f"{f['declines_1h']:.0f} declined attempts in the past hour" if f["declines_1h"] >= 1 else None),
    "small_1h": ("CARD_TESTING", lambda t, f: f"{f['small_1h']:.0f} tiny payments in the past hour, a typical card-testing sign" if f["small_1h"] >= 3 else None),
    "sequence_surprise": ("ODD_SEQUENCE", lambda t, f: "This type of transaction does not fit the customer's usual sequence" if f["sequence_surprise"] > 4 else None),
    "account_age_days": ("NEW_ACCOUNT", lambda t, f: f"Account is only {max(f['account_age_days'], 0):.0f} days old" if f["account_age_days"] < 60 else None),
    "credit_used_24h": ("CREDIT_RUSH", lambda t, f: f"{f['credit_used_24h'] * 100:.0f}% of the credit limit used in 24 hours" if f["credit_used_24h"] > .2 else None),
    "credit_used_7d": ("CREDIT_RUSH_7D", lambda t, f: f"{f['credit_used_7d'] * 100:.0f}% of the credit limit used in 7 days" if f["credit_used_7d"] > .3 else None),
    "spend_growth": ("SPEND_GROWTH", lambda t, f: f"This week's spending is {f['spend_growth']:.1f}x the customer's recent weekly level" if f["spend_growth"] > 2.5 else None),
    "device_flagged": ("FRAUD_DEVICE", lambda t, f: "This device was used in confirmed fraud" if f["device_flagged"] else None),
    "ip_flagged": ("FRAUD_NETWORK", lambda t, f: "This internet address was used in confirmed fraud" if f["ip_flagged"] else None),
    "recipient_flagged": ("FRAUD_RECIPIENT", lambda t, f: "The recipient account received money in confirmed fraud" if f["recipient_flagged"] else None),
    "txn_hops_to_fraud": ("LINKED_TO_FRAUD", lambda t, f: _hop(f["txn_hops_to_fraud"], "The recipient, device or network used here")),
    "acct_hops_to_fraud": ("ACCOUNT_LINKED", lambda t, f: "This account received money in confirmed fraud" if f["acct_hops_to_fraud"] == 0 else _hop(f["acct_hops_to_fraud"], "The customer's account")),
    "device_accounts": ("SHARED_DEVICE", lambda t, f: f"This device is used by {f['device_accounts']:.0f} different accounts" if f["device_accounts"] >= 2 else None),
    "ip_accounts": ("SHARED_NETWORK", lambda t, f: f"This internet address is used by {f['ip_accounts']:.0f} different accounts" if f["ip_accounts"] >= 2 else None),
    "recipient_shared_device": ("RECIPIENT_SHARES_DEVICE", lambda t, f: f"The recipient shares a device or network with {f['recipient_shared_device'] - 1:.0f} other accounts" if f["recipient_shared_device"] >= 2 else None),
    "ring_accounts": ("RING", lambda t, f: f"Part of a group of {f['ring_accounts']:.0f} accounts sharing devices or networks" if f["ring_accounts"] >= 3 else None),
    "recipient_senders_7d": ("COLLECTOR_ACCOUNT", lambda t, f: f"The recipient was paid by {f['recipient_senders_7d']:.0f} different accounts in 7 days" if f["recipient_senders_7d"] >= 4 else None),
    "pass_through": ("PASS_THROUGH", lambda t, f: f"{f['pass_through'] * 100:.0f}% of money received in the last 24 hours is being sent straight out" if .5 <= f["pass_through"] <= 1.05 else None),
    "fraud_rank_acct": ("NEAR_FRAUD", lambda t, f: "The customer's account sits close to confirmed fraud in the payment network" if f["fraud_rank_acct"] > 3 else None),
    "fraud_rank_recipient": ("RECIPIENT_NEAR_FRAUD", lambda t, f: "The recipient sits close to confirmed fraud in the payment network" if f["fraud_rank_recipient"] > 3 else None),
    "community_flag_share": ("RISKY_COMMUNITY", lambda t, f: f"{f['community_flag_share'] * 100:.0f}% of this account's network community is confirmed fraud" if f["community_flag_share"] > .05 else None),
}


# Hard network facts that add points to the graph score. Always shown, and shown first: the model may lean on
# other clues, but "the payee is confirmed fraud" is what an investigator needs to know.
NETWORK_EVIDENCE = ("recipient_flagged", "device_flagged", "ip_flagged", "device_accounts", "ip_accounts", "recipient_shared_device")


def explain(txn: dict[str, Any], f: F, contributions: dict[str, float], top: int = 6) -> list[dict[str, Any]]:
    """source: 'network' = a fact from the entity graph, 'model' = a SHAP contribution. impact is always the SHAP value."""
    txn = {**txn, "amount": float(txn["amount"])}
    ranked = [n for n, v in sorted(contributions.items(), key=lambda kv: -kv[1]) if v > 0.01]
    out, used = [], set()
    for source, name in [("network", n) for n in NETWORK_EVIDENCE] + [("model", n) for n in ranked]:
        if len(out) == top:
            break
        code, template = T.get(name, ("", None))
        text = template(txn, f) if template and code not in used else None
        if text:
            used.add(code)
            out.append(dict(code=code, text=text, source=source, feature=name, value=round(f[name], 4),
                            impact=round(contributions.get(name, 0.0), 3)))
    return out
