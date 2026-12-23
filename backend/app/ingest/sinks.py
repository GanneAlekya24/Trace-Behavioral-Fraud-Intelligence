"""Where data goes: Postgres."""
from typing import Protocol

from sqlalchemy import MetaData, Table, create_engine
from sqlalchemy.dialects.postgresql import insert

from ..settings import settings
from .mapping import Transaction


class TxnSink(Protocol):
    def write(self, txns: list[Transaction]) -> None: ...


class PostgresSink:
    def __init__(self, url: str | None = None):
        self.engine = create_engine(url or settings.postgres_url, pool_pre_ping=True)
        self.table = Table("transactions", MetaData(), autoload_with=self.engine)

    def write(self, txns: list[Transaction]) -> None:
        if not txns:
            return
        stmt = insert(self.table).on_conflict_do_nothing(index_elements=["txn_id"])  # safe to redeliver
        with self.engine.begin() as conn:
            conn.execute(stmt, [t.pg_row() for t in txns])
