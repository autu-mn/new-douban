"""Response allowlists for the API and the downloadable OpenAPI contract."""

from datetime import date as Date, datetime
from typing import Generic, Literal, TypeVar
from pydantic import BaseModel, Field

from .core import Kind

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Error(BaseModel):
    detail: str
    fields: list[list[str | int]] | None = None


class Health(BaseModel):
    ready: bool


class Public(BaseModel):
    id: int
    username: str
    nickname: str


class Registered(Public):
    created_at: datetime


class Profile(Registered):
    marks: int
    ratings: int
    reviews: int
    lists: int


class Token(BaseModel):
    user_id: int
    access_token: str
    token_type: Literal["bearer"]
    expires_at: datetime


class Work(BaseModel):
    work_id: int
    title: str
    kind: Kind


class Stats(BaseModel):
    voters: int
    mean_stars: float | None
    star1: int
    star2: int
    star3: int
    star4: int
    star5: int


class Card(Work):
    cover_path: str | None = Field(default=None, description="本地图片接口路径，无已核验图片时为空")
    cover_url: str | None = None
    reference_score: float | None = None
    reference_votes: int | None = None
    subject_id: str
    credits: list[str]
    tags: list[str]
    release_year: int
    release_month: int | None
    release_day: int | None
    publisher: str | None
    isbn13: str | None
    source_score: float
    source_votes: int | None
    source_mode: Literal["public_page", "archive"] | None
    review_count: int = Field(description="来源短评条数，不含本站用户短评")
    total_reviews: int = Field(description="全部可见短评条数，包含来源和本站用户短评")
    voters: int
    mean_stars: float | None


class Credit(BaseModel):
    role: str
    name: str
    position: int
    person_key: str | None


class Release(BaseModel):
    date: Date
    market: str | None


class Film(BaseModel):
    runtime_minutes: int
    versions: list[str]
    regions: list[str]
    languages: list[str]
    genres: list[str]
    aliases: list[str]
    imdb: str
    releases: list[Release]


class Book(BaseModel):
    pages: int
    binding: str
    price_cny: float
    price_raw: str | None
    original_title: str | None
    imprint: str | None
    series: str | None
    biography: str | None
    contents: str | None
    pages_source: str | None
    price_source: str | None


class Reference(BaseModel):
    cover_url: str
    data_url: str
    retrieved_at: datetime
    score: float
    votes: int
    pct: list[float] = Field(min_length=5, max_length=5, description="来源百分比，依次五星至一星")
    source_comments: int | None
    people: list[Credit]
    film: Film | None
    book: Book | None


class Detail(Card, Stats):
    reference: Reference | None = None
    synopsis: str
    source_url: str
    details_source: str
    comments_source: str
    observed_at: datetime
    comments_observed_at: datetime | None
    unrated: int


class Ranking(Work, Stats):
    rank: int


class Similar(Work):
    shared_tags: list[str]
    common: int
    similarity: float
    rank: int


class Tag(BaseModel):
    name: str
    works: int


class ReviewRating(BaseModel):
    author_stars: int | None = Field(
        ge=1, le=5, description="站内短评作者对本作品的当前星级。未打分、来源短评和非短评事件为空"
    )


class Review(ReviewRating):
    id: int
    work_id: int
    author_id: int | None
    nickname: str | None
    body: str
    source_key: str | None
    source_stars: int | None
    origin: Literal["local", "source"]
    published_at: datetime | None
    likes: int
    source_useful: int | None
    source_published_at: datetime | None
    source_observed_at: datetime | None
    liked_by_me: bool | None


class Mark(BaseModel):
    state: str
    work_id: int
    updated_at: datetime


class MarkEntry(Mark, Work):
    pass


class Vote(BaseModel):
    work_id: int
    stars: int
    created_at: datetime


class VoteUpdate(BaseModel):
    work_id: int
    stars: int
    updated_at: datetime


class VoteEntry(VoteUpdate, Work):
    pass


class Posted(BaseModel):
    id: int
    work_id: int
    author_id: int
    body: str
    created_at: datetime


class Edited(BaseModel):
    id: int
    body: str
    updated_at: datetime


class MyReview(Edited, Work, ReviewRating):
    likes: int
    created_at: datetime


class Collection(BaseModel):
    id: int
    owner_id: int
    name: str
    description: str
    kind: Kind
    created_at: datetime


class CollectionEntry(Collection):
    size: int


class Item(BaseModel):
    work_id: int
    title: str
    release_year: int
    note: str
    added_at: datetime


class ListDetail(Collection, Page[Item]):
    nickname: str


class Added(BaseModel):
    list_id: int
    added: int


class Like(BaseModel):
    review_id: int


class Follow(BaseModel):
    followed_id: int
    created_at: datetime


class Contact(Public):
    followed_at: datetime


class Activity(Work, ReviewRating):
    actor_id: int
    nickname: str
    event_type: Literal["rating", "review"]
    event_at: datetime
    stars: int | None
    review_id: int | None
    body: str | None
