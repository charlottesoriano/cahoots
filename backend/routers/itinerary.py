from datetime import datetime, timezone
from typing import Annotated
from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from core.permissions import get_event_member, require_organizer
from core.realtime import manager
from database.database import get_session
from models import EventMember, ItineraryItem
from schemas.itineraries import Coordinates, ItineraryCreate, ItineraryRead, ItineraryUpdate, ItineraryUpdateOrder, TimeRange
from schemas.validators import check_edit
from core.security import get_current_user
from services.notifications import queue_notifications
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

# push notification for the other members. call it before commit, so it is saved together
# with the change. reordering doesn't send one: dragging a few items would flood everyone
async def notify_change(session: AsyncSession, item: ItineraryItem, actor_id: str, text: str):
    await queue_notifications(session, item.event_id, actor_id, "itinerary_change", text, item.id)

@router.get("/{event_id}", response_model=list[ItineraryRead], summary="List the itinerary")
async def get_itineraries_for_event(
    event_id: uuid.UUID,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Sorted by `day_index`, then `sort_order`."""
    itineraries = await session.execute(
        select(ItineraryItem).where(ItineraryItem.event_id == event_id)
    )
    # order by day_index and sort_order
    itineraries = sorted(itineraries.scalars().all(), key=lambda x: (x.day_index, x.sort_order))
    return itineraries


@router.post("/{event_id}/create", response_model=ItineraryRead, summary="Add an item")
async def create_itinerary(
    event_id: uuid.UUID,
    payload: ItineraryCreate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Anyone in the event can do this. The others get a notification."""
    itinerary = ItineraryItem(**payload.model_dump(), created_by=member.user_id, event_id=event_id)
    
    try:
        session.add(itinerary)
        await session.flush()
        await notify_change(session, itinerary, member.user_id, f"added {itinerary.title} to the itinerary")

        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        raise HTTPException(status_code=500, detail="Failed to create itinerary")
    
    await session.refresh(itinerary)
    result = ItineraryRead.model_validate(itinerary)
    broadcast_change(background_tasks, event_id, "created", [result])
    return result

@router.patch("/{event_id}/reorder", response_model=list[ItineraryRead], summary="Reorder items")
async def bulk_reorder_itineraries(
    event_id: uuid.UUID,
    payload: Annotated[list[ItineraryUpdateOrder], Field(max_length=500)],
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Send the items that moved, each with its new `sort_order`. If one of them isn't in this event,
    nothing is changed.

    Nobody is notified, because dragging a few items would flood everyone.
    """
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


@router.patch("/{event_id}/{itinerary_id}", response_model=ItineraryRead, summary="Edit an item")
async def update_itinerary(
    event_id: uuid.UUID,
    itinerary_id: uuid.UUID,
    payload: ItineraryUpdate,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(get_event_member),
    session: AsyncSession = Depends(get_session),
):
    """Anyone in the event can do this. Send only what changes. The others get a notification.

    To remove the coordinates, set both to `null`.
    """
    # with_for_update makes a second edit wait, so two edits can't add up to invalid times
    itinerary = await session.get(ItineraryItem, itinerary_id, with_for_update=True)
    if itinerary is None or itinerary.event_id != event_id:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    changes = payload.model_dump(exclude_unset=True)
    check_edit(Coordinates, itinerary, changes)
    check_edit(TimeRange, itinerary, changes)
    for field, value in changes.items():
        setattr(itinerary, field, value)
    itinerary.last_updated_by = member.user_id
    itinerary.last_updated_at = datetime.now(timezone.utc)
    session.add(itinerary)
    await notify_change(session, itinerary, member.user_id, f"updated {itinerary.title} in the itinerary")
    await session.commit()
    await session.refresh(itinerary)
    result = ItineraryRead.model_validate(itinerary)
    broadcast_change(background_tasks, event_id, "updated", [result])
    return result


@router.delete("/{event_id}/{itinerary_id}", response_model=ItineraryRead, summary="Delete an item")
async def delete_itinerary(
    event_id: uuid.UUID,
    itinerary_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    member: EventMember = Depends(require_organizer),
    session: AsyncSession = Depends(get_session),
):
    """Organizers only. Returns the deleted item."""
    itinerary = await session.get(ItineraryItem, itinerary_id)
    if itinerary is None or itinerary.event_id != event_id:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    result = ItineraryRead.model_validate(itinerary)
    await notify_change(session, itinerary, member.user_id, f"removed {itinerary.title} from the itinerary")
    await session.delete(itinerary)
    await session.commit()
    broadcast_change(background_tasks, event_id, "deleted", [result])
    return result