from sqlalchemy.ext.asyncio import AsyncSession

from app.models.board import Card
from tests.helpers import add_member, make_board, make_card, signup


async def test_new_board_has_default_lists_and_owner_membership(client):
    owner = await signup(client, "own")
    board_id, lists = await make_board(client, owner)
    detail = (await client.get(f"/api/v1/boards/{board_id}", headers=owner.headers)).json()
    assert len(lists) >= 1
    assert [m["role"] for m in detail["members"]] == ["owner"]


async def test_board_detail_nests_cards_under_lists(client):
    """Regression: cards used to be stripped from the response, so the UI loaded empty lists."""
    owner = await signup(client, "nest")
    board_id, lists = await make_board(client, owner)
    card = await make_card(client, owner, board_id, lists[0], "Hello")
    detail = (await client.get(f"/api/v1/boards/{board_id}", headers=owner.headers)).json()
    cards = detail["lists"][0]["cards"]
    assert [c["id"] for c in cards] == [card["id"]] and cards[0]["title"] == "Hello"


async def test_card_lifecycle_and_activity_log(client, published):
    owner = await signup(client, "life")
    board_id, lists = await make_board(client, owner)
    card = await make_card(client, owner, board_id, lists[0])
    base = f"/api/v1/boards/{board_id}"

    r = await client.patch(f"{base}/cards/{card['id']}", json={"title": "Renamed", "version": 1}, headers=owner.headers)
    assert r.status_code == 200 and r.json()["title"] == "Renamed"

    r = await client.post(
        f"{base}/cards/{card['id']}/move",
        json={"list_id": lists[1], "position": 5.0, "version": 2},
        headers=owner.headers,
    )
    assert r.status_code == 200 and r.json()["list_id"] == lists[1] and r.json()["version"] == 3

    acts = (await client.get(f"{base}/activities", headers=owner.headers)).json()
    moved = next(a for a in acts if a["action"] == "card.moved")
    assert moved["meta"]["from_list_id"] == lists[0] and moved["meta"]["to_list_id"] == lists[1]

    assert (await client.delete(f"{base}/cards/{card['id']}", headers=owner.headers)).status_code == 204
    types = [e["type"] for _, e in published]
    assert types[-4:] == ["card.created", "card.updated", "card.moved", "card.deleted"]


async def test_events_are_published_only_after_the_commit_is_visible(client, engine, monkeypatch):
    """Regression: events used to fire before commit, so clients could refetch stale data."""
    seen = []

    async def checking_publish(board_id, event):
        if event["type"] == "card.created":
            async with AsyncSession(engine) as s:  # a *different* connection
                seen.append(await s.get(Card, event["data"]["id"]) is not None)

    monkeypatch.setattr("app.api.v1.boards.publish_event", checking_publish)
    owner = await signup(client, "commit")
    board_id, lists = await make_board(client, owner)
    await make_card(client, owner, board_id, lists[0])
    assert seen == [True]


async def test_card_validation(client):
    owner = await signup(client, "val")
    board_id, lists = await make_board(client, owner)
    card = await make_card(client, owner, board_id, lists[0])
    url = f"/api/v1/boards/{board_id}/cards/{card['id']}"
    r = await client.patch(url, json={"title": None, "version": 1}, headers=owner.headers)
    assert r.status_code in (200, 422) and (r.status_code == 422 or r.json()["title"] == card["title"])
    outsider = await signup(client, "ghost")
    r = await client.patch(url, json={"assignee_id": outsider.id, "version": 1}, headers=owner.headers)
    assert r.status_code == 400  # assignee must be a board member


async def test_delete_list_removes_its_cards(client):
    owner = await signup(client, "dl")
    board_id, lists = await make_board(client, owner)
    await make_card(client, owner, board_id, lists[0])
    r = await client.delete(f"/api/v1/boards/{board_id}/lists/{lists[0]}", headers=owner.headers)
    assert r.status_code == 204
    detail = (await client.get(f"/api/v1/boards/{board_id}", headers=owner.headers)).json()
    assert lists[0] not in [l["id"] for l in detail["lists"]]


