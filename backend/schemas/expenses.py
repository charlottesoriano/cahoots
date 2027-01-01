import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

from models.expenses import SplitType
from schemas.validators import Text

# matches the numeric(10,2) columns. Decimal, never float: 0.1 + 0.2 != 0.3 in floats
Money = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]

# for responses. without an example, /docs makes up a number with 100 digits
Amount = Annotated[Decimal, Field(examples=["10.00"])]


class ShareCreate(BaseModel):
    user_id: str
    amount_owed: Money


class ExpenseCreate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"amount": "30.00", "description": "Dinner"},
        {"amount": "30.00", "currency": "EUR", "description": "Taxi", "split_type": "custom", "shares": [{"user_id": "user_2abc", "amount_owed": "10.00"}, {"user_id": "user_2def", "amount_owed": "20.00"}]},
    ]}}

    amount: Money
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")
    description: Text
    split_type: SplitType = SplitType.equal
    # who fronted the money. left out = the person adding the expense
    paid_by: str | None = None
    # equal split only: who shares the cost. left out = every member of the event
    participants: list[str] | None = Field(default=None, min_length=1)
    # custom split only: exactly what each person owes
    shares: list[ShareCreate] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check_split(self):
        if self.split_type == SplitType.equal:
            if self.shares is not None:
                raise ValueError("shares is only for custom splits")
            user_ids = self.participants or []
        else:
            if self.participants is not None:
                raise ValueError("participants is only for equal splits")
            if self.shares is None:
                raise ValueError("custom splits need shares")
            if sum(share.amount_owed for share in self.shares) != self.amount:
                raise ValueError("shares must add up to the expense amount")
            user_ids = [share.user_id for share in self.shares]

        if len(set(user_ids)) != len(user_ids):
            raise ValueError("each person can only be listed once")
        return self


# every field is optional: only what is sent changes. the split rules are checked
# after combining this with the saved expense (services/expenses.py)
class ExpenseUpdate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"amount": "45.00"},
    ]}}

    amount: Money | None = None
    currency: str | None = None
    description: str | None = None
    split_type: SplitType | None = None
    paid_by: str | None = None
    participants: list[str] | None = None
    shares: list[ShareCreate] | None = None


class ShareRead(BaseModel):
    user_id: str
    amount_owed: Amount

    class Config:
        from_attributes = True


class ExpenseRead(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    paid_by: str
    created_by: str
    amount: Amount
    currency: str
    description: str
    split_type: SplitType
    created_at: datetime
    shares: list[ShareRead]

    class Config:
        from_attributes = True


class BalanceRead(BaseModel):
    user_id: str
    display_name: str
    # positive = is owed money, negative = owes money
    balance: Amount


class TransferRead(BaseModel):
    from_user_id: str
    to_user_id: str
    amount: Amount


# one per currency: USD debts can't cancel out EUR debts
class SettlementRead(BaseModel):
    currency: str
    balances: list[BalanceRead]
    transfers: list[TransferRead]
