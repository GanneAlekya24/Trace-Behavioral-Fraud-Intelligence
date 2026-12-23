"""One shared shape for every transaction row the simulator emits."""
from datetime import datetime
from typing import Any

COLS = ["ts", "customer_id", "account_id", "channel", "amount", "currency",
        "merchant_id", "merchant_category", "recipient_account", "device_id",
        "ip_address", "city", "country", "status", "is_fraud", "scenario", "campaign_id"]


def txn_row(ts: datetime, c: dict[str, Any], channel: str, amount: float, *, scenario: str,
            campaign: str = "", fraud: bool = False, merchant: dict | None = None,
            recipient: str | None = None, device: str | None = None, ip: str | None = None,
            city: str | None = None, country: str = "IN", status: str = "approved") -> dict:
    return dict(
        ts=ts, customer_id=c["customer_id"], account_id=c["account_id"], channel=channel,
        amount=round(float(amount), 2), currency="INR",
        merchant_id=merchant["merchant_id"] if merchant else None,
        merchant_category=merchant["category"] if merchant else None,
        recipient_account=recipient, device_id=device, ip_address=ip,
        city=city or c["city"], country=country, status=status,
        is_fraud=fraud, scenario=scenario, campaign_id=campaign)
