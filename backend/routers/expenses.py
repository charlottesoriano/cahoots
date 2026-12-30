import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from core.permissions import get_event_member
from core.realtime import manager
from core.security import get_current_user
from database.database import get_session
from models import EventMember, Expense, ExpenseShare, SplitType, User
from schemas.expenses import BalanceRead, ExpenseCreate, ExpenseRead, SettlementRead, TransferRead
from services.settlement import net_balances, simplify_debts, split_equally

router = APIRouter(
    prefix="/expenses",
    tags=["expenses"],
    dependencies=[Depends(get_current_user)] # only authenticated users can access this router
)

# selectinload fetches the shares up front. with an async session, touching
# expense.shares without it raises MissingGreenlet instead of loading them
def select_expenses():
    return select(Expense).options(selectinload(Expense.shares))


# add an expense (organizer or guest)
@router.post("/{event_id}/create", response_model=ExpenseRead, status_code=201)
async def create_expense(
    event_id: uuid.UUID,
    payload: ExpenseCreate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    # oldest member first, so leftover cents always go to the same people
    member_ids = (await session.exec(
        select(EventMember.user_id)
        .where(EventMember.event_id == event_id)
        .order_by(EventMember.joined_at, EventMember.user_id)
    )).all()

    paid_by = payload.paid_by or member.user_id
    if payload.split_type == SplitType.equal:
        shares = split_equally(payload.amount, payload.participants or list(member_ids))
    else:
        shares = {share.user_id: share.amount_owed for share in payload.shares}

    # nobody outside the event can pay or owe
    if not {paid_by, *shares} <= set(member_ids):
        raise HTTPException(status_code=422, detail="Everyone on an expense must be a member of the event")

    expense = Expense(
        **payload.model_dump(exclude={"paid_by", "participants", "shares"}),
        event_id=event_id,
        paid_by=paid_by,
        shares=[ExpenseShare(user_id=user_id, amount_owed=amount) for user_id, amount in shares.items()],
    )
    expense_id = expense.id
    try:
        session.add(expense)
        await session.commit() # saves the expense and its shares together
    except SQLAlchemyError:
        await session.rollback()
        raise HTTPException(status_code=500, detail="Failed to create expense")

    expense = (await session.exec(select_expenses().where(Expense.id == expense_id))).one()
    result = ExpenseRead.model_validate(expense)
    background_tasks.add_task(
        manager.broadcast, event_id, {"type": "expense.created", "expense": result.model_dump(mode="json")}
    )
    return result


# list expenses, newest first (organizer or guest)
@router.get("/{event_id}", response_model=list[ExpenseRead])
async def get_expenses(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    expenses = await session.exec(
        select_expenses().where(Expense.event_id == event_id).order_by(Expense.created_at.desc())
    )
    return expenses.all()


# who owes who, worked out fresh from the expenses every time (organizer or guest)
@router.get("/{event_id}/settlement", response_model=list[SettlementRead])
async def get_settlement(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    expenses = (await session.exec(select_expenses().where(Expense.event_id == event_id))).all()
    by_currency = net_balances(expenses)

    user_ids = {user_id for balances in by_currency.values() for user_id in balances}
    names = dict((await session.exec(select(User.id, User.display_name).where(User.id.in_(user_ids)))).all())

    return [
        SettlementRead(
            currency=currency,
            balances=[
                BalanceRead(user_id=user_id, display_name=names[user_id], balance=balance)
                for user_id, balance in sorted(balances.items(), key=lambda item: (-item[1], item[0]))
            ],
            transfers=[TransferRead(**transfer._asdict()) for transfer in simplify_debts(balances)],
        )
        for currency, balances in sorted(by_currency.items())
    ]
