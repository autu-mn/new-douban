-- Deployment overlay for the dedicated local API login. Apply only via scripts/setup_api.py.
GRANT USAGE ON SCHEMA public TO pr2_api;
DO $$ BEGIN
    IF to_regclass('public.review_source_detail') IS NOT NULL THEN
        GRANT SELECT ON review_source_detail,cover_asset TO pr2_api;
    END IF;
    IF to_regclass('public.reference_detail') IS NOT NULL THEN
        GRANT SELECT ON reference_detail,work_reference,detail_credit TO pr2_api;
    END IF;
END $$;
GRANT SELECT ON work, work_credit, tag, work_tag, sample_overview, rating_stats,
    review_stats, followed_activity TO pr2_api;
GRANT SELECT, INSERT (username,nickname,password_hash) ON account TO pr2_api;
GRANT SELECT, INSERT (user_id,token_digest,expires_at), DELETE ON auth_session TO pr2_api;
GRANT SELECT, INSERT (user_id,work_id,state), UPDATE (state), DELETE ON shelf_mark TO pr2_api;
GRANT SELECT, INSERT (user_id,work_id,stars), UPDATE (stars), DELETE ON rating TO pr2_api;
GRANT SELECT, INSERT (author_id,work_id,body), UPDATE (body), DELETE ON review TO pr2_api;
GRANT SELECT, INSERT (review_id,user_id), DELETE ON review_like TO pr2_api;
GRANT SELECT, INSERT (follower_id,followed_id), DELETE ON follow TO pr2_api;
-- UPDATE on one column permits SELECT FOR UPDATE when serializing list changes.
GRANT SELECT, INSERT (owner_id,kind,name,description), UPDATE (description), DELETE ON collection TO pr2_api;
GRANT SELECT, INSERT (collection_id,work_id,note), DELETE ON collection_item TO pr2_api;

-- These FK checks need row locks on read-only works and on other authors' reviews.
-- Only trusted owners may create objects in public. The trigger functions contain no dynamic SQL.
ALTER FUNCTION public.check_list_type() SECURITY DEFINER SET search_path TO pg_catalog,public,pg_temp;
ALTER FUNCTION public.check_like_author() SECURITY DEFINER SET search_path TO pg_catalog,public,pg_temp;
REVOKE EXECUTE ON FUNCTION public.check_list_type(),public.check_like_author() FROM PUBLIC;

ALTER TABLE public.review ENABLE ROW LEVEL SECURITY;
CREATE POLICY public_reviews ON public.review FOR SELECT TO pr2_api USING (true);
CREATE POLICY own_review_insert ON public.review FOR INSERT TO pr2_api
    WITH CHECK (author_id = nullif(current_setting('pr2.actor_id',true),'')::bigint AND source_key IS NULL);
CREATE POLICY own_review_update ON public.review FOR UPDATE TO pr2_api
    USING (author_id = nullif(current_setting('pr2.actor_id',true),'')::bigint AND source_key IS NULL)
    WITH CHECK (author_id = nullif(current_setting('pr2.actor_id',true),'')::bigint AND source_key IS NULL);
CREATE POLICY own_review_delete ON public.review FOR DELETE TO pr2_api
    USING (author_id = nullif(current_setting('pr2.actor_id',true),'')::bigint AND source_key IS NULL);
