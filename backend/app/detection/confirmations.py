"""Historical fraud confirmations: how the bank 'already knows' about past fraud.

A real bank learns about fraud late (customer complaints, chargebacks) and never hears about some of it.
We reproduce that: 85% of true fraud is reported, 3 to 14 days after it happened. This table is the ONLY fraud
knowledge the detection engine gets; the full answers in the `truth` schema are for evaluation alone.
"""
import hashlib
from datetime import timedelta

import pandas as pd

REPORT_RATE = 0.85
MIN_DELAY_DAYS, MAX_DELAY_DAYS = 3.0, 14.0


def _unit(txn_id: str, salt: str) -> float:
    """Stable pseudo-random number in [0, 1) so the same fraud is always reported the same way."""
    return int.from_bytes(hashlib.blake2b(f"{salt}:{txn_id}".encode(), digest_size=8).digest(), "big") / 2**64


def simulate_confirmations(fraud: pd.DataFrame) -> pd.DataFrame:
    """fraud: txn_id, ts of truly fraudulent transactions -> txn_id, confirmed_at, source."""
    kept = fraud[[_unit(t, "reported") < REPORT_RATE for t in fraud.txn_id]]
    delay = [timedelta(days=MIN_DELAY_DAYS + _unit(t, "delay") * (MAX_DELAY_DAYS - MIN_DELAY_DAYS)) for t in kept.txn_id]
    return pd.DataFrame(dict(txn_id=kept.txn_id.to_numpy(), confirmed_at=pd.to_datetime(kept.ts).to_numpy() + pd.to_timedelta(delay),
                             source="bank_history"))
