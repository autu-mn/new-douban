from typing import Annotated, Literal
from pathlib import Path
from hashlib import sha256

from fastapi import APIRouter, HTTPException, Query, Response
from . import output as out
from .core import DB, Id, Kind, Keyword, Paging, Viewer, one, pattern

router = APIRouter(tags=["作品与统计"])

CARD = """work_id,kind,subject_id,title,credits,tags,release_year,release_month,release_day,
          publisher,isbn13,source_mode,source_score,source_votes,review_count,voters,mean_stars"""


def catalog_page(predicate):
    # Only static SQL fragments from works() belong here. Bind all request values.
    return f"""WITH matched AS MATERIALIZED (
                  SELECT s.id AS work_id FROM work s WHERE {predicate}
              ), picked AS MATERIALIZED (
                  SELECT work_id FROM matched ORDER BY work_id LIMIT %s OFFSET %s
              )
              SELECT (SELECT count(*) FROM matched) AS total,
                     ARRAY(SELECT row_to_json(card) FROM (
                         SELECT {CARD},ref.cover_url,ref.score AS reference_score,ref.votes AS reference_votes,
                         CASE WHEN ca.filename IS NOT NULL THEN '/api/v1/works/'||s.work_id||'/cover' END AS cover_path,
                         s.review_count + (
                             SELECT count(*) FROM review r WHERE r.work_id=s.work_id
                                 AND r.author_id IS NOT NULL
                         ) AS total_reviews
                         FROM picked JOIN sample_overview s USING(work_id)
                         LEFT JOIN (SELECT work_id,cover_url,score,votes FROM work_reference) ref USING(work_id)
                         LEFT JOIN cover_asset ca USING(work_id)
                         ORDER BY work_id
                     ) card) AS items"""


DETAIL = """SELECT w.id AS work_id,w.kind,w.subject_id,w.title,w.release_year,w.release_month,
            w.release_day,w.publisher,w.isbn13,w.source_score,w.source_votes,w.source_mode,
            w.source_url,w.observed_at,w.comments_observed_at,w.synopsis,
            coalesce(w.archive_metadata_url,w.source_url) AS details_source,
            coalesce(w.archive_comments_url,w.source_url||'comments/') AS comments_source,
            ARRAY(SELECT display_name FROM work_credit WHERE work_id=w.id ORDER BY position) AS credits,
            ARRAY(SELECT t.name FROM work_tag wt JOIN tag t ON t.id=wt.tag_id
                  WHERE wt.work_id=w.id ORDER BY t.name) AS tags,
            rs.voters,rs.mean_stars,rs.star1,rs.star2,rs.star3,rs.star4,rs.star5,
            CASE WHEN ca.filename IS NOT NULL THEN '/api/v1/works/'||w.id||'/cover' END AS cover_path,
            ref.cover_url,ref.score AS reference_score,ref.votes AS reference_votes,
            to_jsonb(ref)-'work_id' AS reference,
            counts.review_count,counts.unrated,counts.total_reviews
            FROM work w
            JOIN rating_stats rs ON rs.work_id=w.id
            CROSS JOIN LATERAL (
                SELECT count(*) AS total_reviews,count(source_key) AS review_count,
                       count(*) FILTER (WHERE source_key IS NOT NULL AND source_stars IS NULL) AS unrated
                FROM review WHERE work_id=w.id
            ) counts
            LEFT JOIN cover_asset ca ON ca.work_id=w.id
            LEFT JOIN reference_detail ref ON ref.work_id=w.id WHERE w.id=%s"""


@router.get("/works")
def works(
    c: DB,
    page: Paging,
    kind: Kind = None,
    q: Keyword = None,
    tag: Annotated[list[str] | None, Query(max_length=20)] = None,
    credit: Keyword = None,
    year: int = Query(None, ge=1, le=9999),
    isbn: str = Query(None, pattern="^[0-9]{13}$"),
) -> out.Page[out.Card]:
    if any(not value.strip() for value in [q, credit, *(tag or [])] if value is not None):
        raise HTTPException(422, "搜索条件不能只含空白")
    where, args = ["TRUE"], []
    for col, val in (("kind", kind), ("release_year", year), ("isbn13", isbn)):
        if val is not None:
            where.append(col + "=%s")
            args.append(val)
    if q:
        where.append("title ILIKE %s ESCAPE '!'")
        args.append(pattern(q))
    if credit:
        where.append(
            """(EXISTS (SELECT FROM work_credit wc WHERE wc.work_id=s.id
                       AND wc.display_name ILIKE %s ESCAPE '!')
                OR EXISTS (SELECT FROM detail_credit dc WHERE dc.work_id=s.id
                       AND dc.display_name ILIKE %s ESCAPE '!'))"""
        )
        args.extend([pattern(credit), pattern(credit)])
    if tag:
        names = sorted({v.strip() for v in tag})
        where.append(
            """s.id IN (SELECT wt.work_id FROM work_tag wt JOIN tag t ON t.id=wt.tag_id
                        WHERE t.name=ANY(%s) GROUP BY wt.work_id HAVING count(*)=%s)"""
        )
        args.extend([names, len(names)])
    row = one(c, catalog_page(" AND ".join(where)), (*args, page.limit, page.offset))
    return dict(row, limit=page.limit, offset=page.offset)


