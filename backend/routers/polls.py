import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from core.permissions import get_event_member, require_organizer
from core.realtime import manager
from core.security import get_current_user
from database.database import get_session
from models import EventMember, Poll, PollOption, PollStatus, PollVote
from schemas.polls import PollCreate, PollRead, VoteCreate
from services.notifications import notify_event_members
from services.polls import build_options, is_open, poll_results

router = APIRouter(
    prefix="/polls",
    tags=["polls"],
    dependencies=[Depends(get_current_user)] # only authenticated users can access this router
)

# load each poll with its options, and each option with its votes
def select_polls():
    return select(Poll).options(selectinload(Poll.options).selectinload(PollOption.votes))


# load a poll that is about to be changed. with_for_update makes other votes and
# closes on the same poll wait their turn, so a double tap can't count as two votes
# and nobody can vote while the poll is being closed
async def get_poll_for_update(
    event_id: uuid.UUID,
    poll_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
) -> Poll:
    poll = (await session.exec(
        select_polls().where(Poll.id == poll_id, Poll.event_id == event_id).with_for_update()
    )).first()
    if poll is None:
        raise HTTPException(status_code=404, detail="Poll not found")
    return poll


# save, read the results back, and send them to everyone viewing the event
async def save_and_broadcast(
    session: AsyncSession, background_tasks: BackgroundTasks, event_id: uuid.UUID, poll_id: uuid.UUID, action: str
) -> PollRead:
    try:
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        raise HTTPException(status_code=500, detail="Failed to save poll")

    poll = (await session.exec(select_polls().where(Poll.id == poll_id))).one()
    result = poll_results(poll)
    background_tasks.add_task(
        manager.broadcast, event_id, {"type": f"poll.{action}", "poll": result.model_dump(mode="json")}
    )
    return result


# create a poll with its options (organizer only)
@router.post("/{event_id}/create", response_model=PollRead, status_code=201)
async def create_poll(
    event_id: uuid.UUID,
    payload: PollCreate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(require_organizer),
    session: AsyncSession = Depends(get_session),
):
    poll = Poll(
        event_id=event_id,
        question=payload.question,
        closes_at=payload.closes_at,
        created_by=member.user_id,
        options=build_options(payload.options),
    )
    session.add(poll)
    result = await save_and_broadcast(session, background_tasks, event_id, poll.id, "created")
    background_tasks.add_task(
        notify_event_members, event_id, result.created_by, "new_poll", f"started a poll: {result.question}", result.id
    )
    return result


# list polls with their results, newest first (organizer or guest)
@router.get("/{event_id}", response_model=list[PollRead])
async def get_polls(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    polls = await session.exec(
        select_polls().where(Poll.event_id == event_id).order_by(Poll.created_at.desc())
    )
    return [poll_results(poll) for poll in polls.all()]


# one poll with its results (organizer or guest)
@router.get("/{event_id}/{poll_id}", response_model=PollRead)
async def get_poll(
    event_id: uuid.UUID,
    poll_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    poll = (await session.exec(
        select_polls().where(Poll.id == poll_id, Poll.event_id == event_id)
    )).first()
    if poll is None:
        raise HTTPException(status_code=404, detail="Poll not found")
    return poll_results(poll)


# vote, or change your vote (organizer or guest)
@router.post("/{event_id}/{poll_id}/vote", response_model=PollRead)
async def vote(
    event_id: uuid.UUID,
    payload: VoteCreate,
    background_tasks: BackgroundTasks,
    poll: Poll = Depends(get_poll_for_update),
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    if not is_open(poll):
        raise HTTPException(status_code=409, detail="This poll is closed")
    if payload.option_id not in {option.id for option in poll.options}:
        raise HTTPException(status_code=404, detail="Option not found in this poll")

    # one vote per person per poll: move the existing vote instead of adding another
    votes = [vote for option in poll.options for vote in option.votes]
    current = next((vote for vote in votes if vote.user_id == member.user_id), None)
    if current is None:
        session.add(PollVote(poll_option_id=payload.option_id, user_id=member.user_id))
    else:
        current.poll_option_id = payload.option_id
    return await save_and_broadcast(session, background_tasks, event_id, poll.id, "voted")


# close a poll (organizer only). closing it twice is fine
@router.post("/{event_id}/{poll_id}/close", response_model=PollRead)
async def close_poll(
    event_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(require_organizer),
    poll: Poll = Depends(get_poll_for_update),
    session: AsyncSession = Depends(get_session),
):
    if poll.status == PollStatus.closed:
        return poll_results(poll)
    poll.status = PollStatus.closed
    return await save_and_broadcast(session, background_tasks, event_id, poll.id, "closed")
