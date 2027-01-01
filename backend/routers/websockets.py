import asyncio
import uuid
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from sqlmodel.ext.asyncio.session import AsyncSession
from core.realtime import manager
from core.security import verify_token
from database.database import engine
from models.users import User
from services.event_members import is_member

router = APIRouter(prefix="/ws", tags=["websockets"])

@router.websocket("/events/{event_id}")
async def websocket_endpoint(websocket: WebSocket, event_id: uuid.UUID):
    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive_json(), timeout=5)
    except TimeoutError: # auth timeout
        await websocket.close(code=1008, reason="Auth timeout")
        return
    except (ValueError, KeyError, RecursionError):  # not JSON, not text, or nested too deep
        await websocket.close(code=1008, reason="Invalid message")
        return
    except WebSocketDisconnect:
        return # client already left - nothing to disconnect

    # check the shape of the message
    if(
        not isinstance(message, dict) or
        message.get("type") != "auth" or
        not isinstance(message.get("token"), str)
    ):
        await websocket.close(code=1008, reason="Expected auth message")
        return


    # verify the token with clerk
    try:
        # in a thread, because it may have to fetch Clerk's keys. waiting for that here
        # would freeze the API for everyone
        claims = await run_in_threadpool(verify_token, message["token"])
    except Exception:
        await websocket.close(code=1008, reason="Invalid token")
        return


    # membership check
    async with AsyncSession(engine) as session: # manages something that has to be opened and then reliably closed (like a db session)
        user = await session.get(User, claims["sub"])
        allowed = user is not None and await is_member(event_id, user, session)
        # copy what presence needs while the session is still open
        viewer = {"id": user.id, "display_name": user.display_name, "avatar_url": user.avatar_url} if allowed else None
    if not allowed:
        await websocket.close(code=1008, reason="Not authorized")
        return

    # join the room, then keep the connection alive. clients only listen: changes
    # are made through the HTTP routes, so anything received here is ignored
    try:
        await manager.connect(event_id, websocket, viewer)
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass
    except WebSocketDisconnect:
        pass # client already left - nothing to close
    finally:
        # runs however the loop ends, so closed sockets don't linger in the room
        await manager.disconnect(event_id, websocket)
