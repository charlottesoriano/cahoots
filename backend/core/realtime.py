import asyncio
import uuid

from fastapi import WebSocket

# a client that can't take a message within this many seconds is treated as gone
SEND_TIMEOUT = 5


class ConnectionManager:
    """Knows which sockets are connected to which event, and who is behind each one.

    In-memory, so it only works with a single uvicorn worker. Running more than
    one worker needs Redis pub/sub to pass messages between them.
    """

    def __init__(self):
        # event_id -> {socket -> user}. user is {"id", "display_name", "avatar_url"}
        self.rooms: dict[uuid.UUID, dict[WebSocket, dict]] = {}

    async def connect(self, event_id: uuid.UUID, websocket: WebSocket, user: dict) -> None:
        self.rooms.setdefault(event_id, {})[websocket] = user
        await self.broadcast_presence(event_id)

    async def disconnect(self, event_id: uuid.UUID, websocket: WebSocket) -> None:
        if self._remove(event_id, websocket):
            await self.broadcast_presence(event_id)

    def viewers(self, event_id: uuid.UUID) -> list[dict]:
        # one entry per person, even if they are connected from two devices
        return list({user["id"]: user for user in self.rooms.get(event_id, {}).values()}.values())

    async def broadcast_presence(self, event_id: uuid.UUID) -> None:
        await self.broadcast(event_id, {"type": "presence", "users": self.viewers(event_id)})

    async def broadcast(self, event_id: uuid.UUID, message: dict) -> None:
        # list(...) makes a copy: sockets can join or leave while we are sending
        sockets = list(self.rooms.get(event_id, {}))
        # send to everyone at once, so one slow client doesn't delay the rest
        delivered = await asyncio.gather(*(self._send(ws, message) for ws in sockets))

        dead = [ws for ws, ok in zip(sockets, delivered) if not ok]
        removed = [ws for ws in dead if self._remove(event_id, ws)]
        if removed:
            # each round removes at least one socket, so this always ends
            await self.broadcast_presence(event_id)

    def _remove(self, event_id: uuid.UUID, websocket: WebSocket) -> bool:
        room = self.rooms.get(event_id)
        if room is None or room.pop(websocket, None) is None:
            return False
        if not room:
            del self.rooms[event_id]
        return True

    async def _send(self, websocket: WebSocket, message: dict) -> bool:
        try:
            await asyncio.wait_for(websocket.send_json(message), timeout=SEND_TIMEOUT)
            return True
        except Exception:
            # close it so the client notices and reconnects, instead of staying
            # connected without receiving anything
            try:
                await asyncio.wait_for(websocket.close(code=1011), timeout=SEND_TIMEOUT)
            except Exception:
                pass  # already closed
            return False


# one shared instance: the websocket route registers sockets, other routers broadcast
manager = ConnectionManager()
