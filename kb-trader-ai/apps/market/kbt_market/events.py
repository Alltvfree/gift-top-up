"""Canonical market events (schema_version 1).

All prices/sizes are Decimal and serialise as JSON strings, never floats.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid4().hex


class Quote(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_type: Literal["Quote"] = "Quote"
    schema_version: Literal[1] = 1
    event_id: str = Field(default_factory=new_id)
    correlation_id: str = Field(default_factory=new_id)
    event_time_utc: datetime  # provider time if supplied, else == received_time_utc
    received_time_utc: datetime
    source: str
    venue: str
    instrument_id: str  # canonical, e.g. "BTC/USDT"
    bid: Decimal
    ask: Decimal
    bid_size: Optional[Decimal] = None
    ask_size: Optional[Decimal] = None
    sequence: Optional[int] = None

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> Decimal:
        return self.ask - self.bid


def subject_for(q: Quote) -> str:
    """NATS subject: md.quote.<venue>.<instrument>; '/' and '.' are not legal inside a token."""
    inst = q.instrument_id.replace("/", "-").replace(".", "_")
    return f"md.quote.{q.venue}.{inst}"
