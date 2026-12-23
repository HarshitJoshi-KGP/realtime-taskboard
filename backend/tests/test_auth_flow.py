from tests.helpers import signup


async def test_register_then_login(client):
    acct = await signup(client, "alice")
    assert acct.token


async def test_login_is_case_insensitive_on_email(client):
    await signup(client, "bob")
    r = await client.post("/api/v1/auth/login", data={"username": "BOB@Example.COM", "password": "pass1234"})
    assert r.status_code == 200


async def test_register_normalises_email_so_case_variants_are_duplicates(client):
    await signup(client, "carol")
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "CAROL@example.com", "username": "carol2", "password": "pass1234"},
    )
    assert r.status_code == 400


async def test_duplicate_registration_rejected(client):
    await signup(client, "dave")
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "dave@example.com", "username": "dave", "password": "pass1234"},
    )
    assert r.status_code == 400


async def test_wrong_password_is_401(client):
    await signup(client, "erin")
    r = await client.post("/api/v1/auth/login", data={"username": "erin@example.com", "password": "nope"})
    assert r.status_code == 401


async def test_protected_routes_require_a_token(client):
    assert (await client.get("/api/v1/boards")).status_code == 401
    r = await client.get("/api/v1/boards", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401


async def test_email_and_username_taken_by_different_people(client):
    """Regression: two matching rows raised MultipleResultsFound, a 500."""
    await signup(client, "first")
    await signup(client, "second")
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "first@example.com", "username": "second", "password": "pass1234"},
    )
    assert r.status_code == 400
