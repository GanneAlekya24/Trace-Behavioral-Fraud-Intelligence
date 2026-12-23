"""Load customers/accounts/devices/merchants (+ evaluation truth) from the simulator's CSVs."""
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

from ..settings import settings

REF = {"customers": "customers", "accounts": "accounts", "devices": "devices", "merchants": "merchants"}
TRUTH = {"txn_labels": ("ground_truth.csv", "truth.txn_labels"), "fraud_entities": ("fraud_entities.csv", "truth.fraud_entities")}


def _copy(engine, table: str, df: pd.DataFrame) -> None:
    df = df.astype(object).where(df.notna(), None)
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur, cur.copy(f"COPY {table} ({','.join(df.columns)}) FROM STDIN") as cp:
            for row in df.itertuples(index=False):
                cp.write_row(row)
        raw.commit()
    finally:
        raw.close()


def load_postgres(data_dir: str | Path, url: str | None = None) -> dict[str, int]:
    d, engine, counts = Path(data_dir), create_engine(url or settings.postgres_url), {}
    with engine.begin() as c:
        c.execute(text("TRUNCATE accounts, customers, devices, merchants, truth.txn_labels, truth.fraud_entities RESTART IDENTITY"))
    for name in REF:  # customers before accounts (foreign key)
        df = pd.read_csv(d / f"{name}.csv")
        if name == "accounts":
            df["account_opened"] = pd.to_datetime(df["account_opened"]).dt.date
        _copy(engine, name, df)
        counts[name] = len(df)
    for name, (file, table) in TRUTH.items():
        df = pd.read_csv(d / file)
        if name == "txn_labels":
            df["campaign_id"] = df["campaign_id"].replace("", None)
        _copy(engine, table, df)
        counts[table] = len(df)
    return counts
