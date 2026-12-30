import psycopg2
import pytest


def test_exact_password(client):
    data = {"username": " user ", "nickname": " 昵称 ", "password": " pass-test-123 "}
    reg = client.post("auth/register", json=data)
    assert reg.status_code == 201 and reg.json()["nickname"] == "昵称"
    data.pop("nickname")
    assert client.post("auth/login", json=data).status_code == 200
    data["password"] = data["password"].strip()
    assert client.post("auth/login", json=data).status_code == 401


def test_db_scope(runtime_db, user, client):
    uid, a = user("alice")
    _, b = user("bob")

    def create(h):
        r = client.post("works/1/reviews", json={"body": "隔离验证"}, headers=h)
        assert r.status_code == 201
        return r.json()["id"]

    own, peer = create(a), create(b)
    with runtime_db as conn, conn.cursor() as c:
        c.execute("SELECT set_config('pr2.actor_id',%s,true)", (str(uid),))
        c.execute("SELECT count(*) FROM review WHERE source_key IS NOT NULL")
        assert c.fetchone() == (1200,)
        c.execute("UPDATE review SET body='已修改' RETURNING id")
        assert c.fetchall() == [(own,)]
        c.execute("DELETE FROM review WHERE id=%s OR source_key IS NOT NULL", (peer,))
        assert c.rowcount == 0
    with runtime_db as conn, conn.cursor() as c:
        c.execute("UPDATE review SET body='无身份写入'")
        assert c.rowcount == 0
    for query in [
        "UPDATE work SET title='x' WHERE false",
        "DELETE FROM tag WHERE false",
        "UPDATE account SET nickname='x' WHERE false",
    ]:
        with pytest.raises(
            psycopg2.errors.InsufficientPrivilege
        ), runtime_db as conn, conn.cursor() as c:
            c.execute(query)


def test_invalid_stored_hash(client, db):
    with db, db.cursor() as c:
        c.execute(
            "INSERT INTO account(username,nickname,password_hash) VALUES('damaged','a','invalid')"
        )
    response = client.post("auth/login", json={"username": "damaged", "password": "test-12345"})
    assert response.status_code == 401 and "invalid" not in response.text


def test_source_like_does_not_grant_edit(client, user):
    _, h = user("reader")
    row = client.get("works/1/reviews?origin=source").json()["items"][0]
    url = "reviews/" + str(row["id"])
    assert client.post(url + "/like", headers=h).status_code == 201
    assert client.patch(url, headers=h, json={"body": "他人不可改"}).status_code == 403
    assert client.delete(url + "/like", headers=h).status_code == 204


def test_catalog_counts_and_blank_filters(client, user):
    _, h = user("reader")
    for field in ("q", "tag", "credit"):
        assert client.get("works", params={field: "　 "}).status_code == 422
    r = client.post("works/1/reviews", headers=h, json={"body": " 新短评 "})
    assert r.status_code == 201 and r.json()["body"] == "新短评"
    for total in (13, 12):
        detail = client.get("works/1").json()
        card = client.get("works?limit=1").json()["items"][0]
        for row in (card, detail):
            assert (row["review_count"], row["total_reviews"]) == (12, total)
        assert client.get("works/1/reviews").json()["total"] == total
        if total == 13:
            assert client.delete(f"reviews/{r.json()['id']}", headers=h).status_code == 204


def test_unavailable_database(client):
    def unavailable():
        raise psycopg2.OperationalError("test-only hidden connection details")

    client.app.state.connect = unavailable
    r = client.get("health")
    assert r.status_code == 503 and "test-only" not in r.text


def test_read_only_snapshot(client, db):
    from backend.core import transaction
    from starlette.requests import Request

    req = Request({"type": "http", "app": client.app, "method": "GET", "query_string": b""})
    request_db = transaction(req)
    try:
        c = next(request_db)
        c.execute("SHOW transaction_read_only")
        assert c.fetchone()["transaction_read_only"] == "on"
        c.execute("SELECT count(*) AS n FROM account")
        assert c.fetchone()["n"] == 0
        with db, db.cursor() as writer:
            writer.execute(
                "INSERT INTO account(username,password_hash,nickname) VALUES('snapshot','fixture','a')"
            )
        c.execute("SELECT count(*) AS n FROM account")
        assert c.fetchone()["n"] == 0
    finally:
        request_db.close()
    assert client.get("users").json()["total"] == 1
