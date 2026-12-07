"""Role matrix: every mutating endpoint against every role."""
import pytest

from tests.helpers import add_member, make_board, make_card, signup

ROLES = ["owner", "admin", "member", "viewer"]

# action -> roles allowed to perform it
ALLOWED = {
    "read_board": {"owner", "admin", "member", "viewer"},
    "update_board": {"owner", "admin"},
    "create_list": {"owner", "admin", "member"},
    "update_list": {"owner", "admin", "member"},
    "create_card": {"owner", "admin", "member"},
    "update_card": {"owner", "admin", "member"},
    "move_card": {"owner", "admin", "member"},
    "delete_card": {"owner", "admin", "member"},
    "delete_list": {"owner", "admin"},
    "add_member": {"owner", "admin"},
}


async def _world(client):
    owner = await signup(client, "owner")
    board_id, lists = await make_board(client, owner)
    people = {"owner": owner}
    for role in ("admin", "member", "viewer"):
        people[role] = await signup(client, role)
        await add_member(client, owner, board_id, people[role], role)
    return board_id, lists, people


async def _perform(client, action, who, board_id, lists, owner):
    h, base = who.headers, f"/api/v1/boards/{board_id}"
    if action == "read_board":
        return await client.get(base, headers=h)
    if action == "update_board":
        return await client.patch(base, json={"title": "renamed"}, headers=h)
    if action == "create_list":
        return await client.post(f"{base}/lists", json={"title": "L"}, headers=h)
    if action == "update_list":
        r = await client.post(f"{base}/lists", json={"title": "fresh"}, headers=owner.headers)  # fresh version each attempt
        return await client.patch(f"{base}/lists/{r.json()['id']}", json={"title": "L2", "version": 1}, headers=h)
    if action == "create_card":
        return await client.post(f"{base}/lists/{lists[0]}/cards", json={"title": "C"}, headers=h)
    if action in ("update_card", "move_card", "delete_card"):
        card = await make_card(client, owner, board_id, lists[0])  # fresh card per attempt
        if action == "update_card":
            return await client.patch(f"{base}/cards/{card['id']}", json={"title": "z", "version": card["version"]}, headers=h)
        if action == "move_card":
            return await client.post(
                f"{base}/cards/{card['id']}/move",
                json={"list_id": lists[1], "position": 1.0, "version": card["version"]},
                headers=h,
            )
        return await client.delete(f"{base}/cards/{card['id']}", headers=h)
    if action == "delete_list":
        r = await client.post(f"{base}/lists", json={"title": "temp"}, headers=owner.headers)
        return await client.delete(f"{base}/lists/{r.json()['id']}", headers=h)
    if action == "add_member":
        stranger = await signup(client, f"stranger{who.id}")
        return await client.post(f"{base}/members", json={"user_id": stranger.id, "role": "viewer"}, headers=h)
    raise AssertionError(action)


@pytest.mark.parametrize("action", sorted(ALLOWED))
async def test_role_matrix(client, action):
    board_id, lists, people = await _world(client)
    for role in ROLES:
        r = await _perform(client, action, people[role], board_id, lists, people["owner"])
        if role in ALLOWED[action]:
            assert r.status_code < 300, f"{role} should be allowed to {action}: {r.status_code} {r.text}"
        else:
            assert r.status_code == 403, f"{role} must NOT {action}: {r.status_code} {r.text}"


async def test_non_member_cannot_read_or_write(client):
    owner = await signup(client, "boss")
    board_id, lists = await make_board(client, owner)
    outsider = await signup(client, "outsider")
    assert (await client.get(f"/api/v1/boards/{board_id}", headers=outsider.headers)).status_code == 403
    r = await client.post(
        f"/api/v1/boards/{board_id}/lists/{lists[0]}/cards", json={"title": "x"}, headers=outsider.headers
    )
    assert r.status_code == 403
