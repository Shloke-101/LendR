"""HTTP API behaviour: auth, validation, authorization, machines, eligibility."""

import pytest

PASSWORD = "Password123"


async def register(client, name="Alice Example", email="alice@example.com", password=PASSWORD, confirm=None):
    return await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": confirm if confirm is not None else password,
        },
    )


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_register_login_profile(client):
    r = await register(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["full_name"] == "Alice Example"
    assert body["user"]["borrow_unlocked"] is False

    login = await client.post("/api/v1/auth/login", json={"email": "ALICE@example.com", "password": PASSWORD})
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = (await client.get("/api/v1/users/me", headers=auth(token))).json()
    assert me["available_credits"] == 0
    assert me["lifetime_earned"] == 0
    assert me["unlock_threshold"] == 1000
    assert me["borrow_unlocked"] is False
    assert me["id"] and me["created_at"]


@pytest.mark.asyncio
async def test_registration_validation(client):
    r = await register(client, confirm="Different123")
    assert r.status_code == 422
    assert "Passwords do not match" in r.json()["detail"]

    r = await register(client, password="short1")
    assert r.status_code == 422

    r = await register(client, password="nodigitshere")
    assert r.status_code == 422

    r = await register(client, name=" ")
    assert r.status_code == 422

    assert (await register(client)).status_code == 201
    dup = await register(client)
    assert dup.status_code == 409


@pytest.mark.asyncio
async def test_bad_login_and_missing_token(client):
    await register(client)
    bad = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "nope"})
    assert bad.status_code == 401
    assert (await client.get("/api/v1/users/me")).status_code == 401
    assert (await client.get("/api/v1/users/me", headers=auth("garbage"))).status_code == 401


@pytest.mark.asyncio
async def test_profile_update_and_password_change(client):
    token = (await register(client)).json()["access_token"]
    r = await client.patch("/api/v1/users/me", json={"full_name": "Alice B"}, headers=auth(token))
    assert r.json()["full_name"] == "Alice B"

    wrong = await client.post(
        "/api/v1/users/me/password",
        json={"current_password": "wrong", "new_password": "NewPass123", "confirm_password": "NewPass123"},
        headers=auth(token),
    )
    assert wrong.status_code == 400
    ok = await client.post(
        "/api/v1/users/me/password",
        json={"current_password": PASSWORD, "new_password": "NewPass123", "confirm_password": "NewPass123"},
        headers=auth(token),
    )
    assert ok.status_code == 204
    login = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "NewPass123"})
    assert login.status_code == 200


@pytest.mark.asyncio
async def test_registered_machine_is_offline_until_a_worker_connects(client):
    token = (await register(client)).json()["access_token"]
    r = await client.post("/api/v1/machines", json={"name": "Desk PC"}, headers=auth(token))
    assert r.status_code == 201
    data = r.json()
    assert data["connect_key"].startswith(data["machine"]["id"] + ".")
    m = data["machine"]
    assert m["status"] == "offline"
    assert m["connected"] is False
    assert m["ever_connected"] is False

    # Reporting hardware over HTTP does NOT make it online; only the live socket does.
    connect = await client.post(
        "/api/v1/workers/connect",
        headers={"X-Worker-Key": data["connect_key"]},
        json={"operating_system": "Linux", "cpu_model": "Test CPU", "cpu_cores": 8,
              "total_ram": 16 * 1024**3, "available_ram": 8 * 1024**3},
    )
    assert connect.status_code == 200
    listed = (await client.get("/api/v1/machines", headers=auth(token))).json()
    assert listed[0]["status"] == "offline"
    assert listed[0]["cpu_cores"] == 8

    dup = await client.post("/api/v1/machines", json={"name": "Desk PC"}, headers=auth(token))
    assert dup.status_code == 409


@pytest.mark.asyncio
async def test_worker_key_is_required_and_rotatable(client):
    token = (await register(client)).json()["access_token"]
    data = (await client.post("/api/v1/machines", json={"name": "Laptop"}, headers=auth(token))).json()
    hw = {"operating_system": "Linux", "cpu_model": "x", "cpu_cores": 2, "total_ram": 1024, "available_ram": 512}

    bad = await client.post("/api/v1/workers/connect", headers={"X-Worker-Key": data["machine"]["id"] + ".wrong"}, json=hw)
    assert bad.status_code == 401
    missing = await client.post("/api/v1/workers/connect", json=hw)
    assert missing.status_code == 401

    rotated = (await client.post(f"/api/v1/machines/{data['machine']['id']}/key", headers=auth(token))).json()
    old = await client.post("/api/v1/workers/connect", headers={"X-Worker-Key": data["connect_key"]}, json=hw)
    assert old.status_code == 401
    new = await client.post("/api/v1/workers/connect", headers={"X-Worker-Key": rotated["connect_key"]}, json=hw)
    assert new.status_code == 200


