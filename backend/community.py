from fastapi import APIRouter
from pydantic import Field

from . import output as out
from .core import DB, Id, Input, Kind, Paging, User, ensure_owner, one

router = APIRouter(tags=["书单、片单与社区"])


class Collection(Input):
    name: str = Field(min_length=1, max_length=100)
    kind: Kind
    description: str = Field(default="", max_length=1000)


class Item(Input):
    work_id: int = Field(strict=True, gt=0, le=2**63 - 1)
    note: str = Field(default="", max_length=500)


class Batch(Input):
    items: list[Item] = Field(min_length=1, max_length=50)


@router.post("/lists", status_code=201)
def create_list(data: Collection, c: DB, uid: User) -> out.Collection:
    return one(
        c,
        """INSERT INTO collection(owner_id,kind,name,description)
                 VALUES(%s,%s,%s,%s) RETURNING id,owner_id,kind,name,description,created_at""",
        (uid, data.kind, data.name, data.description),
    )


@router.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: Id, c: DB, uid: User):
    ensure_owner(c, "collection", list_id, uid)
    one(c, "DELETE FROM collection WHERE id=%s AND owner_id=%s RETURNING id", (list_id, uid))


@router.post("/lists/{list_id}/items", status_code=201)
def add_items(list_id: Id, data: Batch, c: DB, uid: User) -> out.Added:
    ensure_owner(c, "collection", list_id, uid)
    c.executemany(
        "INSERT INTO collection_item(collection_id,work_id,note) VALUES(%s,%s,%s)",
        [(list_id, i.work_id, i.note) for i in data.items],
    )
    return {"list_id": list_id, "added": len(data.items)}


@router.delete("/lists/{list_id}/items/{work_id}", status_code=204)
def remove_item(list_id: Id, work_id: Id, c: DB, uid: User):
    ensure_owner(c, "collection", list_id, uid)
    one(
        c,
        "DELETE FROM collection_item WHERE collection_id=%s AND work_id=%s RETURNING work_id",
        (list_id, work_id),
    )


@router.get("/lists/{list_id}")
def get_list(list_id: Id, c: DB, page: Paging) -> out.ListDetail:
    meta = one(
        c,
        """SELECT l.id,l.owner_id,a.nickname,l.kind,l.name,l.description,l.created_at
                    FROM collection l JOIN account a ON a.id=l.owner_id WHERE l.id=%s""",
        (list_id,),
    )
    items = page.fetch(
        c,
        """SELECT ci.work_id,w.title,w.release_year,ci.note,ci.added_at
                           FROM collection_item ci JOIN work w ON w.id=ci.work_id WHERE collection_id=%s""",
        "added_at DESC,work_id",
        (list_id,),
    )
    return dict(meta, **items)


def collections(c, page, owner):
    return page.fetch(
        c,
        """SELECT l.id,l.owner_id,l.kind,l.name,l.description,l.created_at,
                         count(ci.work_id) AS size FROM collection l
                         LEFT JOIN collection_item ci ON ci.collection_id=l.id
                         WHERE l.owner_id=%s GROUP BY l.id""",
        "created_at DESC,id DESC",
        (owner,),
    )


@router.get("/users/{user_id}/lists")
def public_lists(user_id: Id, c: DB, page: Paging) -> out.Page[out.CollectionEntry]:
    one(c, "SELECT id FROM account WHERE id=%s", (user_id,))
    return collections(c, page, user_id)


@router.get("/me/lists")
def mine(c: DB, page: Paging, uid: User) -> out.Page[out.CollectionEntry]:
    return collections(c, page, uid)


@router.post("/reviews/{review_id}/like", status_code=201)
def like(review_id: Id, c: DB, uid: User) -> out.Like:
    return one(
        c,
        "INSERT INTO review_like(review_id,user_id) VALUES (%s,%s) RETURNING review_id",
        (review_id, uid),
    )


@router.delete("/reviews/{review_id}/like", status_code=204)
def unlike(review_id: Id, c: DB, uid: User):
    one(
        c,
        "DELETE FROM review_like WHERE review_id=%s AND user_id=%s RETURNING review_id",
        (review_id, uid),
    )


@router.post("/users/{user_id}/follow", status_code=201)
def follow(user_id: Id, c: DB, uid: User) -> out.Follow:
    return one(
        c,
        "INSERT INTO follow(follower_id,followed_id) VALUES(%s,%s) RETURNING followed_id,created_at",
        (uid, user_id),
    )


@router.delete("/users/{user_id}/follow", status_code=204)
def unfollow(user_id: Id, c: DB, uid: User):
    one(
        c,
        "DELETE FROM follow WHERE follower_id=%s AND followed_id=%s RETURNING followed_id",
        (uid, user_id),
    )


@router.get("/me/following")
def following(c: DB, page: Paging, uid: User) -> out.Page[out.Contact]:
    return page.fetch(
        c,
        """SELECT a.id,a.username,a.nickname,f.created_at AS followed_at
                      FROM follow f JOIN account a ON a.id=f.followed_id WHERE f.follower_id=%s""",
        "followed_at DESC,id",
        (uid,),
    )


@router.get("/me/followers")
def followers(c: DB, page: Paging, uid: User) -> out.Page[out.Contact]:
    return page.fetch(
        c,
        """SELECT a.id,a.username,a.nickname,f.created_at AS followed_at
                      FROM follow f JOIN account a ON a.id=f.follower_id WHERE f.followed_id=%s""",
        "followed_at DESC,id",
        (uid,),
    )


@router.get("/me/feed")
def feed(c: DB, page: Paging, uid: User) -> out.Page[out.Activity]:
    return page.fetch(
        c,
        """SELECT e.actor_id,a.nickname,e.work_id,w.kind,w.title,e.event_type,e.event_at,
                           e.stars,e.review_id,e.body,vote.stars AS author_stars FROM followed_activity e
                           JOIN account a ON a.id=e.actor_id JOIN work w ON w.id=e.work_id
                           LEFT JOIN rating vote ON e.event_type='review' AND vote.user_id=e.actor_id
                                                AND vote.work_id=e.work_id
                           WHERE e.viewer_id=%s""",
        "event_at DESC,event_type,actor_id,work_id,review_id DESC",
        (uid,),
    )
