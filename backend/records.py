from typing import Literal
from fastapi import APIRouter
from pydantic import Field
from . import output as out
from .core import DB, Id, Input, Paging, Text, User, ensure_owner, one

router = APIRouter(tags=["个人记录与互动"])


class Mark(Input):
    state: Literal["wish", "doing", "done"]


class Rating(Input):
    stars: int = Field(strict=True, ge=1, le=5)


class Review(Input):
    body: Text


@router.put("/works/{work_id}/mark")
def mark(work_id: Id, data: Mark, c: DB, uid: User) -> out.Mark:
    return one(
        c,
        """INSERT INTO shelf_mark(user_id,work_id,state) VALUES(%s,%s,%s)
                ON CONFLICT(user_id,work_id) DO UPDATE SET state=excluded.state
                RETURNING work_id,state,updated_at""",
        (uid, work_id, data.state),
    )


@router.delete("/works/{work_id}/mark", status_code=204)
def unmark(work_id: Id, c: DB, uid: User):
    one(
        c,
        "DELETE FROM shelf_mark WHERE user_id=%s AND work_id=%s RETURNING work_id",
        (uid, work_id),
    )


@router.post("/works/{work_id}/rating", status_code=201)
def rate(work_id: Id, data: Rating, c: DB, uid: User) -> out.Vote:
    return one(
        c,
        """INSERT INTO rating(user_id,work_id,stars) VALUES(%s,%s,%s)
                 RETURNING work_id,stars,created_at""",
        (uid, work_id, data.stars),
    )


@router.patch("/works/{work_id}/rating")
def change_rating(work_id: Id, data: Rating, c: DB, uid: User) -> out.VoteUpdate:
    return one(
        c,
        """UPDATE rating SET stars=%s WHERE user_id=%s AND work_id=%s
                 RETURNING work_id,stars,updated_at""",
        (data.stars, uid, work_id),
    )


@router.delete("/works/{work_id}/rating", status_code=204)
def remove_rating(work_id: Id, c: DB, uid: User):
    one(c, "DELETE FROM rating WHERE user_id=%s AND work_id=%s RETURNING work_id", (uid, work_id))


@router.post("/works/{work_id}/reviews", status_code=201)
def post_review(work_id: Id, data: Review, c: DB, uid: User) -> out.Posted:
    return one(
        c,
        """INSERT INTO review(author_id,work_id,body) VALUES (%s,%s,%s)
                 RETURNING id,work_id,author_id,body,created_at""",
        (uid, work_id, data.body),
    )


@router.patch("/reviews/{review_id}")
def edit_review(review_id: Id, data: Review, c: DB, uid: User) -> out.Edited:
    ensure_owner(c, "review", review_id, uid)
    return one(
        c,
        """UPDATE review SET body=%s WHERE id=%s AND author_id=%s
                    RETURNING id,body,updated_at""",
        (data.body, review_id, uid),
    )


@router.delete("/reviews/{review_id}", status_code=204)
def remove_review(review_id: Id, c: DB, uid: User):
    ensure_owner(c, "review", review_id, uid)
    one(c, "DELETE FROM review WHERE id=%s AND author_id=%s RETURNING id", (review_id, uid))


@router.get("/me/marks")
def marks(c: DB, page: Paging, uid: User) -> out.Page[out.MarkEntry]:
    return page.fetch(
        c,
        """SELECT work_id,kind,title,state,updated_at FROM shelf_mark
                      JOIN work ON work.id=work_id WHERE user_id=%s""",
        "updated_at DESC,work_id",
        (uid,),
    )


@router.get("/me/ratings")
def ratings(c: DB, page: Paging, uid: User) -> out.Page[out.VoteEntry]:
    return page.fetch(
        c,
        """SELECT work_id,kind,title,stars,updated_at FROM rating
                      JOIN work ON work.id=work_id WHERE user_id=%s""",
        "updated_at DESC,work_id",
        (uid,),
    )


@router.get("/me/reviews")
def my_reviews(c: DB, page: Paging, uid: User) -> out.Page[out.MyReview]:
    return page.fetch(
        c,
        """SELECT r.id,r.work_id,w.title,w.kind,r.body,rs.likes,r.created_at,r.updated_at,
                      vote.stars AS author_stars
                      FROM review r JOIN work w ON w.id=r.work_id JOIN review_stats rs ON rs.review_id=r.id
                      LEFT JOIN rating vote ON vote.user_id=r.author_id AND vote.work_id=r.work_id
                      WHERE r.author_id=%s""",
        "updated_at DESC,id DESC",
        (uid,),
    )