@pytest.mark.asyncio
async def test_users_cannot_touch_other_users_machines(client):
    a = (await register(client)).json()["access_token"]
    b = (await register(client, name="Bob", email="bob@example.com")).json()["access_token"]
    machine = (await client.post("/api/v1/machines", json={"name": "A box"}, headers=auth(a))).json()["machine"]
    for method, path, body in (
        ("get", f"/api/v1/machines/{machine['id']}", None),
        ("post", f"/api/v1/machines/{machine['id']}/sharing", {"is_sharing": True}),
        ("post", f"/api/v1/machines/{machine['id']}/key", None),
        ("delete", f"/api/v1/machines/{machine['id']}", None),
    ):
        kwargs = {"headers": auth(b)}
        if body is not None:
            kwargs["json"] = body
        r = await getattr(client, method)(path, **kwargs)
        assert r.status_code == 404, (method, path, r.status_code)


@pytest.mark.asyncio
async def test_new_user_cannot_borrow_and_cannot_set_balance(client):
    token = (await register(client)).json()["access_token"]
    r = await client.post(
        "/api/v1/jobs",
        json={"workload_type": "parallel_sum_squares", "input_params": {"start": 1, "end": 1000, "chunks": 2}},
        headers=auth(token),
    )
    assert r.status_code == 403
    assert "1,000" in r.json()["detail"]
    # There is no endpoint that accepts a balance from the client.
    for path in ("/api/v1/credits/summary", "/api/v1/credits", "/api/v1/users/me/credits"):
        r = await client.post(path, json={"available": 999999}, headers=auth(token))
        assert r.status_code in (404, 405)
    summary = (await client.get("/api/v1/credits/summary", headers=auth(token))).json()
    assert summary["available"] == 0


@pytest.mark.asyncio
async def test_marketplace_and_network_empty_states(client):
    token = (await register(client)).json()["access_token"]
    assert (await client.get("/api/v1/marketplace/machines", headers=auth(token))).json() == []
    stats = (await client.get("/api/v1/network/stats", headers=auth(token))).json()
    assert stats["connected_machines"] == 0
    assert stats["recent_completed"] == []
    workloads = (await client.get("/api/v1/marketplace/workloads", headers=auth(token))).json()
    assert {"parallel_sum_squares", "cpu_benchmark", "batch_numerical", "video_transcode", "blender_render",
            "image_batch", "audio_transcribe", "ml_sweep", "ml_distributed"} <= {w["workload_type"] for w in workloads}
    maths = [w for w in workloads if w["category"] == "Benchmarks & maths"]
    assert all(w["default_cost"] == w["credits_per_task"] * w["default_params"]["chunks"] for w in maths)
    assert all(w["machines_available"] == 0 and w["fields"] for w in workloads)
    daily = (await client.get("/api/v1/credits/daily?days=7", headers=auth(token))).json()
    assert len(daily) == 7 and all(d["earned"] == 0 for d in daily)


@pytest.mark.asyncio
async def test_settings_roundtrip(client):
    token = (await register(client)).json()["access_token"]
    s = (await client.get("/api/v1/settings", headers=auth(token))).json()
    assert s["max_cpu_percent"] == 80
    r = await client.put(
        "/api/v1/settings",
        json={"max_cpu_percent": 60, "max_ram_percent": 70, "battery_restrictions": False},
        headers=auth(token),
    )
    assert r.status_code == 200 and r.json()["max_cpu_percent"] == 60
    bad = await client.put(
        "/api/v1/settings",
        json={"max_cpu_percent": 5, "max_ram_percent": 70, "battery_restrictions": False},
        headers=auth(token),
    )
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_login_brute_force_is_limited(client):
    await register(client)
    for _ in range(10):
        r = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "wrong"})
        assert r.status_code == 401
    blocked = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "wrong"})
    assert blocked.status_code == 429
    # The limit is per email: other accounts from the same address still work.
    await register(client, name="Bob", email="bob@example.com")
    ok = await client.post("/api/v1/auth/login", json={"email": "bob@example.com", "password": PASSWORD})
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_registration_is_limited_per_address(client):
    for i in range(10):
        assert (await register(client, email=f"user{i}@example.com")).status_code == 201
    assert (await register(client, email="one-too-many@example.com")).status_code == 429
