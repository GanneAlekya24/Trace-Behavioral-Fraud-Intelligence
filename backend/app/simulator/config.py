"""Simulation settings. Everything is deterministic for a given seed."""
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SimConfig:
    n_customers: int = 5000
    days: int = 180
    start: datetime = datetime(2026, 6, 1)
    seed: int = 42
    n_merchants: int = 600
    fraud_scale: float = 1.0  # multiplies how many fraud campaigns are injected

    def __post_init__(self) -> None:
        if self.n_customers < 300:
            raise ValueError("n_customers must be at least 300")
        if self.days < 60:
            raise ValueError("days must be at least 60")

    def counts(self) -> dict[str, int]:
        """Number of fraud campaigns per scenario, scaled to population size."""
        s = self.n_customers / 5000 * self.fraud_scale
        return {
            "account_takeover": max(2, round(60 * s)),
            "mule_ring": max(1, round(4 * s)),
            "card_testing": max(2, round(25 * s)),
            "device_farm": max(1, round(3 * s)),
            "bust_out": max(1, round(20 * s)),
        }
