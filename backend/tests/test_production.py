"""What the hosted app adds: private demos, limits, serving the frontend, host-style database addresses."""
from datetime import datetime, timedelta, timezone

import fakeredis.aioredis
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import settings, to_asyncpg_url
from app.core.spa import serve_frontend
from app.models import Activity, Board, BoardMember, Card, List, User
from app.services import rate_limit
from app.services.demo import delete_old_demos

API = "/api/v1"


@pytest.fixture(autouse=True)
def redis(monkeypatch):
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def get():
        return r

    monkeypatch.setattr(rate_limit, "get_redis", get)
    return r


@pytest.fixture
def demo_on(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)


def auth(session):
    return {"Authorization": f"Bearer {session['access_token']}"}


async def test_demo_is_off_unless_switched_on(client):
    assert (await client.get(f"{API}/demo")).json() == {"enabled": False}
    assert (await client.post(f"{API}/demo")).status_code == 404


async def test_demo_gives_two_people_on_one_private_board(client, demo_on):
    a = (await client.post(f"{API}/demo")).json()
    b = (await client.post(f"{API}/demo")).json()
    assert a["board_id"] != b["board_id"]
    for person in (a["you"], a["partner"]):
        board = (await client.get(f"{API}/boards/{a['board_id']}", headers=auth(person))).json()
        assert [x["title"] for x in board["lists"]] == ["To Do", "In Progress", "Done"]
        assert (await client.get(f"{API}/boards/{b['board_id']}", headers=auth(person))).status_code == 403
    card = board["lists"][0]["cards"][0]
    moved = await client.post(
        f"{API}/boards/{a['board_id']}/cards/{card['id']}/move",
        json={"list_id": board["lists"][1]["id"], "position": 9, "version": card["version"]},
        headers=auth(a["partner"]),
    )
    assert moved.status_code == 200


async def test_old_demos_are_deleted_and_everything_else_stays(client, demo_on, session_maker):
    await client.post(f"{API}/auth/register", json={"email": "real@x.com", "username": "real", "password": "secret1"})
    me = (await client.post(f"{API}/auth/login", data={"username": "real@x.com", "password": "secret1"})).json()
    mine = (await client.post(f"{API}/boards", json={"title": "Mine"}, headers=auth(me))).json()["id"]
    demo = (await client.post(f"{API}/demo")).json()
    ben = demo["partner"]["user"]
    # A demo person who was let into a real board must not block the clean-up, or damage that board.
    await client.post(f"{API}/boards/{mine}/members", json={"email": ben["email"], "role": "member"}, headers=auth(me))
    lists = (await client.get(f"{API}/boards/{mine}", headers=auth(me))).json()["lists"]
    r = await client.post(
        f"{API}/boards/{mine}/lists/{lists[0]['id']}/cards",
        json={"title": "Keep me", "assignee_id": ben["id"]}, headers=auth(demo["partner"]),
    )
    assert r.status_code == 201

    async with session_maker() as db:
        now = datetime.now(timezone.utc)
        await delete_old_demos(db, now + timedelta(hours=23))
        assert (await db.execute(select(func.count(User.id)))).scalar() == 3
        await delete_old_demos(db, now + timedelta(hours=25))
        await db.commit()
        assert (await db.execute(select(User.username))).scalars().all() == ["real"]
        assert (await db.execute(select(Board.id))).scalars().all() == [mine]
        assert (await db.execute(select(func.count(List.id)))).scalar() == 3
        assert (await db.execute(select(func.count(BoardMember.id)))).scalar() == 1
        assert (await db.execute(select(Card.title, Card.assignee_id))).all() == [("Keep me", None)]
        assert (await db.execute(select(func.count(Activity.id)))).scalar() == 2


async def test_demo_names_cannot_be_registered(client):
    r = await client.post(
        f"{API}/auth/register", json={"email": "me@guest.example.com", "username": "sneaky", "password": "secret1"}
    )
    assert r.status_code == 400


async def test_demo_and_sign_up_limits(client, demo_on):
    codes = [(await client.post(f"{API}/demo")).status_code for _ in range(11)]
    assert codes == [201] * 10 + [429]
    codes = [
        (await client.post(f"{API}/auth/register", json={"email": f"u{i}@x.com", "username": f"user{i}", "password": "secret1"})).status_code
        for i in range(21)
    ]
    assert codes == [201] * 20 + [429]


async def test_ten_wrong_passwords_lock_the_account_for_a_while(client, redis):
    await client.post(f"{API}/auth/register", json={"email": "a@x.com", "username": "anna", "password": "secret1"})

    async def login(pw):
        return (await client.post(f"{API}/auth/login", data={"username": "A@x.com", "password": pw})).status_code

    assert [await login("wrong") for _ in range(9)] == [401] * 9
    assert await login("secret1") == 200  # a correct one starts the count again
    assert [await login("wrong") for _ in range(10)] == [401] * 10
    assert await login("secret1") == 429
    await redis.flushall()
    assert await login("secret1") == 200


async def test_limits_do_not_take_the_app_down_with_redis(client, monkeypatch):
    from redis.exceptions import ConnectionError

    async def down():
        raise ConnectionError("no redis")

    monkeypatch.setattr(rate_limit, "get_redis", down)
    r = await client.post(f"{API}/auth/register", json={"email": "a@x.com", "username": "anna", "password": "secret1"})
    assert r.status_code == 201


async def test_one_process_serves_the_pages_and_the_api(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<h1>app</h1>")
    (tmp_path / "assets" / "main-1a2b.js").write_text("run()")
    (tmp_path.parent / "secret.txt").write_text("secret")
    app = FastAPI()
    assert serve_frontend(app, tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        for path in ("/", "/login", "/boards/5", "/%2e%2e/secret.txt", "/assets-old"):
            r = await c.get(path)
            assert (r.status_code, r.text, r.headers["cache-control"]) == (200, "<h1>app</h1>", "no-cache")
        assert "immutable" in (await c.get("/assets/main-1a2b.js")).headers["cache-control"]
        assert (await c.get("/assets/gone.js")).status_code == 404
        assert (await c.get("/assets/%2e%2e/%2e%2e/secret.txt")).status_code == 404
        assert (await c.get("/api/v1/nothing")).status_code == 404
    assert not serve_frontend(FastAPI(), tmp_path / "missing")


@pytest.mark.parametrize("given,expected", [
    ("postgresql://u:p%40ss@ep-cool-1-pooler.ap-southeast-1.aws.neon.tech/db?sslmode=require&channel_binding=require",
     "postgresql+asyncpg://u:p%40ss@ep-cool-1.ap-southeast-1.aws.neon.tech/db?ssl=require"),
    ("postgres://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
    ("postgresql+asyncpg://u:p@host/db", "postgresql+asyncpg://u:p@host/db"),
    ("sqlite+aiosqlite:///x.db", "sqlite+aiosqlite:///x.db"),
])
def test_database_address_from_a_host_works_as_pasted(given, expected):
    assert to_asyncpg_url(given) == expected
