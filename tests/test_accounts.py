def test_import_and_health(client, db):
    assert client.get("health").json() == {"ready": True}
    with db, db.cursor() as c:
        c.execute("SELECT count(*),sum(review_count),sum(voters) FROM sample_overview")
        assert c.fetchone() == (100, 1200, 0)


def test_login_logout(client, user, db):
    uid, h = user("alice")
    data = {"username": "alice", "password": "pass-test-123"}
    assert client.get("me").status_code == 401
    assert client.post("auth/register", json=dict(data, nickname="Alice")).status_code == 409
    assert client.post("auth/login", json=dict(data, password="wrong-password")).status_code == 401
    assert client.get("users?q=alice").json()["items"] == [
        dict(id=uid, username="alice", nickname="用户alice")
    ]
    me = client.get("me", headers=h).json()
    assert me["id"] == uid and "password_hash" not in me
    second = client.post("auth/login", json=data).json()["access_token"]
    assert client.post("auth/logout", headers=h).status_code == 204
    assert client.get("me", headers=h).status_code == 401
    h = {"Authorization": "Bearer " + second}
    assert client.get("me", headers=h).status_code == 200
    with db, db.cursor() as c:
        c.execute(
            "SELECT password_hash,octet_length(token_digest) FROM account JOIN auth_session ON user_id=id"
        )
        ph, size = c.fetchone()
        assert ph.startswith("$argon2id") and size == 32
        c.execute(
            "UPDATE auth_session SET created_at=now()-interval '2 days',expires_at=now()-interval '1 day'"
        )
    assert client.get("me", headers=h).status_code == 401


def test_invalid_registration(client):
    r = client.post("auth/register", json=dict(username=" ", nickname="x", password="secret"))
    assert r.status_code == 422 and "secret" not in r.text
