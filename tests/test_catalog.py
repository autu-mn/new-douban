def test_search(client):
    items = client.get("works?q=活着").json()["items"]
    assert {r["subject_id"] for r in items} == {"1292365", "4913064"}
    book = client.get(
        "works", params={"credit": "余华", "kind": "book", "year": 2012, "q": "活着"}
    ).json()["items"][0]
    assert client.get("works?isbn=" + book["isbn13"]).json()["items"] == [book]
    assert client.get("works", params={"q": "%"}).json()["total"] == 0
    assert client.get("works?offset=100").json()["total"] == 100
    assert client.get("works?limit=101").status_code == 422
    assert client.get("tags").json()["total"] == 32
    assert client.get("works/99999").status_code == 404


def test_intersection_and_detail(client):
    records = client.get("works?tag=剧情&tag=家庭&tag=剧情").json()["items"]
    assert records and all(set(["剧情", "家庭"]) <= set(r["tags"]) for r in records)
    wid = next(r["work_id"] for r in records if r["subject_id"] == "1292365")
    w = client.get(f"works/{wid}").json()
    assert w["voters"] == 0 and w["mean_stars"] is None and w["total_reviews"] == 12
    assert w["credits"] == ["张艺谋"] and w["source_mode"] == "public_page"
    r = client.get(f"works/{wid}/reviews?offset=10").json()
    assert len(r["items"]) == 2 and r["total"] == 12
    assert all(x["published_at"] is None and x["body"] for x in r["items"])
    assert client.get("rankings").json()["total"] == 0


def test_similarity_against_sets(client):
    all_rows = client.get("works?limit=100").json()["items"]
    first = all_rows[0]
    tags = set(first["tags"])
    expected = {}
    for r in all_rows[1:]:
        common = tags.intersection(r["tags"])
        if common and first["kind"] == r["kind"]:
            expected[r["work_id"]] = (common, len(common) / len(tags.union(r["tags"])))
    items = client.get(f"works/{first['work_id']}/similar?limit=100").json()["items"]
    assert expected
    assert [r["work_id"] for r in items] == sorted(expected, key=lambda i: (-expected[i][1], i))
    for r in items:
        assert (set(r["shared_tags"]), r["similarity"]) == expected[r["work_id"]]
