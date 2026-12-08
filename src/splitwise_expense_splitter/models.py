"""Domain models for group expense splitting and debt settlement."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class SplitType(StrEnum):
    """Supported expense split modes."""

    EQUAL = "equal"
    EXACT = "exact"
    PERCENT = "percent"
    SHARES = "shares"


class GroupCreate(BaseModel):
    """Payload to create an expense group."""

    name: str = Field(min_length=1, max_length=100)
    currency: str = Field(default="USD", min_length=3, max_length=6)
    members: list[str] = Field(min_length=2)


class GroupRecord(BaseModel):
    """Stored group with its member roster."""

    id: int
    name: str
    currency: str
    members: list[str]
    created_at: str


class ExpenseCreate(BaseModel):
    """Payload to record a shared expense."""

    description: str = Field(min_length=1, max_length=200)
    paid_by: str = Field(min_length=1)
    amount: float = Field(gt=0)
    split_type: SplitType = SplitType.EQUAL
    participants: list[str] | None = None
    allocations: dict[str, float] | None = None
    category: str = Field(default="general", max_length=50)
    occurred_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ExpenseRecord(BaseModel):
    """Stored expense with resolved per-member owe amounts (in cents)."""

    id: int
    group_id: int
    description: str
    paid_by: str
    amount_cents: int
    split_type: SplitType
    shares_cents: dict[str, int]
    category: str
    occurred_at: str


class SettlementCreate(BaseModel):
    """Payload to record an actual payment settling debt between members."""

    payer: str = Field(min_length=1)
    payee: str = Field(min_length=1)
    amount: float = Field(gt=0)
    note: str = Field(default="settlement", max_length=120)
    settled_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class SettlementRecord(BaseModel):
    """Stored manual settlement record."""

    id: int
    group_id: int
    payer: str
    payee: str
    amount_cents: int
    note: str
    settled_at: str


class TransferInstruction(BaseModel):
    """Minimal settlement transfer suggested by debt simplification."""

    from_member: str
    to_member: str
    amount_cents: int
    amount: float


class GroupBalanceSummary(BaseModel):
    """Net balances and minimal settlement plan for a group."""

    group_id: int
    group_name: str
    currency: str
    total_spent_cents: int
    net_balances_cents: dict[str, int]
    transfers: list[TransferInstruction]
