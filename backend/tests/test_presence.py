"""Presence + pub/sub fan-out, using fakeredis so no Redis server is needed."""
import asyncio

import fakeredis
import pytest
import pytest_asyncio

from app.services import redis_service as rs
from app.websockets.manager import ConnectionManager


class FakeWS:
    def __init__(self):
        self.sent: list[dict] = []
        self.closed_with: int | None = None

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000):
        self.closed_with = code

    def events(self, type_):
        return [m for m in self.sent if m.get("type") == type_]


async def eventually(predicate, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("condition not met in time")


@pytest_asyncio.fixture
async def redis():
    fake = fakeredis.FakeAsyncRedis(decode_responses=True)
    rs._redis = fake
    yield fake
    await fake.flushall()
    await fake.aclose()
    rs._redis = None


@pytest_asyncio.fixture
async def managers(redis):
    """Three independent managers == three server instances sharing one Redis."""
    ms = [ConnectionManager() for _ in range(3)]
    yield ms
    for m in ms:
        await m.shutdown()


async def test_connection_counter(redis):
    assert await rs.add_connection(1, 7) == 1
    assert await rs.add_connection(1, 7) == 2
    assert await rs.get_presence(1) == [7]
    assert await rs.remove_connection(1, 7) == 1
    assert await rs.get_presence(1) == [7]
    assert await rs.remove_connection(1, 7) == 0
    assert await rs.get_presence(1) == []


async def test_removing_more_than_added_never_goes_negative(redis):
    assert await rs.remove_connection(1, 7) == 0
    assert await rs.add_connection(1, 7) == 1


async def test_presence_expires_without_heartbeats(redis):
    await rs.add_connection(1, 7)
    await redis.expire("board:1:conn:7", 1)
    await asyncio.sleep(1.2)
    assert await rs.get_presence(1) == []


async def test_heartbeat_keeps_user_alive_and_recreates_expired_counter(redis):
    await rs.add_connection(1, 7)
    await redis.expire("board:1:conn:7", 1)
    await rs.refresh_presence(1, 7)
    assert await redis.ttl("board:1:conn:7") > 1
    await redis.delete("board:1:conn:7")
    await rs.refresh_presence(1, 7)
    assert await rs.get_presence(1) == [7]


async def test_presence_is_scoped_per_board(redis):
    await rs.add_connection(1, 7)
    await rs.add_connection(2, 8)
    assert await rs.get_presence(1) == [7] and await rs.get_presence(2) == [8]


async def test_two_tabs_on_one_instance_leave_only_when_last_closes(managers):
    a, _, _ = managers
    watcher, tab1, tab2 = FakeWS(), FakeWS(), FakeWS()
    await a.connect(1, watcher, user_id=1)
    await a.connect(1, tab1, user_id=7)
    await a.connect(1, tab2, user_id=7)
    await eventually(lambda: len(watcher.events("presence.join")) >= 2)  # user 1 and user 7, once each

    await a.disconnect(1, tab1)
    await asyncio.sleep(0.2)
    assert not [e for e in watcher.events("presence.leave") if e["user_id"] == 7]

    await a.disconnect(1, tab2)
    await eventually(lambda: [e for e in watcher.events("presence.leave") if e["user_id"] == 7])
    assert len([e for e in watcher.events("presence.join") if e["user_id"] == 7]) == 1


async def test_user_on_two_instances_leaves_only_when_last_socket_anywhere_closes(managers):
    """The cross-instance case the old per-process refcount got wrong."""
    a, b, c = managers
    watcher, on_a, on_b = FakeWS(), FakeWS(), FakeWS()
    await c.connect(1, watcher, user_id=1)
    await a.connect(1, on_a, user_id=7)
    await b.connect(1, on_b, user_id=7)

    await a.disconnect(1, on_a)
    await asyncio.sleep(0.3)
    assert not [e for e in watcher.events("presence.leave") if e["user_id"] == 7]
    assert 7 in await rs.get_presence(1)

    await b.disconnect(1, on_b)
    await eventually(lambda: [e for e in watcher.events("presence.leave") if e["user_id"] == 7])
    assert 7 not in await rs.get_presence(1)


async def test_events_fan_out_to_sockets_on_every_instance(managers):
    a, b, _ = managers
    ws_a, ws_b = FakeWS(), FakeWS()
    await a.connect(5, ws_a, user_id=1)
    await b.connect(5, ws_b, user_id=2)
    await rs.publish_event(5, {"type": "card.created", "data": {"id": 99}})
    await eventually(lambda: ws_a.events("card.created") and ws_b.events("card.created"))


async def test_events_do_not_leak_across_boards(managers):
    a, _, _ = managers
    mine, other = FakeWS(), FakeWS()
    await a.connect(1, mine, user_id=1)
    await a.connect(2, other, user_id=2)
    await rs.publish_event(1, {"type": "card.created", "data": {}})
    await eventually(lambda: mine.events("card.created"))
    assert not other.events("card.created")


async def test_member_removed_event_closes_that_users_sockets(managers):
    a, b, _ = managers
    victim_a, victim_b, bystander = FakeWS(), FakeWS(), FakeWS()
    await a.connect(1, victim_a, user_id=7)
    await b.connect(1, victim_b, user_id=7)
    await a.connect(1, bystander, user_id=8)
    await rs.publish_event(1, {"type": "member.removed", "board_id": 1, "user_id": 7})
    await eventually(lambda: victim_a.closed_with == 1008 and victim_b.closed_with == 1008)
    assert bystander.closed_with is None


async def test_dead_socket_is_cleaned_up_and_presence_released(managers):
    a, _, _ = managers
    watcher, dying = FakeWS(), FakeWS()
    await a.connect(1, watcher, user_id=1)
    await a.connect(1, dying, user_id=7)

    async def boom(_):
        raise RuntimeError("socket closed")

    dying.send_json = boom
    await rs.publish_event(1, {"type": "card.created", "data": {}})
    await eventually(lambda: [e for e in watcher.events("presence.leave") if e["user_id"] == 7])
    assert 7 not in await rs.get_presence(1)


async def test_disconnect_is_idempotent(managers):
    a, _, _ = managers
    ws = FakeWS()
    await a.connect(1, ws, user_id=7)
    await a.disconnect(1, ws)
    await a.disconnect(1, ws)  # must not decrement twice
    assert await rs.add_connection(1, 7) == 1
