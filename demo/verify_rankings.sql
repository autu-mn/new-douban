-- Independent check of the 5 star buckets against the base votes.
-- Execute with the restricted API login in a read-only transaction.
WITH distribution AS (
    SELECT work_id, stars, count(*) AS n
    FROM rating
    GROUP BY work_id, stars
), recomputed AS (
    SELECT work_id, sum(n) AS people, sum(n * stars) / sum(n) AS score
    FROM distribution
    GROUP BY work_id
), compared AS (
    SELECT w.kind, w.subject_id, s.work_id, s.voters, s.mean_stars,
           coalesce(t.people, 0) = s.voters
           AND t.score IS NOT DISTINCT FROM s.mean_stars
           AND s.voters = s.star1 + s.star2 + s.star3 + s.star4 + s.star5
           AND NOT EXISTS (
               SELECT 1 FROM distribution d WHERE d.work_id = s.work_id
               AND d.n <> (ARRAY[s.star1,s.star2,s.star3,s.star4,s.star5])[d.stars::int]
           ) AS consistent
    FROM work w JOIN rating_stats s ON s.work_id = w.id
    LEFT JOIN recomputed t ON t.work_id = w.id
), ranked AS (
    SELECT *, dense_rank() OVER (PARTITION BY kind ORDER BY mean_stars DESC, voters DESC) AS place
    FROM compared WHERE voters >= 1
)
SELECT count(*), count(*) FILTER (WHERE consistent), sum(voters),
       max(place) FILTER (WHERE kind='movie' AND subject_id='1292052'),
       min(voters), max(voters)
FROM ranked;
