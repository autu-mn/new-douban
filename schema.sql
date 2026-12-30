-- PR2 电影与图书 v5，2026-12-30。通过 scripts/import_batch.py 在全新数据库的 public 中一次执行。
-- 每个作品保留一份来源快照。导入过程不覆盖已存在的不同快照。
-- 先保留原始精度再校验。smallint 会在 CHECK 前把 3.5 转为 4。
CREATE DOMAIN star_value AS numeric
    CHECK (VALUE IN (1, 2, 3, 4, 5));

-- 不依赖数据库区域设置。覆盖常用 ASCII 空白、不换行空格和中文全角空格。
CREATE FUNCTION trim_edges(text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT AS $$
    SELECT btrim($1, E' \t\n\r\f\013\u00a0\u3000')
$$;

CREATE FUNCTION valid_isbn13(text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT AS $$
    SELECT CASE WHEN $1 ~ '^[0-9]{13}$' THEN
        (SELECT sum(substr($1, n, 1)::int * (CASE WHEN n%2 = 1 THEN 1 ELSE 3 END))
         FROM generate_series(1,13) AS t(n)) % 10 = 0
        ELSE false END
$$;

CREATE TABLE account (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK (username = trim_edges(username) AND username <> ''),
    password_hash text NOT NULL CHECK (trim_edges(password_hash) <> ''),
    nickname text NOT NULL CHECK (trim_edges(nickname) <> ''),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- BEGIN API V2
CREATE TABLE auth_session (
    token_digest bytea PRIMARY KEY CHECK (octet_length(token_digest)=32),
    user_id bigint NOT NULL REFERENCES account ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL CHECK (expires_at > created_at)
);
CREATE INDEX session_expiry_idx ON auth_session(expires_at);
CREATE INDEX session_user_idx ON auth_session(user_id);
-- END API V2

CREATE TABLE work (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('movie','book')),
    subject_id text NOT NULL CHECK (subject_id ~ '^[1-9][0-9]*$'),
    title text NOT NULL CHECK (trim_edges(title) <> ''),
    release_year smallint NOT NULL CHECK (release_year BETWEEN 1 AND 9999),
    release_month smallint CHECK (release_month BETWEEN 1 AND 12),
    release_day smallint,
    CONSTRAINT calendar_day CHECK (release_day IS NULL OR
        (release_month IS NOT NULL AND release_day BETWEEN 1 AND
         extract(day FROM (make_date(release_year,release_month,1)+interval '1 month - 1 day')))),
    publisher text CHECK (publisher IS NULL OR (kind='book' AND trim_edges(publisher)<>'')),
    isbn13 text CHECK (isbn13 IS NULL OR (kind = 'book' AND valid_isbn13(isbn13))),
    synopsis text NOT NULL CHECK (trim_edges(synopsis) <> ''),
    source_score numeric NOT NULL CHECK (source_score BETWEEN 0 AND 10 AND source_score = round(source_score, 1)),
    source_votes bigint CHECK (source_votes >= 0),
    source_url text GENERATED ALWAYS AS
        ('https://' || kind || '.douban.com/subject/' || subject_id || '/') STORED NOT NULL,
    observed_at timestamptz NOT NULL,
    source_mode text CHECK (source_mode IN ('public_page','archive')),
    comments_observed_at timestamptz,
    archive_metadata_url text,
    archive_comments_url text,
    CONSTRAINT source_consistency CHECK (
        (source_mode IS NULL AND comments_observed_at IS NULL AND archive_metadata_url IS NULL AND archive_comments_url IS NULL)
        OR (source_mode IS NOT NULL AND comments_observed_at IS NOT NULL AND
             ((source_mode='public_page' AND archive_metadata_url IS NULL AND archive_comments_url IS NULL)
              OR (source_mode='archive' AND archive_metadata_url IS NOT NULL AND archive_comments_url IS NOT NULL
                  AND archive_metadata_url ~ '^https://[^[:space:]]+$' AND archive_comments_url ~ '^https://[^[:space:]]+$')))),
    UNIQUE (kind, subject_id)
);

COMMENT ON COLUMN work.observed_at IS '本地读取作品来源的时间，历史归档的原始抓取时间未知';
COMMENT ON COLUMN work.source_mode IS 'public_page 直接读取公开页，archive 读取归档，空值只供未导入来源样本的条目';
COMMENT ON COLUMN work.source_score IS '豆瓣十分制来源快照，独立于本地用户的一至五星评分';
-- 保留署名顺序。图书按作者栏记录作者、编校等署名，电影对应导演。
CREATE TABLE work_credit (
    work_id bigint REFERENCES work ON DELETE CASCADE,
    position smallint CHECK (position > 0),
    display_name text NOT NULL CHECK (trim_edges(display_name) <> ''),
    PRIMARY KEY (work_id, position)
);

CREATE TABLE tag (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (name = trim_edges(name) AND name <> '')
);

CREATE TABLE work_tag (
    work_id bigint REFERENCES work ON DELETE CASCADE,
    tag_id bigint REFERENCES tag ON DELETE RESTRICT,
    origin text NOT NULL CHECK (origin IN ('genre','tag_page','curated')),
    PRIMARY KEY (work_id, tag_id)
);

CREATE TABLE shelf_mark (
    user_id bigint REFERENCES account,
    work_id bigint REFERENCES work,
    state text NOT NULL CHECK (state IN ('wish','doing','done')),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, work_id)
);

CREATE TABLE rating (
    user_id bigint REFERENCES account,
    work_id bigint REFERENCES work,
    stars star_value NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, work_id)
);

