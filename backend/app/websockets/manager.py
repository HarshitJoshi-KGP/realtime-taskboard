import asyncio
import json
import logging
from typing import Dict, Set, Tuple

from fastapi import WebSocket

from app.services.redis_service import (
    add_connection,
    get_presence,
    get_redis,
    publish_event,
    remove_connection,
)

logger = logging.getLogger("taskboard.ws")

WS_POLICY_VIOLATION = 1008


class ConnectionManager:
    """
    Tracks the WebSockets connected to *this* process and fans events out via
    Redis pub/sub so that every server instance can serve every board.

    Presence is counted in Redis (see redis_service), not in process memory, so a
    user connected through several tabs *or several instances* is announced as
    having left only when their very last socket closes.
    """

    def __init__(self) -> None:
        self.active: Dict[int, Set[WebSocket]] = {}          # board_id -> sockets
        self._meta: Dict[WebSocket, Tuple[int, int]] = {}    # socket -> (board_id, user_id)
        self._listener: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._subscribed = asyncio.Event()  # set once the listener's psubscribe is live

    # -- lifecycle ----------------------------------------------------------
    async def connect(self, board_id: int, websocket: WebSocket, user_id: int) -> None:
        """
        Register an already-accepted, already-authenticated socket.

        The caller must only tell the client it is "authenticated" AFTER this returns:
        the client treats that message as "the server has counted me", and may
        immediately close another tab. Acknowledging earlier lets that close's
        decrement overtake our increment and flicker the user offline.
        """
        await self._ensure_listener()
        total = await add_connection(board_id, user_id)
        self.active.setdefault(board_id, set()).add(websocket)
        self._meta[websocket] = (board_id, user_id)
        if total == 1:  # first socket for this user across all instances
            await publish_event(board_id, {"type": "presence.join", "user_id": user_id})

    async def send_presence(self, board_id: int, websocket: WebSocket) -> None:
        await websocket.send_json({"type": "presence", "users": await get_presence(board_id)})

    async def disconnect(self, board_id: int, websocket: WebSocket) -> None:
        """Idempotent: safe to call from several code paths for the same socket."""
        meta = self._meta.pop(websocket, None)
        if meta is None:
            return
        board_id, user_id = meta
        sockets = self.active.get(board_id)
        if sockets is not None:
            sockets.discard(websocket)
            if not sockets:
                del self.active[board_id]
        try:
            if await remove_connection(board_id, user_id) == 0:
                await publish_event(board_id, {"type": "presence.leave", "user_id": user_id})
        except Exception:  # presence is best-effort; never break teardown
            logger.exception("presence cleanup failed for board=%s user=%s", board_id, user_id)

    async def shutdown(self) -> None:
        if self._listener is not None:
            self._listener.cancel()
            try:
                await self._listener
            except (asyncio.CancelledError, Exception):
                pass
            self._listener = None
        # Fresh primitives so the manager can be restarted on a new event loop
        # (app reload, test clients) without "bound to a different loop" errors.
        self._lock = asyncio.Lock()
        self._subscribed = asyncio.Event()
        self.active.clear()
        self._meta.clear()

    # -- fan-out ------------------------------------------------------------
    async def broadcast_local(self, board_id: int, message: dict) -> None:
        for ws in list(self.active.get(board_id, ())):
            try:
                await ws.send_json(message)
            except Exception:
                await self.disconnect(board_id, ws)

    async def kick_user(self, board_id: int, user_id: int) -> None:
        """Close this instance's sockets for a user who lost access to the board."""
        for ws in list(self.active.get(board_id, ())):
            if self._meta.get(ws, (None, None))[1] == user_id:
                try:
                    await ws.close(code=WS_POLICY_VIOLATION)
                except Exception:
                    pass
                await self.disconnect(board_id, ws)

    # -- redis listener -----------------------------------------------------
    async def _ensure_listener(self) -> None:
        async with self._lock:
            if self._listener is None or self._listener.done():
                self._subscribed.clear()
                self._listener = asyncio.create_task(self._redis_listener())
        # Don't let the first connection publish its own join event before we are
        # subscribed, or this instance would silently miss it.
        try:
            await asyncio.wait_for(self._subscribed.wait(), timeout=5)
        except asyncio.TimeoutError:
            logger.warning("redis listener not ready after 5s; continuing")

    async def _redis_listener(self) -> None:
        while True:
            pubsub = None
            try:
                r = await get_redis()
                pubsub = r.pubsub()
                await pubsub.psubscribe("board:*")
                self._subscribed.set()
                async for msg in pubsub.listen():
                    if msg["type"] != "pmessage":
                        continue
                    try:
                        board_id = int(str(msg["channel"]).split(":")[1])
                        data = json.loads(msg["data"])
                    except (ValueError, IndexError, TypeError):
                        continue
                    await self.broadcast_local(board_id, data)
                    if data.get("type") == "member.removed":
                        await self.kick_user(board_id, int(data["user_id"]))
            except asyncio.CancelledError:
                if pubsub is not None:
                    try:
                        await pubsub.aclose()
                    except Exception:
                        pass
                raise
            except Exception as exc:
                self._subscribed.clear()
                logger.warning("redis listener error: %s — reconnecting in 2s", exc)
                if pubsub is not None:
                    try:
                        await pubsub.aclose()
                    except Exception:
                        pass
                await asyncio.sleep(2)


manager = ConnectionManager()
