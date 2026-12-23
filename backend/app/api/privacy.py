"""PII masking by role. Analysts see what they need to investigate, not more:

| Field          | Analyst     | Senior investigator, admin |
|----------------|-------------|----------------------------|
| Phone number   | XXXXXX3210  | full                       |
| Monthly income | hidden      | full                       |

Masking happens in the API, so the full value never reaches an analyst's browser. Device ids, account ids and IP
addresses stay visible: investigators need them to follow links between accounts in the network.
The AI assistant never receives the customer's name or phone number, whatever the role.
The signed-in role is remembered for the current request by `deps.viewer`.
"""
from contextvars import ContextVar

from ..auth.users import RANK

_role: ContextVar[str] = ContextVar("trace_role", default="analyst")  # outside a request: the strictest view


def set_role(role: str) -> None:
    _role.set(role)


def sees_pii() -> bool:
    return RANK.get(_role.get(), 0) >= RANK["senior_investigator"]


def mask_phone(phone: str | None) -> str | None:
    if not phone or sees_pii():
        return phone
    digits = "".join(ch for ch in phone if ch.isdigit())
    return "X" * max(len(digits) - 4, 0) + digits[-4:]


def mask_income(income: int | None) -> int | None:
    return income if sees_pii() else None
