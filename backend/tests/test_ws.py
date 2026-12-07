"""
End-to-end WebSocket tests through Starlette's TestClient: handshake, first-message
authentication, heartbeats, access re-checks and presence events.
"""
import fakeredis
import pytest
from sqlalchemy import create_engine, delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.database import Base
from app.core.security import create_access_token
from app.main import app
from app.models.board import Board, BoardMember, MemberRole
from app.models.user import User


@pytest.fixture
def world(tmp_path, monkeypatch):
    path = tmp_path / "ws.db"
    sync = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync)
    with Session(sync) as s:
        users = [User(email=f"u{i}@x.com", username=f"user{i}", hashed_password="x") for i in (1, 2, 3)]
        s.add_all(users)
        s.flush()
        board = Board(title="B", owner_id=users[0].id)
        s.add(board)
        s.flush()
        s.add_all([
            BoardMember(board_id=board.id, user_id=users[0].id, role=MemberRole.OWNER),
            BoardMember(board_id=board.id, user_id=users[1].id, role=MemberRole.MEMBER),
        ])  # user3 is NOT a member
        s.commit()
        ids = [u.id for u in users]
        board_id = board.id

    maker = async_sessionmaker(create_async_engine(f"sqlite+aiosqlite:///{path}"), expire_on_commit=False)
    monkeypatch.setattr("app.api.v1.ws.AsyncSessionLocal", maker)
    monkeypatch.setattr("app.api.v1.ws.AUTH_TIMEOUT_SECONDS", 0.5)
    # Redis client is created lazily inside the TestClient's event loop.
    monkeypatch.setattr(
        "app.services.redis_service.redis.from_url",
        lambda *a, **k: fakeredis.FakeAsyncRedis(decode_responses=True),
    )
    monkeypatch.setattr("app.services.redis_service._redis", None)

    def drop_membership(user_id):
        with Session(sync) as s:
            s.execute(delete(BoardMember).where(BoardMember.user_id == user_id))
            s.commit()

    class World:
        pass

    w = World()
    w.board_id, w.owner, w.member, w.outsider = board_id, ids[0], ids[1], ids[2]
    w.token = lambda uid: create_access_token(uid)
    w.drop_membership = drop_membership
    return w


@pytest.fixture
def client(world):
    with TestClient(app) as c:
        yield c


def url(w):
    return f"/api/v1/ws/boards/{w.board_id}"


def recv_until(ws, predicate, limit=12):
    for _ in range(limit):
        msg = ws.receive_json()
        if predicate(msg):
            return msg
    raise AssertionError("expected message never arrived")


def expect_rejected(ws):
    """The server must close with 1008; earlier in-flight events (e.g. our own join) may arrive first."""
    with pytest.raises(WebSocketDisconnect) as exc:
        for _ in range(10):
            ws.receive_json()
    assert exc.value.code == 1008


def test_valid_auth_gets_authenticated_then_presence_snapshot(client, world):
    with client.websocket_connect(url(world)) as ws:
        ws.send_json({"type": "auth", "token": world.token(world.owner)})
        recv_until(ws, lambda m: m["type"] == "authenticated")
        snap = recv_until(ws, lambda m: m["type"] == "presence")
        assert world.owner in snap["users"]


def test_ping_gets_pong(client, world):
    with client.websocket_connect(url(world)) as ws:
        ws.send_json({"type": "auth", "token": world.token(world.owner)})
        recv_until(ws, lambda m: m["type"] == "presence")
        ws.send_text("ping")
        recv_until(ws, lambda m: m["type"] == "pong")


def test_no_auth_message_times_out_and_is_closed(client, world):
    with client.websocket_connect(url(world)) as ws:
        expect_rejected(ws)


def test_token_in_query_string_is_no_longer_accepted(client, world):
    with client.websocket_connect(f"{url(world)}?token={world.token(world.owner)}") as ws:
        expect_rejected(ws)


@pytest.mark.parametrize("first_message", [
    {"type": "auth", "token": "garbage"},
    {"type": "hello"},
    {"type": "auth"},
    {"type": "auth", "token": 123},
])
def test_bad_first_messages_are_rejected(client, world, first_message):
    with client.websocket_connect(url(world)) as ws:
        ws.send_json(first_message)
        expect_rejected(ws)


def test_non_json_first_message_is_rejected(client, world):
    with client.websocket_connect(url(world)) as ws:
        ws.send_text("not json")
        expect_rejected(ws)


def test_non_member_is_rejected_even_with_a_valid_token(client, world):
    with client.websocket_connect(url(world)) as ws:
        ws.send_json({"type": "auth", "token": world.token(world.outsider)})
        expect_rejected(ws)


def test_member_removed_while_connected_is_dropped_on_next_heartbeat(client, world):
    with client.websocket_connect(url(world)) as ws:
        ws.send_json({"type": "auth", "token": world.token(world.member)})
        recv_until(ws, lambda m: m["type"] == "presence")
        world.drop_membership(world.member)
        ws.send_text("ping")
        expect_rejected(ws)


def test_other_users_see_join_and_leave(client, world):
    with client.websocket_connect(url(world)) as owner:
        owner.send_json({"type": "auth", "token": world.token(world.owner)})
        recv_until(owner, lambda m: m["type"] == "presence")

        with client.websocket_connect(url(world)) as member:
            member.send_json({"type": "auth", "token": world.token(world.member)})
            recv_until(member, lambda m: m["type"] == "presence")
            recv_until(owner, lambda m: m["type"] == "presence.join" and m["user_id"] == world.member)

        recv_until(owner, lambda m: m["type"] == "presence.leave" and m["user_id"] == world.member)
