"""Boundary and provenance tests for the rated course batch."""
from copy import deepcopy
import json
import pytest
import psycopg2
from prepare import OUT,load_batch,validate_attribution
from migrate_v5 import verify_final


@pytest.mark.parametrize("issue",["duplicate","sid","future","no_timezone","marker","bool","body"])
def test_attribution_guard(issue):
    w=load_batch()[0]
    meta=json.loads((OUT/"attribution"/(w["kind"]+"-"+w["id"]+".json")).read_text("utf8"))
    validate_attribution(w,meta)
    entry=meta["items"][0]
    if issue=="duplicate":
        meta["items"].append(deepcopy(entry))
    elif issue=="sid":
        meta["subject_id"]="0"
    elif issue=="future":
        entry["published"]="2099-01-01T12:00:00+08:00"
    elif issue=="no_timezone":
        meta["observed"]="2026-12-30T12:00:00"
    elif issue=="marker":
        entry["nickname"]="[已注销]"
    elif issue=="bool":
        entry["useful"]=True
    else:
        entry["body_sha256"]="0"*64
    with pytest.raises(ValueError):
        validate_attribution(w,meta)


def test_final_batch_does_not_count_site_reviews(db,client,user):
    rows=load_batch()
    _,h=user("audit_reader")
    assert client.post("works/3/reviews",headers=h,json={"body":"独立测试"}).status_code==201
    with db,db.cursor() as c:
        verify_final(c,rows)
        c.execute("SAVEPOINT missing")
        c.execute("UPDATE review SET source_stars=NULL WHERE source_key IS NOT NULL AND work_id=3")
        with pytest.raises(psycopg2.errors.CheckViolation):
            verify_final(c,rows)
        c.execute("ROLLBACK TO missing")
        verify_final(c,rows)


def test_missing_strict_batch_marker(tmp_path,monkeypatch):
    import prepare
    for name in ["works.json","quality.json"]:
        (tmp_path/name).write_bytes((OUT/name).read_bytes())
    p=tmp_path/"quality.json"
    audit=json.loads(p.read_text("utf8"))
    del audit["selection"]
    p.write_text(json.dumps(audit),"utf8")
    monkeypatch.setattr(prepare,"OUT",tmp_path)
    with pytest.raises(ValueError,match="rated-named"):
        load_batch()
