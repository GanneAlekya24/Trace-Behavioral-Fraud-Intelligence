"""Build the full dataset (batch mode) and write it to disk."""
import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pandas as pd

from .config import SimConfig
from .fraud import plan_scenarios
from .normal import generate_normal
from .records import COLS
from .world import build_world

PUBLIC_CUSTOMER_COLS = ["customer_id", "name", "age", "segment", "city", "state", "monthly_income", "phone"]


@dataclass
class Dataset:
    customers: pd.DataFrame
    accounts: pd.DataFrame
    devices: pd.DataFrame
    merchants: pd.DataFrame
    transactions: pd.DataFrame   # what the bank sees: NO fraud labels
    ground_truth: pd.DataFrame   # txn_id -> is_fraud, scenario, campaign_id (for evaluation only)
    fraud_entities: pd.DataFrame
    manifest: dict


def generate(cfg: SimConfig | None = None) -> Dataset:
    cfg = cfg or SimConfig()
    w = build_world(cfg)
    fraud_rows = plan_scenarios(w)           # first: scenarios reserve customers / set 'new account' dates
    df = pd.concat([generate_normal(w), pd.DataFrame(fraud_rows, columns=COLS)], ignore_index=True)
    df["ts"] = pd.to_datetime(df["ts"])
    df = df[df["ts"] < cfg.start + timedelta(days=cfg.days)]
    df = df.sort_values("ts", kind="stable").reset_index(drop=True)
    df.insert(0, "txn_id", [f"T{i + 1:09d}" for i in range(len(df))])
    df["ts"] = df["ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    cust = pd.DataFrame(w.customers)
    truth = df[["txn_id", "is_fraud", "scenario", "campaign_id"]].copy()
    manifest = dict(
        config=dict(n_customers=cfg.n_customers, days=cfg.days, start=cfg.start.isoformat(), seed=cfg.seed),
        n_transactions=len(df), n_fraud=int(df.is_fraud.sum()), fraud_rate=round(float(df.is_fraud.mean()), 5),
        scenario_counts={k: int(v) for k, v in df.scenario.value_counts().items()},
        campaigns=int(df.loc[df.is_fraud, "campaign_id"].nunique()))
    return Dataset(
        customers=cust[PUBLIC_CUSTOMER_COLS],
        accounts=cust[["account_id", "customer_id", "account_type", "account_opened", "credit_limit"]],
        devices=pd.DataFrame(w.devices), merchants=pd.DataFrame(w.merchants)[["merchant_id", "category", "city"]],
        transactions=df.drop(columns=["is_fraud", "scenario", "campaign_id"]), ground_truth=truth,
        fraud_entities=pd.DataFrame(w.fraud_entities), manifest=manifest)


def save(ds: Dataset, out: str | Path) -> Path:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name in ["customers", "accounts", "devices", "merchants", "transactions", "ground_truth", "fraud_entities"]:
        getattr(ds, name).to_csv(out / f"{name}.csv", index=False)
    (out / "manifest.json").write_text(json.dumps(ds.manifest, indent=2))
    return out
