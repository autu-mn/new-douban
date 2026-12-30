def test_api_contract(client):
    # The API fixture's base_url includes /api/v1/. OpenAPI lives at the server root.
    response = client.get("http://testserver/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    assert len([op for methods in spec["paths"].values() for op in methods.values()]) == 38
    for path, methods in spec["paths"].items():
        for verb, op in methods.items():
            ok = next(v for k, v in op["responses"].items() if k.startswith("2"))
            if path.endswith("/cover"):
                assert ok["content"]["image/jpeg"]["schema"]["format"]=="binary"
            elif "204" not in op["responses"]:
                assert ok["content"]["application/json"]["schema"]
            if verb != "get" and not path.endswith(("/register", "/login")):
                assert op["security"] == [{"HTTPBearer": []}]
    assert client.get("http://testserver/docs").status_code == 404


def test_nul_and_unknown_inputs(client, user):
    _, h = user("a")
    assert client.get("works?q=%00").status_code == 422
    assert (
        client.post("works/1/reviews", headers=h, json={"body": "bad\x00input"}).status_code == 422
    )
    assert client.get("works/9223372036854775808").status_code == 422
    assert client.get("works?kind=music").status_code == 422
    assert client.get("works/1/reviews?sort=bad").status_code == 422


def test_aggregation_trap(client, user, db):
    for name, score in [("one", 5), ("two", 3)]:
        _, h = user(name)
        assert client.post("works/1/rating", headers=h, json={"stars": score}).status_code == 201
    with db, db.cursor() as c:
        c.execute(
            """SELECT count(*) FROM rating JOIN work_tag USING(work_id)
                     JOIN review USING(work_id) WHERE work_id=1"""
        )
        assert c.fetchone() == (72,)
    item = client.get("works/1").json()
    assert (item["voters"], item["mean_stars"], item["total_reviews"]) == (2, 4, 12)


def test_rank_tie(client, user):
    _, h = user("one")
    for i in [3, 1, 2]:
        assert client.post(f"works/{i}/rating", headers=h, json={"stars": 5}).status_code == 201
    rows = client.get("rankings?kind=movie").json()["items"]
    assert [(x["work_id"], x["rank"]) for x in rows] == [(1, 1), (3, 1)]
    assert client.get("rankings?limit=1&offset=1").json()["items"][0]["work_id"] == 2
