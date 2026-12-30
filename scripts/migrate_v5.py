"""Explicit schema upgrade only for the current course sample. No business writes."""
from contextlib import closing
import sys

from prepare import ROOT,load_batch
from import_batch import verify,require
from local_pg import connect


def installed(c):
    c.execute("SELECT to_regprocedure('public.assert_final_batch(bigint[])') IS NOT NULL")
    return c.fetchone()[0]


def verify_final(c,rows):
    c.execute("SELECT kind,subject_id,id FROM work")
    ids={(k,s):i for k,s,i in c.fetchall()}
    batch=[ids[w["kind"],w["id"]] for w in rows]
    c.execute("SELECT assert_final_batch(%s::bigint[])",(batch,))


def upgrade_ddl(c):
    """Run inside the caller's transaction under the import lock."""
    text=(ROOT/"schema.sql").read_text("utf8")
    c.execute("""SELECT count(*) FROM pg_attribute
        WHERE (attrelid,attname) IN (('work_reference'::regclass,'score'),
          ('work_reference'::regclass,'pct'),('book_fact'::regclass,'price_cny'))
          AND atttypmod>=0""")
    if c.fetchone()[0]:
        # Require the known course view. Never drop downstream objects by cascade.
        c.execute("""SELECT pg_get_userbyid(relowner)=current_user,
                     NOT EXISTS(SELECT FROM aclexplode(relacl) a
                       WHERE a.grantee<>relowner AND (a.grantee<>coalesce(to_regrole('pr2_api')::oid,0)
                          OR a.grantee=0 OR a.privilege_type<>'SELECT' OR a.is_grantable))
                     FROM pg_class WHERE oid='public.reference_detail'::regclass""")
        require(c.fetchone()==(True,True),"unexpected reference view owner or grants")
        c.execute("SELECT to_regrole('pr2_api') IS NOT NULL")
        has_role=c.fetchone()[0]
        if has_role:
            c.execute("SELECT has_table_privilege('pr2_api','reference_detail','SELECT')")
            has_role=c.fetchone()[0]
        c.execute("DROP VIEW public.reference_detail RESTRICT")
        c.execute("ALTER TABLE work_reference ALTER COLUMN score TYPE numeric, ALTER COLUMN pct TYPE numeric[]")
        c.execute("ALTER TABLE book_fact ALTER COLUMN price_cny TYPE numeric")
        definition=text.split("CREATE VIEW reference_detail AS",1)[1].split("-- END DETAIL V3",1)[0]
        c.execute("CREATE VIEW reference_detail AS"+definition)
        if has_role:
            c.execute("GRANT SELECT ON reference_detail TO pr2_api")
    c.execute(text.split("-- BEGIN INTEGRITY V5",1)[1].split("-- END INTEGRITY V5",1)[0])


def migrate(db):
    rows=load_batch()
    with db,db.cursor() as c:
        c.execute("SET LOCAL search_path=public")
        c.execute("SET LOCAL lock_timeout='5s'")
        c.execute("SELECT pg_advisory_xact_lock(72422026)")
        verify(db,rows)
        needed=not installed(c)
        if needed:
            upgrade_ddl(c)
        verify_final(c,rows)
        return needed


if __name__=="__main__":
    if sys.argv[1:]!=["--apply"]:
        raise SystemExit("Only for an explicitly backed up PR2 v4 course database: --apply")
    with closing(connect(admin=True)),closing(connect()) as db:
        print("Updated to v5" if migrate(db) else "Verified existing v5")