@router.get("/tags")
def tags(c: DB, page: Paging, kind: Kind = None) -> out.Page[out.Tag]:
    return page.fetch(
        c,
        """SELECT t.name,count(*) AS works FROM tag t
                     JOIN work_tag wt ON wt.tag_id=t.id JOIN work w ON w.id=wt.work_id
                     WHERE (%s::text IS NULL OR w.kind=%s) GROUP BY t.name""",
        "works DESC,name",
        (kind, kind),
    )


@router.get("/works/{work_id}")
def detail(work_id: Id, c: DB) -> out.Detail:
    return one(c, DETAIL, (work_id,))


ARTWORK = Path(__file__).resolve().parents[1] / "private/artwork"


@router.get("/works/{work_id}/cover", response_class=Response,
            responses={200: {"content": {t: {"schema": {"type":"string","format":"binary"}}
                       for t in ("image/jpeg","image/webp","image/png")}}})
def cover(work_id: Id, c: DB):
    row = one(c, "SELECT filename,content_sha256 FROM cover_asset WHERE work_id=%s", (work_id,))
    path = (ARTWORK / row["filename"]).resolve()
    if path.parent != ARTWORK.resolve() or not path.is_file():
        raise HTTPException(404, "本地图片缺失")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != row["content_sha256"]:
        raise HTTPException(503, "本地图片未通过一致性校验")
    mime = {".jpg":"image/jpeg",".webp":"image/webp",".png":"image/png"}[path.suffix]
    return Response(raw, media_type=mime,headers={"Cache-Control":"private, max-age=3600",
                    "X-Content-Type-Options":"nosniff"})


@router.get("/works/{work_id}/reviews",openapi_extra={"security":[{}]})
def reviews(
    work_id: Id,
    c: DB,
    page: Paging,
    uid: Viewer,
    origin: Literal["all", "source", "local"] = "all",
    sort: Literal["recent", "useful", "source_useful"] = "recent",
) -> out.Page[out.Review]:
    one(c, "SELECT id FROM work WHERE id=%s", (work_id,))
    condition = {
        "all": "TRUE",
        "local": "r.author_id IS NOT NULL",
        "source": "r.source_key IS NOT NULL",
    }[origin]
    if sort == "source_useful" and origin != "source":
        raise HTTPException(422, "豆瓣有用数仅用于来源短评")
    order = {"useful":"likes DESC,", "source_useful":"source_useful DESC NULLS LAST,", "recent":""}[sort]
    order += "published_at DESC NULLS LAST,source_published_at DESC NULLS LAST,id DESC"
    return page.fetch(
        c,
        """SELECT r.id,r.work_id,r.author_id,coalesce(a.nickname,sd.public_name) AS nickname,
        r.body,r.source_key,r.source_stars,vote.stars AS author_stars,sd.useful_count AS source_useful,
        sd.source_time AS source_published_at,sd.observed_at AS source_observed_at,
        CASE WHEN %s::bigint IS NOT NULL THEN EXISTS
             (SELECT FROM review_like mine WHERE mine.review_id=r.id AND mine.user_id=%s)
        END AS liked_by_me,
        CASE WHEN r.author_id IS NULL THEN 'source' ELSE 'local' END AS origin,
        CASE WHEN r.author_id IS NOT NULL THEN r.created_at END AS published_at,
        (SELECT count(*) FROM review_like rl WHERE rl.review_id=r.id) AS likes
        FROM review r LEFT JOIN account a ON r.author_id=a.id
        LEFT JOIN rating vote ON vote.user_id=r.author_id AND vote.work_id=r.work_id
        LEFT JOIN review_source_detail sd ON sd.work_id=r.work_id AND sd.source_key=r.source_key
        WHERE r.work_id=%s AND """
        + condition,
        order,
        (uid,uid,work_id),
    )


@router.get("/rankings")
def rankings(
    c: DB, page: Paging, kind: Kind = None, min_votes: int = Query(1, ge=1, le=10**9)
) -> out.Page[out.Ranking]:
    return page.fetch(
        c,
        """SELECT dense_rank() OVER(ORDER BY mean_stars DESC,voters DESC) AS rank,
        work_id,kind,title,mean_stars,voters,star1,star2,star3,star4,star5
        FROM rating_stats JOIN work ON work.id=work_id
        WHERE voters>=%s AND (%s::text IS NULL OR kind=%s)""",
        "rank,work_id",
        (min_votes, kind, kind),
    )


SIMILAR = """
WITH target AS (SELECT tag_id FROM work_tag WHERE work_id=%s),
overlap AS (
  SELECT w.id AS work_id,w.title,w.kind,array_agg(t.name ORDER BY t.name) AS shared_tags,
         count(*) AS common
  FROM target x JOIN work_tag wt USING(tag_id)
  JOIN tag t ON t.id=x.tag_id JOIN work w ON w.id=wt.work_id
  WHERE w.id<>%s AND w.kind=%s
  GROUP BY w.id
), scores AS (
  SELECT *,common::numeric / ((SELECT count(*) FROM target)
        + (SELECT count(*) FROM work_tag wt WHERE wt.work_id=o.work_id) - common) AS similarity
  FROM overlap o
)
SELECT *,dense_rank() OVER(ORDER BY similarity DESC) AS rank FROM scores
"""


@router.get("/works/{work_id}/similar")
def similar(work_id: Id, c: DB, page: Paging) -> out.Page[out.Similar]:
    kind = one(c, "SELECT kind FROM work WHERE id=%s", (work_id,))["kind"]
    return page.fetch(c, SIMILAR, "rank,work_id", (work_id, work_id, kind))