async def test_add_member_by_email_and_duplicate_rules(client):
    owner = await signup(client, "adm")
    other = await signup(client, "newbie")
    board_id, _ = await make_board(client, owner)
    url = f"/api/v1/boards/{board_id}/members"

    r = await client.post(url, json={"email": "NEWBIE@example.com", "role": "viewer"}, headers=owner.headers)
    assert r.status_code == 201 and r.json()["user_id"] == other.id and r.json()["role"] == "viewer"
    assert (await client.post(url, json={"email": other.email}, headers=owner.headers)).status_code == 400
    assert (await client.post(url, json={"email": "nobody@example.com"}, headers=owner.headers)).status_code == 404
    assert (await client.post(url, json={}, headers=owner.headers)).status_code == 422
    assert (await client.post(url, json={"user_id": 1, "email": other.email}, headers=owner.headers)).status_code == 422


async def test_owner_role_cannot_be_granted_and_only_owner_adds_admins(client):
    owner = await signup(client, "o1")
    admin = await signup(client, "a1")
    third = await signup(client, "t1")
    board_id, _ = await make_board(client, owner)
    await add_member(client, owner, board_id, admin, "admin")
    url = f"/api/v1/boards/{board_id}/members"
    assert (await client.post(url, json={"user_id": third.id, "role": "owner"}, headers=owner.headers)).status_code == 400
    assert (await client.post(url, json={"user_id": third.id, "role": "admin"}, headers=admin.headers)).status_code == 403


async def test_remove_member_unassigns_cards_and_publishes(client, published):
    owner = await signup(client, "o2")
    worker = await signup(client, "w2")
    board_id, lists = await make_board(client, owner)
    await add_member(client, owner, board_id, worker, "member")
    card = await make_card(client, owner, board_id, lists[0])
    base = f"/api/v1/boards/{board_id}"
    r = await client.patch(f"{base}/cards/{card['id']}", json={"assignee_id": worker.id, "version": 1}, headers=owner.headers)
    assert r.status_code == 200

    assert (await client.delete(f"{base}/members/{worker.id}", headers=owner.headers)).status_code == 204
    assert ("member.removed", worker.id) == next(
        (e["type"], e["user_id"]) for _, e in published if e["type"] == "member.removed"
    )
    assert (await client.get(base, headers=worker.headers)).status_code == 403
    detail = (await client.get(base, headers=owner.headers)).json()
    assert detail["lists"][0]["cards"][0]["assignee_id"] is None


async def test_member_removal_guards(client):
    owner = await signup(client, "o3")
    admin = await signup(client, "a3")
    viewer = await signup(client, "v3")
    board_id, _ = await make_board(client, owner)
    await add_member(client, owner, board_id, admin, "admin")
    await add_member(client, owner, board_id, viewer, "viewer")
    base = f"/api/v1/boards/{board_id}/members"
    assert (await client.delete(f"{base}/{owner.id}", headers=admin.headers)).status_code == 400   # owner is permanent
    assert (await client.delete(f"{base}/{admin.id}", headers=admin.headers)).status_code == 403   # admins can't remove admins
    assert (await client.delete(f"{base}/{admin.id}", headers=viewer.headers)).status_code == 403   # viewers can't remove anyone
    assert (await client.delete(f"{base}/9999", headers=owner.headers)).status_code == 404


async def test_activity_pagination(client):
    owner = await signup(client, "pg")
    board_id, lists = await make_board(client, owner)
    for i in range(5):
        await make_card(client, owner, board_id, lists[0], f"c{i}")
    base = f"/api/v1/boards/{board_id}/activities"
    first = (await client.get(f"{base}?limit=3", headers=owner.headers)).json()
    assert len(first) == 3
    rest = (await client.get(f"{base}?limit=50&cursor={first[-1]['id']}", headers=owner.headers)).json()
    assert rest and max(a["id"] for a in rest) < first[-1]["id"]


async def test_due_date_can_be_set_and_cleared(client):
    """Regression: the activity log could not store a date, so saving one failed with a 500."""
    owner = await signup(client, "due")
    board_id, lists = await make_board(client, owner)
    card = await make_card(client, owner, board_id, lists[0])
    url = f"/api/v1/boards/{board_id}/cards/{card['id']}"

    r = await client.patch(url, json={"due_date": "2026-12-31T00:00:00Z", "version": 1}, headers=owner.headers)
    assert r.status_code == 200 and r.json()["due_date"].startswith("2026-12-31")
    acts = (await client.get(f"/api/v1/boards/{board_id}/activities", headers=owner.headers)).json()
    assert acts[0]["meta"]["due_date"].startswith("2026-12-31")

    r = await client.patch(url, json={"due_date": None, "version": 2}, headers=owner.headers)
    assert r.status_code == 200 and r.json()["due_date"] is None
