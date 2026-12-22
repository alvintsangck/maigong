from datetime import datetime, timezone
from typing import Literal

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Item(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    category: str | None = Field(default=None, index=True)
    unit: str = "件"
    quantity: float = 0
    min_quantity: float = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class StockMovement(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    item_id: int = Field(foreign_key="item.id", index=True)
    delta: float  # positive = bought, negative = used
    reason: str = "adjust"  # initial / purchase / use / adjust
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class LoginSession(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)  # never the token itself
    expires_at: int = Field(index=True)  # Unix time


class ItemCreate(SQLModel):
    name: str
    category: str | None = None
    unit: str = "件"
    quantity: float = Field(default=0, ge=0)
    min_quantity: float = Field(default=0, ge=0)


class ItemUpdate(SQLModel):
    name: str | None = None
    category: str | None = None
    unit: str | None = None
    quantity: float | None = Field(default=None, ge=0)
    min_quantity: float | None = Field(default=None, ge=0)


class ItemRead(SQLModel):
    id: int
    name: str
    category: str | None
    unit: str
    quantity: float
    min_quantity: float
    created_at: datetime
    updated_at: datetime
    is_low: bool

    @classmethod
    def from_item(cls, item: Item) -> "ItemRead":
        return cls(**item.model_dump(), is_low=item.quantity <= item.min_quantity)


class StockAdjust(SQLModel):
    delta: float
    reason: str = "adjust"
    note: str | None = None


# ---- photo scanning (step 3) ----


class ScanProposal(SQLModel):
    """One line Claude read from the photo, with our suggestion of what to do."""

    name: str
    quantity: float
    unit: str
    source_text: str
    mode: str  # "add" (receipt: bought this many) or "set" (shelf: now have this many)
    item_id: int | None  # existing item it matches, or None to create a new item
    item_name: str | None
    current_quantity: float | None
    resulting_quantity: float


class ScanResult(SQLModel):
    kind: str
    proposals: list[ScanProposal]


class ApplyChange(SQLModel):
    item_id: int | None = None
    name: str
    quantity: float = Field(ge=0)
    unit: str = "件"
    category: str | None = None
    mode: Literal["add", "set"] = "add"


class ApplyRequest(SQLModel):
    changes: list[ApplyChange]


class ApplyResult(SQLModel):
    applied: int
    items: list[ItemRead]