-- 外部短评只保留来源标识、许可范围内的文本和可选原始星级，绝不假冒站内作者。
CREATE TABLE review (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    work_id bigint NOT NULL REFERENCES work,
    author_id bigint REFERENCES account,
    source_key text CHECK (trim_edges(source_key) <> ''),
    source_stars star_value,
    body text NOT NULL CHECK (trim_edges(body) <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT review_origin CHECK ((author_id IS NOT NULL AND source_key IS NULL AND source_stars IS NULL)
        OR (author_id IS NULL AND source_key IS NOT NULL)),
    UNIQUE (work_id, source_key)
);

CREATE TABLE review_like (
    review_id bigint REFERENCES review ON DELETE CASCADE,
    user_id bigint REFERENCES account,
    PRIMARY KEY (review_id, user_id)
);

CREATE TABLE follow (
    follower_id bigint REFERENCES account,
    followed_id bigint REFERENCES account,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (follower_id, followed_id),
    CHECK (follower_id <> followed_id)
);

CREATE TABLE collection (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES account,
    kind text NOT NULL CHECK (kind IN ('movie','book')),
    name text NOT NULL CHECK (trim_edges(name) <> ''),
    description text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 清单类型由所属清单决定。条目不再保存依赖于部分主键的 kind。
CREATE TABLE collection_item (
    collection_id bigint REFERENCES collection ON DELETE CASCADE,
    work_id bigint REFERENCES work,
    note text NOT NULL DEFAULT '',
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (collection_id, work_id)
);

-- 把稳定身份和可编辑内容分开，更新父记录不能让已有边失效。
CREATE FUNCTION reject_identity_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable identity in %', TG_TABLE_NAME USING ERRCODE = '23514';
END $$;

CREATE TRIGGER work_identity BEFORE UPDATE ON work FOR EACH ROW
    WHEN ((OLD.id, OLD.kind, OLD.subject_id) IS DISTINCT FROM (NEW.id, NEW.kind, NEW.subject_id))
    EXECUTE FUNCTION reject_identity_change();
CREATE TRIGGER list_identity BEFORE UPDATE ON collection FOR EACH ROW
    WHEN ((OLD.id, OLD.owner_id, OLD.kind) IS DISTINCT FROM (NEW.id, NEW.owner_id, NEW.kind))
    EXECUTE FUNCTION reject_identity_change();
CREATE TRIGGER review_identity BEFORE UPDATE ON review FOR EACH ROW
    WHEN ((OLD.id, OLD.work_id, OLD.author_id, OLD.source_key) IS DISTINCT FROM
          (NEW.id, NEW.work_id, NEW.author_id, NEW.source_key))
    EXECUTE FUNCTION reject_identity_change();
CREATE TRIGGER rating_identity BEFORE UPDATE ON rating FOR EACH ROW
    WHEN ((OLD.user_id, OLD.work_id) IS DISTINCT FROM (NEW.user_id, NEW.work_id))
    EXECUTE FUNCTION reject_identity_change();

-- 父项类型固定。行锁覆盖检查到 FK 生效之间的父项删除，查不到时立即拒绝。
CREATE FUNCTION check_list_type() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    list_kind text;
    work_kind text;
BEGIN
    SELECT kind INTO list_kind FROM collection WHERE id = NEW.collection_id FOR KEY SHARE;
    SELECT kind INTO work_kind FROM work WHERE id = NEW.work_id FOR KEY SHARE;
    IF list_kind IS NULL OR work_kind IS NULL THEN
        RAISE EXCEPTION 'missing collection or work' USING ERRCODE = '23503';
    END IF;
    IF list_kind <> work_kind THEN
        RAISE EXCEPTION 'work and list kinds differ' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER list_type BEFORE INSERT OR UPDATE OF collection_id, work_id ON collection_item
    FOR EACH ROW EXECUTE FUNCTION check_list_type();

CREATE FUNCTION check_like_author() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    writer bigint;
BEGIN
    SELECT author_id INTO writer FROM review WHERE id = NEW.review_id FOR KEY SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'missing review' USING ERRCODE = '23503';
    END IF;
    IF writer = NEW.user_id THEN
        RAISE EXCEPTION 'self-like' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER like_author BEFORE INSERT OR UPDATE ON review_like
    FOR EACH ROW EXECUTE FUNCTION check_like_author();

CREATE FUNCTION touch_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME <> 'shelf_mark' THEN
        NEW.created_at := OLD.created_at;
    END IF;
    NEW.updated_at := statement_timestamp();
    RETURN NEW;
END $$;
CREATE TRIGGER mark_touch BEFORE UPDATE ON shelf_mark FOR EACH ROW EXECUTE FUNCTION touch_row();
CREATE TRIGGER rating_touch BEFORE UPDATE ON rating FOR EACH ROW EXECUTE FUNCTION touch_row();
CREATE TRIGGER review_touch BEFORE UPDATE ON review FOR EACH ROW EXECUTE FUNCTION touch_row();

CREATE INDEX work_title_idx ON work (title);
CREATE INDEX work_tag_reverse_idx ON work_tag (tag_id, work_id);
CREATE INDEX rating_by_work_idx ON rating (work_id, stars);
CREATE INDEX rating_feed_idx ON rating (user_id, created_at DESC, work_id DESC);
CREATE INDEX review_by_work_idx ON review (work_id, created_at DESC, id DESC);
CREATE INDEX review_feed_idx ON review (author_id, created_at DESC, id DESC)
    WHERE author_id IS NOT NULL;
CREATE INDEX follow_fans_idx ON follow (followed_id, follower_id);
CREATE INDEX collection_owner_idx ON collection (owner_id, created_at DESC);

CREATE VIEW rating_stats AS
SELECT w.id AS work_id, count(r.stars) AS voters, avg(r.stars) AS mean_stars,
       count(*) FILTER (WHERE r.stars = 1) AS star1,
       count(*) FILTER (WHERE r.stars = 2) AS star2,
       count(*) FILTER (WHERE r.stars = 3) AS star3,
       count(*) FILTER (WHERE r.stars = 4) AS star4,
       count(*) FILTER (WHERE r.stars = 5) AS star5
FROM work AS w LEFT JOIN rating AS r ON r.work_id = w.id
GROUP BY w.id;

-- 每项聚合先按作品独立计算，避免多人署名、多个标签和多条短评相互乘出重复行。
CREATE VIEW sample_overview AS
SELECT w.id AS work_id,w.kind,w.subject_id,w.title,w.release_year,w.release_month,w.release_day,
       w.publisher,w.isbn13,w.source_score,w.source_votes,w.source_mode,w.source_url,
       COALESCE(w.archive_metadata_url,w.source_url) AS details_source,
       COALESCE(w.archive_comments_url,w.source_url||'comments/') AS comments_source,
       w.observed_at,w.comments_observed_at,
       ARRAY(SELECT c.display_name FROM work_credit c WHERE c.work_id=w.id ORDER BY c.position) AS credits,
       ARRAY(SELECT t.name FROM work_tag wt JOIN tag t ON wt.tag_id=t.id
             WHERE wt.work_id=w.id ORDER BY t.name) AS tags,
       sample.review_count,sample.unrated,rs.voters,rs.mean_stars
FROM work w JOIN rating_stats rs ON rs.work_id=w.id
CROSS JOIN LATERAL (
    SELECT count(*) AS review_count,count(*) FILTER (WHERE source_stars IS NULL) AS unrated
    FROM review r WHERE r.work_id=w.id AND r.source_key IS NOT NULL
) sample;

CREATE VIEW review_stats AS
SELECT r.id AS review_id, count(l.user_id) AS likes
FROM review AS r LEFT JOIN review_like AS l ON l.review_id = r.id
GROUP BY r.id;

CREATE VIEW followed_activity AS
SELECT f.follower_id AS viewer_id, r.user_id AS actor_id, r.work_id,
       'rating'::text AS event_type, r.created_at AS event_at,
       r.stars, NULL::bigint AS review_id, NULL::text AS body
FROM follow AS f JOIN rating AS r ON r.user_id = f.followed_id
UNION ALL
SELECT f.follower_id, c.author_id, c.work_id, 'review'::text, c.created_at,
       NULL::numeric, c.id, c.body
FROM follow AS f JOIN review AS c ON c.author_id = f.followed_id;

-- 供导入事务在提交前核验整批作品。允许同一事务先插入父记录。
CREATE VIEW seed_gaps AS
SELECT w.id AS work_id, missing.field
FROM work w CROSS JOIN LATERAL (VALUES
  ('credit', NOT EXISTS (SELECT FROM work_credit c WHERE c.work_id=w.id)),
  ('tag', NOT EXISTS (SELECT FROM work_tag t WHERE t.work_id=w.id)),
  ('sample_review', NOT EXISTS (SELECT FROM review r WHERE r.work_id=w.id AND r.source_key IS NOT NULL))
) AS missing(field, absent)
WHERE missing.absent;

CREATE FUNCTION assert_seed_complete(batch bigint[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    problem record;
BEGIN
    IF coalesce(cardinality(batch),0) = 0 THEN
        RAISE EXCEPTION 'empty batch' USING ERRCODE = '23514';
    END IF;
    IF cardinality(batch) <> (SELECT count(DISTINCT k) FROM unnest(batch) u(k)) THEN
        RAISE EXCEPTION 'null or duplicate work ID in batch' USING ERRCODE = '23514';
    END IF;
    SELECT b.id, COALESCE(g.field, 'work') AS missing INTO problem
      FROM unnest(batch) AS b(id)
      LEFT JOIN work w ON w.id=b.id LEFT JOIN seed_gaps g ON g.work_id=b.id
      WHERE w.id IS NULL OR g.field IS NOT NULL ORDER BY b.id, g.field LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'incomplete seed %, missing %', problem.id, problem.missing
            USING ERRCODE = '23514';
    END IF;
END $$;

-- 数量仅作为本次 100 部种子数据的验收规则。不会限制本地用户发短评。
CREATE FUNCTION assert_course_batch(batch bigint[]) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM assert_seed_complete(batch);
    IF cardinality(batch)<>100 OR
       (SELECT count(*) FROM work WHERE id=ANY(batch) AND kind='movie')<>50 OR
       EXISTS (SELECT FROM sample_overview WHERE work_id=ANY(batch) AND
                (review_count NOT BETWEEN 10 AND 15 OR source_mode IS NULL OR source_votes IS NULL)) THEN
        RAISE EXCEPTION 'incorrect course sample sizes or missing provenance' USING ERRCODE='23514';
    END IF;
END $$;

-- BEGIN DETAIL V3
-- One reference per work in this batch. The v2 import and all local interactions stay independent.
ALTER TABLE work ADD CONSTRAINT work_id_kind UNIQUE(id,kind);
CREATE TABLE work_reference (
    work_id bigint PRIMARY KEY,
    kind text NOT NULL,
    cover_url text NOT NULL CHECK (cover_url ~ '^https://img[0-9]+\.doubanio\.com/view/[^?#]+$'),
    data_url text NOT NULL CHECK (data_url LIKE 'https://%'),
    retrieved_at timestamptz NOT NULL,
    score numeric NOT NULL CHECK(score BETWEEN 0 AND 10),
    votes bigint NOT NULL CHECK(votes>0),
    -- 5 -> 1, as displayed on the source page. Percentages, never inferred counts.
    pct numeric[] NOT NULL CHECK (array_ndims(pct)=1 AND cardinality(pct)=5
        AND array_lower(pct,1)=1 AND array_position(pct,NULL) IS NULL
        AND 0<=ALL(pct) AND 100>=ALL(pct)
        AND pct[1]+pct[2]+pct[3]+pct[4]+pct[5] BETWEEN 99.7 AND 100.3),
    source_comments integer CHECK(source_comments>=0),
    UNIQUE(work_id,kind),
    FOREIGN KEY(work_id,kind) REFERENCES work(id,kind) ON DELETE CASCADE
);
CREATE TABLE film_fact (
    work_id bigint PRIMARY KEY,
    kind text GENERATED ALWAYS AS ('movie'::text) STORED,
    imdb text NOT NULL UNIQUE CHECK(imdb ~ '^tt[0-9]{7,10}$'),
    runtime_minutes integer NOT NULL CHECK(runtime_minutes>0),
    versions text[] NOT NULL CHECK(cardinality(versions)>0),
    regions text[] NOT NULL CHECK(cardinality(regions)>0),
    languages text[] NOT NULL CHECK(cardinality(languages)>0),
    genres text[] NOT NULL CHECK(cardinality(genres)>0),
    aliases text[] NOT NULL,
    FOREIGN KEY(work_id,kind) REFERENCES work_reference(work_id,kind) ON DELETE CASCADE
);
CREATE TABLE film_release (
    work_id bigint REFERENCES film_fact ON DELETE CASCADE,
    position smallint CHECK(position>0),
    released_on date NOT NULL,
    market text,
    PRIMARY KEY(work_id,position)
);
CREATE TABLE book_fact (
    work_id bigint PRIMARY KEY,
    kind text GENERATED ALWAYS AS ('book'::text) STORED,
    pages integer NOT NULL CHECK(pages>0),
    binding text NOT NULL CHECK(binding<>''),
    price_cny numeric NOT NULL CHECK(price_cny>0),
    price_raw text,
    original_title text, imprint text, series text, biography text, contents text,
    pages_source text, price_source text,
    FOREIGN KEY(work_id,kind) REFERENCES work_reference(work_id,kind) ON DELETE CASCADE
);
-- External identifiers can be missing. Billing order belongs to the work and role.
CREATE TABLE detail_credit (
    work_id bigint,
    kind text NOT NULL,
    role text NOT NULL,
    position smallint CHECK(position>0),
    display_name text NOT NULL CHECK(trim_edges(display_name)<>''),
    person_key text CHECK(person_key ~ '^[1-9][0-9]*$'),
    PRIMARY KEY(work_id,role,position),
    FOREIGN KEY(work_id,kind) REFERENCES work_reference(work_id,kind) ON DELETE CASCADE,
    CHECK((kind='movie' AND role IN ('director','writer','actor')) OR
          (kind='book' AND role IN ('author','translator','illustrator','editor','annotator')))
);
CREATE INDEX detail_person_idx ON detail_credit(person_key,work_id) WHERE person_key IS NOT NULL;
-- Independent correlated aggregates preserve one result per work even for films with many releases.
CREATE VIEW reference_detail AS
SELECT r.work_id, r.cover_url, r.data_url, r.retrieved_at, r.score, r.votes, r.pct, r.source_comments,
    (SELECT jsonb_agg(jsonb_build_object('role',role,'name',display_name,'person_key',person_key,
              'position',position) ORDER BY role,position)
     FROM detail_credit WHERE work_id=r.work_id) AS people,
    (SELECT (to_jsonb(f)-'work_id'-'kind') || jsonb_build_object('releases',
        (SELECT jsonb_agg(jsonb_build_object('date',released_on,'market',market) ORDER BY position)
         FROM film_release WHERE work_id=f.work_id)) FROM film_fact f WHERE f.work_id=r.work_id) AS film,
    (SELECT to_jsonb(b)-'work_id'-'kind' FROM book_fact b WHERE b.work_id=r.work_id) AS book
FROM work_reference r;
-- END DETAIL V3

-- BEGIN MEDIA V4
-- Composite FK only matches imported reviews. Site reviews have a NULL source_key.
CREATE TABLE review_source_detail (
    work_id bigint,
    source_key text,
    public_name text CHECK(trim_edges(public_name)<>''),
    useful_count integer CHECK(useful_count>=0),
    source_time timestamptz,
    observed_at timestamptz NOT NULL,
    source_url text NOT NULL CHECK(source_url LIKE 'https://%'),
    PRIMARY KEY (work_id,source_key),
    FOREIGN KEY (work_id,source_key) REFERENCES review(work_id,source_key) ON DELETE CASCADE
);

-- Private, verified files only, no remote URLs or filesystem paths supplied by clients.
CREATE TABLE cover_asset (
    work_id bigint PRIMARY KEY REFERENCES work ON DELETE CASCADE,
    filename text UNIQUE NOT NULL CHECK(filename ~ '^(movie|book)-[1-9][0-9]*\.(jpg|png|webp)$'),
    content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
    width_px integer NOT NULL CHECK(width_px>0),
    height_px integer NOT NULL CHECK(height_px>0),
    provider text NOT NULL CHECK(trim_edges(provider)<>''),
    source_url text NOT NULL CHECK(source_url LIKE 'https://%'),
    page_url text NOT NULL CHECK(page_url LIKE 'https://%'),
    matched_by text NOT NULL,
    observed_at timestamptz NOT NULL
);
-- END MEDIA V4

-- BEGIN INTEGRITY V5
-- 保留原数值后才校验精度。数组仅用于源页面有序展示，关系检索以 work_tag 等为准。
CREATE FUNCTION valid_terms(vals text[], allow_empty boolean) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT CASE WHEN cardinality(vals)=0 THEN allow_empty
                ELSE array_ndims(vals)=1 AND array_lower(vals,1)=1
                     AND NOT EXISTS (SELECT FROM unnest(vals) u(x)
                                     WHERE x IS NULL OR public.trim_edges(x)='') END
$$;
CREATE FUNCTION valid_tenths(vals numeric[]) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT NOT EXISTS (SELECT FROM unnest(vals) u(x) WHERE x IS NULL OR x<>round(x,1))
$$;
ALTER TABLE work_reference
    ADD CONSTRAINT score_tenths CHECK (score=round(score,1)),
    ADD CONSTRAINT pct_tenths CHECK (valid_tenths(pct));
ALTER TABLE film_fact ALTER COLUMN kind SET NOT NULL,
    ADD CONSTRAINT film_term_lists CHECK (
    valid_terms(versions,false) AND valid_terms(regions,false)
    AND valid_terms(languages,false) AND valid_terms(genres,false) AND valid_terms(aliases,true));
ALTER TABLE book_fact
    ALTER COLUMN kind SET NOT NULL,
    ADD CONSTRAINT exact_book_price CHECK (price_cny<=9999999.99 AND price_cny=round(price_cny,2)),
    ADD CONSTRAINT nonblank_binding CHECK (trim_edges(binding)<>'');
ALTER TABLE cover_asset ADD CONSTRAINT cover_evidence CHECK (trim_edges(matched_by)<>'');
ALTER TABLE review_source_detail
    ALTER COLUMN public_name SET NOT NULL,
    ALTER COLUMN useful_count SET NOT NULL,
    ALTER COLUMN source_time SET NOT NULL,
    ADD CONSTRAINT source_chronology CHECK (
        isfinite(source_time) AND isfinite(observed_at) AND source_time<=observed_at);

-- 仅由最终课程样本的导入事务调用。通用模型允许未评分、无演示素材的作品。
CREATE FUNCTION assert_final_batch(batch bigint[]) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE bad_id bigint;
BEGIN
    PERFORM assert_course_batch(batch);
    SELECT w.id INTO bad_id
      FROM work w
      LEFT JOIN work_reference ref ON ref.work_id=w.id
      LEFT JOIN cover_asset ca ON ca.work_id=w.id
     WHERE w.id=ANY(batch) AND (
         ref.work_id IS NULL OR ca.work_id IS NULL
         OR split_part(ca.filename,'.',1) <> w.kind||'-'||w.subject_id
         OR NOT EXISTS (SELECT FROM detail_credit dc WHERE dc.work_id=w.id
                        AND dc.role=CASE WHEN w.kind='movie' THEN 'director' ELSE 'author' END)
         OR (w.kind='movie' AND (NOT EXISTS (SELECT FROM film_release f WHERE f.work_id=w.id)
             OR NOT EXISTS (SELECT FROM film_fact f WHERE f.work_id=w.id)))
         OR (w.kind='book' AND (w.isbn13 IS NULL OR NOT EXISTS
             (SELECT FROM book_fact b WHERE b.work_id=w.id)))
         OR EXISTS (SELECT FROM review r LEFT JOIN review_source_detail sd USING(work_id,source_key)
                    WHERE r.work_id=w.id AND r.source_key IS NOT NULL AND
                       (sd.work_id IS NULL OR r.source_stars IS NULL
                        OR sd.source_url<>coalesce(w.archive_comments_url,w.source_url||'comments/'))))
     ORDER BY w.id LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'incomplete final course sample for work %',bad_id USING ERRCODE='23514';
    END IF;
END $$;
-- END INTEGRITY V5
