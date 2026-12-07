from dataclasses import dataclass


@dataclass
class Account:
    id: int
    email: str
    token: str

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}


async def signup(client, name: str, password: str = "pass1234") -> Account:
    name = name if len(name) >= 3 else f"{name}_usr"
    email = f"{name}@example.com"
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": name, "password": password},
    )
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    return Account(id=body["user"]["id"], email=email, token=body["access_token"])


async def make_board(client, owner: Account, title: str = "Board"):
    """Create a board; returns (board_id, [list_ids])."""
    r = await client.post("/api/v1/boards", json={"title": title}, headers=owner.headers)
    assert r.status_code == 201, r.text
    board_id = r.json()["id"]
    r = await client.get(f"/api/v1/boards/{board_id}", headers=owner.headers)
    assert r.status_code == 200, r.text
    return board_id, [lst["id"] for lst in r.json()["lists"]]


async def make_card(client, owner: Account, board_id: int, list_id: int, title: str = "Card"):
    r = await client.post(
        f"/api/v1/boards/{board_id}/lists/{list_id}/cards", json={"title": title}, headers=owner.headers
    )
    assert r.status_code == 201, r.text
    return r.json()


async def add_member(client, owner: Account, board_id: int, who: Account, role: str):
    r = await client.post(
        f"/api/v1/boards/{board_id}/members",
        json={"user_id": who.id, "role": role},
        headers=owner.headers,
    )
    assert r.status_code == 201, r.text
    return r.json()
