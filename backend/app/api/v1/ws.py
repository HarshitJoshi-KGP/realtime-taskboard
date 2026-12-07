"""
WebSocket endpoint.

Authentication happens with the *first message* ({"type": "auth", "token": ...})
instead of a `?token=` query parameter, so the JWT never ends up in URLs, proxy
access logs or browser history.
"""
import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.security import decode_token
from app.models.board import BoardMember
from app.models.user import User
from app.services.redis_service import refresh_presence
from app.websockets.manager import manager

logger = logging.getLogger("taskboard.ws")
router = APIRouter(tags=["websocket"])

AUTH_TIMEOUT_SECONDS = 5


async def _reject(websocket: WebSocket) -> None:
    try:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    except Exception:
        pass


async def _is_member(board_id: int, user_id: int) -> bool:
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None or not user.is_active:
            return False
        member = (
            await db.execute(
                select(BoardMember.id).where(
                    BoardMember.board_id == board_id, BoardMember.user_id == user_id
                )
            )
        ).first()
        return member is not None


async def _authenticate(websocket: WebSocket, board_id: int) -> int | None:
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), AUTH_TIMEOUT_SECONDS)
        msg = json.loads(raw)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError):
        await _reject(websocket)
        return None

    token = msg.get("token") if isinstance(msg, dict) and msg.get("type") == "auth" else None
    subject = decode_token(token) if isinstance(token, str) else None
    try:
        user_id = int(subject) if subject is not None else None
    except ValueError:
        user_id = None

    if user_id is None or not await _is_member(board_id, user_id):
        await _reject(websocket)
        return None
    return user_id


@router.websocket("/ws/boards/{board_id}")
async def board_websocket(websocket: WebSocket, board_id: int):
    await websocket.accept()
    user_id = await _authenticate(websocket, board_id)
    if user_id is None:
        return

    try:
        await manager.connect(board_id, websocket, user_id)  # count the socket first...
        await websocket.send_json({"type": "authenticated"})  # ...then acknowledge it
        await manager.send_presence(board_id, websocket)
    except Exception:
        logger.exception("websocket setup failed board=%s user=%s", board_id, user_id)
        await manager.disconnect(board_id, websocket)
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                # Re-check access on every heartbeat so removed members are
                # dropped even when they are connected to another instance.
                if not await _is_member(board_id, user_id):
                    await _reject(websocket)
                    break
                await refresh_presence(board_id, user_id)
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("websocket error board=%s user=%s", board_id, user_id)
    finally:
        await manager.disconnect(board_id, websocket)
