"""Honest scorecard: TRACE vs the legacy rules on a period neither has seen. This is the only detection module
that looks at the ground truth."""
from typing import Any

import numpy as np
import pandas as pd

KS = (50, 100, 200, 500)


def _side(flag: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    tp, n = int((flag & y).sum()), int(flag.sum())
    return dict(alerts=n, fraud_caught=tp, false_alerts=n - tp, precision=round(tp / n, 4) if n else 0.0,
                recall=round(tp / max(int(y.sum()), 1), 4),
                false_positive_rate=round((n - tp) / max(int((~y).sum()), 1), 6))


def _precision_at(y: np.ndarray, order: np.ndarray) -> dict[str, float]:
    return {str(k): round(float(y[order[:k]].mean()), 4) for k in KS if k <= len(y)}


def evaluate(df: pd.DataFrame, alert_at: float) -> dict[str, Any]:
    """df (test period only): amount, risk, n_rules, rule_priority, is_fraud, scenario, campaign_id"""
    df = df.reset_index(drop=True)
    y = df.is_fraud.to_numpy(bool)
    trace, rules = df.risk.to_numpy() >= alert_at, df.n_rules.to_numpy() > 0
    by_risk = np.argsort(-df.risk.to_numpy(), kind="stable")
    by_rules = np.lexsort((-df.amount.to_numpy(float), -df.rule_priority.to_numpy()))
    same_volume = np.zeros(len(df), bool)
    same_volume[by_risk[:int(rules.sum())]] = True

    fraud = df[y].assign(trace=trace[y], rules=rules[y])
    scenarios = {}
    for name, g in fraud.groupby("scenario"):
        camp = g.groupby("campaign_id")[["trace", "rules"]].any()
        scenarios[name] = dict(transactions=len(g), trace_recall=round(float(g.trace.mean()), 4), rules_recall=round(float(g.rules.mean()), 4),
                               campaigns=len(camp), trace_campaigns=int(camp.trace.sum()), rules_campaigns=int(camp.rules.sum()))
    amt = lambda m: round(float(fraud.loc[m, "amount"].astype(float).sum()), 2)  # noqa: E731
    both, only_t, only_r = fraud.trace & fraud.rules, fraud.trace & ~fraud.rules, ~fraud.trace & fraud.rules
    none = ~fraud.trace & ~fraud.rules
    return dict(
        transactions=len(df), fraud=int(y.sum()), alert_threshold=alert_at,
        trace=dict(_side(trace, y), precision_at_k=_precision_at(y, by_risk)),
        rules=dict(_side(rules, y), precision_at_k=_precision_at(y, by_rules)),
        trace_at_rules_volume=_side(same_volume, y),
        overlap={k: dict(transactions=int(m.sum()), amount=amt(m)) for k, m in
                 dict(both=both, trace_only=only_t, rules_only=only_r, missed_by_both=none).items()},
        scenarios=scenarios,
        false_alerts_by_kind={k: int(v) for k, v in df.scenario[trace & ~y].value_counts().items()})


def to_text(r: dict[str, Any]) -> str:
    t, u, v = r["trace"], r["rules"], r["trace_at_rules_volume"]
    pct = lambda x: f"{x * 100:.1f}%"  # noqa: E731
    lines = [f"Unseen test period: {r['transactions']:,} transactions, {r['fraud']:,} fraudulent", "",
             f"{'':30}{'Legacy rules':>14}{'TRACE':>12}{'TRACE, same':>14}", f"{'':56}{'alert volume':>14}"]
    for label, key, f in (("Alerts raised", "alerts", "{:,}".format), ("Fraud caught", "fraud_caught", "{:,}".format),
                          ("False alerts", "false_alerts", "{:,}".format), ("Precision", "precision", pct),
                          ("Recall (share of fraud caught)", "recall", pct), ("False-positive rate", "false_positive_rate", lambda x: f"{x * 100:.3f}%")):
        lines.append(f"{label:30}{f(u[key]):>14}{f(t[key]):>12}{f(v[key]):>14}")
    for k in t["precision_at_k"]:
        lines.append(f"{'Precision@' + k:30}{pct(u['precision_at_k'][k]):>14}{pct(t['precision_at_k'][k]):>12}")
    lines += ["", f"{'Scenario':20}{'fraud txns':>11}{'rules':>9}{'TRACE':>9}   campaigns caught (rules / TRACE / total)"]
    for n, s in r["scenarios"].items():
        lines.append(f"{n:20}{s['transactions']:>11}{pct(s['rules_recall']):>9}{pct(s['trace_recall']):>9}   "
                     f"{s['rules_campaigns']} / {s['trace_campaigns']} / {s['campaigns']}")
    lines += ["", "Fraud transactions: " + ", ".join(f"{k.replace('_', ' ')} {m['transactions']}" for k, m in r["overlap"].items()),
              f"TRACE false alerts by kind: {r['false_alerts_by_kind']}"]
    return "\n".join(lines)
