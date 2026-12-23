"""Validate incoming transactions and turn them into rows for Postgres."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, field_validator


class Transaction(BaseModel):
    txn_id: str
    ts: datetime
    customer_id: str
    account_id: str
    channel: Literal["UPI", "CARD", "NEFT", "INTL"]
    amount: float
    currency: str = "INR"
    merchant_id: Optional[str] = None
    merchant_category: Optional[str] = None
    recipient_account: Optional[str] = None
    device_id: Optional[str] = None
    ip_address: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    status: Literal["approved", "declined"]

    @field_validator("amount")
    @classmethod
    def positive(cls, v: float) -> float:
        if not v > 0:
            raise ValueError("amount must be > 0")
        return v

    def pg_row(self) -> dict:
        return self.model_dump()
