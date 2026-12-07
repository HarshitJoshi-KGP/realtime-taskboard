"""
Optimistic concurrency. Each request gets its own DB connection (see conftest), so
the gather() tests exercise the real `UPDATE ... WHERE version = :v` guard. Run them
against Postgres (TEST_DATABASE_URL) to verify true row-level locking, as CI does.
"""
import asyncio

from tests.helpers import make_board, make_card, signup


async def _setup(client, name):
    owner = await signup(client, name)
    board_id, lists = await make_board(client, owner)
    card = await make_card(client, owner, board_id, lists[0])
    return owner, board_id, lists, card


async def test_stale_card_version_returns_409_with_current_state(client):
    owner, board_id, _, card = await _setup(client, "seq")
    url = f"/api/v1/boards/{board_id}/cards/{card['id']}"

    r1 = await client.patch(url, json={"title": "A", "version": card["version"]}, headers=owner.headers)
    assert r1.status_code == 200 and r1.json()["version"] == card["version"] + 1

    r2 = await client.patch(url, json={"title": "B", "version": card["version"]}, headers=owner.headers)
    assert r2.status_code == 409
    current = r2.json()["detail"]["current"]
    assert current["title"] == "A" and current["version"] == card["version"] + 1


async def test_concurrent_patches_exactly_one_wins(client):
    owner, board_id, _, card = await _setup(client, "race")
    url = f"/api/v1/boards/{board_id}/cards/{card['id']}"

    async def patch(title):
        return await client.patch(url, json={"title": title, "version": card["version"]}, headers=owner.headers)

    results = await asyncio.gather(*(patch(f"T{i}") for i in range(6)))
    statuses = sorted(r.status_code for r in results)
    assert statuses == [200] + [409] * 5, statuses

    final = (await client.get(f"/api/v1/boards/{board_id}", headers=owner.headers)).json()
    stored = final["lists"][0]["cards"][0]
    assert stored["version"] == card["version"] + 1
    assert stored["title"] == next(r.json()["title"] for r in results if r.status_code == 200)


async def test_concurrent_moves_exactly_one_wins(client):
    owner, board_id, lists, card = await _setup(client, "movers")
    url = f"/api/v1/boards/{board_id}/cards/{card['id']}/move"

    async def move(list_id):
        return await client.post(
            url, json={"list_id": list_id, "position": 1.0, "version": card["version"]}, headers=owner.headers
        )

    results = await asyncio.gather(move(lists[1]), move(lists[2]), move(lists[1]))
    assert sorted(r.status_code for r in results) == [200, 409, 409]


async def test_stale_list_version_returns_409(client):
    owner, board_id, lists, _ = await _setup(client, "listver")
    url = f"/api/v1/boards/{board_id}/lists/{lists[0]}"
    ok = await client.patch(url, json={"title": "X", "version": 1}, headers=owner.headers)
    assert ok.status_code == 200
    stale = await client.patch(url, json={"title": "Y", "version": 1}, headers=owner.headers)
    assert stale.status_code == 409
