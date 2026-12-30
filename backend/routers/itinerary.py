from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from core.permissions import get_event_member, require_organizer
from core.realtime import manager
from database.database import get_session
from models import EventMember, ItineraryItem
from schemas.itineraries import ItineraryCreate, ItineraryRead, ItineraryUpdate, ItineraryUpdateOrder
from core.security import get_current_user
from services.notifications import notify_event_members
from fastapi import Depends
import uuid

router = APIRouter(
    prefix="/itinerary",
    tags=["itinerary"],
    dependencies=[Depends(get_current_user)] # only authenticated users can access this router
)

# tell everyone viewing the event about a change. runs after the response is sent,
# so the person who made the change never waits on other people's connections.
# mode="json" turns UUIDs and datetimes into strings, which send_json needs
def broadcast_change(background_tasks: BackgroundTasks, event_id: uuid.UUID, action: str, items: list[ItineraryRead]):
    background_tasks.add_task(
        manager.broadcast,
        event_id,
        {"type": f"itinerary.{action}", "items": [item.model_dump(mode="json") for item in items]},
    )

# push notification for members who don't have the event open. reordering doesn't send
# one: dragging a few items around would flood everyone
def notify_change(background_tasks: BackgroundTasks, item: ItineraryRead, actor_id: str, text: str):
    background_tasks.add_task(
        notify_event_members, item.event_id, actor_id, "itinerary_change", text, item.id
    )

# get itineraries for the event (for organizer or guest)
@router.get("/{event_id}", response_model=list[ItineraryRead])
async def get_itineraries_for_event(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    itineraries = await session.execute(
        select(ItineraryItem).where(ItineraryItem.event_id == event_id)
    )
    # order by day_index and sort_order
    itineraries = sorted(itineraries.scalars().all(), key=lambda x: (x.day_index, x.sort_order))
    return itineraries


# create
@router.post("/{event_id}/create", response_model=ItineraryRead)
async def create_itinerary(
    event_id: uuid.UUID,
    payload: ItineraryCreate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    itinerary = ItineraryItem(**payload.model_dump(), created_by=member.user_id, event_id=event_id)
    
    try:
        session.add(itinerary)
        await session.flush()

        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        raise HTTPException(status_code=500, detail="Failed to create itinerary")
    
    await session.refresh(itinerary)
    result = ItineraryRead.model_validate(itinerary)
    broadcast_change(background_tasks, event_id, "created", [result])
    notify_change(background_tasks, result, result.created_by, f"added {result.title} to the itinerary")
    return result

# bulk reorder (can be updated by organizer and guest)
# accepts ordered list of IDs
@router.patch("/{event_id}/reorder", response_model=list[ItineraryRead])
async def bulk_reorder_itineraries(
    event_id: uuid.UUID,
    payload: list[ItineraryUpdateOrder],
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    ids = [item.itinerary_id for item in payload]
    result = await session.execute(
        select(ItineraryItem).where(ItineraryItem.id.in_(ids))
    )
    itineraries_by_id = {itinerary.id: itinerary for itinerary in result.scalars().all()}

    # validate the whole batch before mutating anything, so a bad id in the
    # payload can't leave some items reordered and others untouched
    for item in payload:
        itinerary = itineraries_by_id.get(item.itinerary_id)
        if itinerary is None or itinerary.event_id != event_id:
            raise HTTPException(status_code=404, detail="Itinerary not found")

    for item in payload:
        itineraries_by_id[item.itinerary_id].sort_order = item.sort_order

    result = [
        ItineraryRead.model_validate(itineraries_by_id[item.itinerary_id])
        for item in payload
    ]
    await session.commit()
    broadcast_change(background_tasks, event_id, "reordered", result)
    return result


# update (can be updated by organizer or guest)
@router.patch("/{event_id}/{itinerary_id}", response_model=ItineraryRead)
async def update_itinerary(
    event_id: uuid.UUID,
    itinerary_id: uuid.UUID,
    payload: ItineraryUpdate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    itinerary = await session.get(ItineraryItem, itinerary_id)
    if itinerary is None or itinerary.event_id != event_id:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(itinerary, field, value)
    itinerary.last_updated_by = member.user_id
    itinerary.last_updated_at = datetime.now(timezone.utc)
    session.add(itinerary)
    await session.commit()
    await session.refresh(itinerary)
    result = ItineraryRead.model_validate(itinerary)
    broadcast_change(background_tasks, event_id, "updated", [result])
    notify_change(background_tasks, result, result.last_updated_by, f"updated {result.title} in the itinerary")
    return result


# delete (can be deleted by organizer)
@router.delete("/{event_id}/{itinerary_id}", response_model=ItineraryRead)
async def delete_itinerary(
    event_id: uuid.UUID,
    itinerary_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(require_organizer),
    session: AsyncSession = Depends(get_session),
):
    itinerary = await session.get(ItineraryItem, itinerary_id)
    if itinerary is None or itinerary.event_id != event_id:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    result = ItineraryRead.model_validate(itinerary)
    deleted_by = member.user_id # read before commit, which expires member
    await session.delete(itinerary)
    await session.commit()
    broadcast_change(background_tasks, event_id, "deleted", [result])
    notify_change(background_tasks, result, deleted_by, f"removed {result.title} from the itinerary")
    return result