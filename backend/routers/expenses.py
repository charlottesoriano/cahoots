import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from core.permissions import get_event_member
from core.realtime import manager
from core.security import get_current_user
from database.database import get_session
from models import EventMember, EventRole, Expense, ExpenseShare, SplitType, User
from schemas.expenses import BalanceRead, ExpenseCreate, ExpenseRead, ExpenseUpdate, SettlementRead, TransferRead
from services.expenses import apply_update
from services.notifications import queue_notifications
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


# tell everyone viewing the event about a change, after the response is sent
def broadcast_change(background_tasks: BackgroundTasks, event_id: uuid.UUID, action: str, expense: ExpenseRead):
    background_tasks.add_task(
        manager.broadcast, event_id, {"type": f"expense.{action}", "expense": expense.model_dump(mode="json")}
    )


# work out what each person owes, and check that nobody outside the event is involved
async def build_shares(
    event_id: uuid.UUID, payload: ExpenseCreate, paid_by: str, session: AsyncSession
) -> list[ExpenseShare]:
    # oldest member first, so leftover cents always go to the same people
    member_ids = (await session.exec(
        select(EventMember.user_id)
        .where(EventMember.event_id == event_id)
        .order_by(EventMember.joined_at, EventMember.user_id)
    )).all()

    if payload.split_type == SplitType.equal:
        shares = split_equally(payload.amount, payload.participants or list(member_ids))
    else:
        shares = {share.user_id: share.amount_owed for share in payload.shares}

    if not {paid_by, *shares} <= set(member_ids):
        raise HTTPException(status_code=422, detail="Everyone on an expense must be a member of the event")
    return [ExpenseShare(user_id=user_id, amount_owed=amount) for user_id, amount in shares.items()]


# load an expense that is about to be changed. only the person who added
# it, the person who paid or an organizer may do that, since it changes what everyone owes
async def get_editable_expense(
    event_id: uuid.UUID,
    expense_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
) -> Expense:
    # with_for_update makes a second edit wait for the first one to finish.
    # without it, two edits at once could each add their own set of shares
    expense = (await session.exec(
        select_expenses().where(Expense.id == expense_id, Expense.event_id == event_id).with_for_update()
    )).first()
    if expense is None:
        raise HTTPException(status_code=404, detail="Expense not found")
    if member.role != EventRole.organizer and member.user_id not in (expense.created_by, expense.paid_by):
        raise HTTPException(status_code=403, detail="Only the person who added it, the person who paid or an organizer can change this expense")
    return expense


@router.post("/{event_id}/create", response_model=ExpenseRead, status_code=201, summary="Add an expense")
async def create_expense(
    event_id: uuid.UUID,
    payload: ExpenseCreate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Left out, `paid_by` is you and the cost is split between everyone in the event.

    - **Equal split:** use `participants` to split between only some people. Leftover cents go to
      the first people, so the shares always add up.
    - **Custom split:** set `split_type` to `custom` and list what each person owes in `shares`. It
      has to add up to `amount`.

    Everyone listed has to be in the event.
    """
    paid_by = payload.paid_by or member.user_id
    shares = await build_shares(event_id, payload, paid_by, session)

    expense = Expense(
        **payload.model_dump(exclude={"paid_by", "participants", "shares"}),
        event_id=event_id,
        paid_by=paid_by,
        created_by=member.user_id, # always the logged-in user, never taken from the request
        shares=shares,
    )
    expense_id = expense.id
    try:
        session.add(expense)
        await queue_notifications(
            session, event_id, member.user_id, "new_expense",
            f"added an expense: {payload.description} ({payload.currency} {payload.amount:.2f})", expense_id,
        )
        await session.commit() # saves the expense, its shares and the notifications together
    except SQLAlchemyError:
        await session.rollback()
        raise HTTPException(status_code=500, detail="Failed to create expense")

    expense = (await session.exec(select_expenses().where(Expense.id == expense_id))).one()
    result = ExpenseRead.model_validate(expense)
    broadcast_change(background_tasks, event_id, "created", result)
    return result


@router.get("/{event_id}", response_model=list[ExpenseRead], summary="List expenses")
async def get_expenses(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Newest first."""
    expenses = await session.exec(
        select_expenses().where(Expense.event_id == event_id).order_by(Expense.created_at.desc())
    )
    return expenses.all()


@router.patch("/{event_id}/{expense_id}", response_model=ExpenseRead, summary="Edit an expense")
async def update_expense(
    event_id: uuid.UUID,
    payload: ExpenseUpdate,
    background_tasks: BackgroundTasks,
    expense: Expense = Depends(get_editable_expense),
    session: AsyncSession = Depends(get_session),
):
    """For whoever added it, whoever paid, or an organizer. Send only what changes, and the shares are
    worked out again when needed.
    """
    try:
        updated = apply_update(expense, payload)
    except ValidationError as error:
        # same 422 response FastAPI gives when a request body is invalid
        raise RequestValidationError([{**e, "loc": ("body", *e["loc"])} for e in error.errors()])

    shares = await build_shares(event_id, updated, updated.paid_by, session)
    for field, value in updated.model_dump(exclude={"participants", "shares"}).items():
        setattr(expense, field, value)
    expense.shares = shares # the old share rows are deleted (cascade_delete on the model)

    expense_id = expense.id
    try:
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        raise HTTPException(status_code=500, detail="Failed to update expense")

    expense = (await session.exec(select_expenses().where(Expense.id == expense_id))).one()
    result = ExpenseRead.model_validate(expense)
    broadcast_change(background_tasks, event_id, "updated", result)
    return result


@router.delete("/{event_id}/{expense_id}", response_model=ExpenseRead, summary="Delete an expense")
async def delete_expense(
    event_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    expense: Expense = Depends(get_editable_expense),
    session: AsyncSession = Depends(get_session),
):
    """For whoever added it, whoever paid, or an organizer. Returns the deleted expense."""
    result = ExpenseRead.model_validate(expense)
    await session.delete(expense)
    await session.commit()
    broadcast_change(background_tasks, event_id, "deleted", result)
    return result


@router.get("/{event_id}/settlement", response_model=list[SettlementRead], summary="See who owes who")
async def get_settlement(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Worked out from the expenses every time, separately for each currency.

    - **`balances`:** a positive amount is owed to that person, a negative one is what they owe.
    - **`transfers`:** the payments that settle everything.
    """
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
