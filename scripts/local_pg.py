"""Private persistent coursework cluster. Only manages the marked project instance."""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from contextlib import closing
import psycopg2
from psycopg2 import sql
from prepare import PRIVATE

BASE = PRIVATE / "postgres"
CFG = BASE / "local.json"
DATA = BASE / "cluster"
DB = "pr2_douban"
HOST = "127.0.0.1"


def run(exe,*args,check=True):
    pg = shutil.which("pg_ctl")
    if not pg:
        raise RuntimeError("Add PostgreSQL bin to PATH first")
    tool = Path(pg).with_name(exe+Path(pg).suffix)
    path = BASE / "command.log"
    with path.open("wb") as log:
        result = subprocess.run([tool,*args],cwd=BASE,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if check and result.returncode:
        raise RuntimeError(f"{exe} failed. Inspect private/postgres/command.log and server.log")
    return result.returncode


def config():
    cfg = json.loads(CFG.read_text(encoding="ascii"))
    if cfg.get("project")!="PR2-only" or not 1024<cfg["port"]<65536 or cfg["dbname"]!=DB or cfg["host"]!=HOST:
        raise RuntimeError("refusing unknown configuration")
    return cfg


def connect(admin=False):
    cfg = config()
    con = psycopg2.connect(host=HOST,port=cfg["port"],connect_timeout=5,
                           user="pr2_admin" if admin else cfg["user"],
                           password=cfg["admin_password" if admin else "password"],
                           dbname="postgres" if admin else DB,application_name="pr2_loader")
    if admin:
        with con.cursor() as q:
            # PostgreSQL 14 on Windows may store its OS path in the local code page.
            q.execute("SELECT textsend(current_setting('data_directory'))")
            raw_path = bytes(q.fetchone()[0])
            try:
                path = Path(raw_path.decode("utf8"))
            except UnicodeDecodeError:
                path = Path(raw_path.decode("mbcs"))
            if not path.samefile(DATA):
                con.close()
                raise RuntimeError("unexpected server directory")
            q.execute("SELECT system_identifier::text FROM pg_control_system()")
            identity = q.fetchone()[0]
            if cfg.get("system_id",identity)!=identity:
                con.close()
                raise RuntimeError("unexpected system identifier")
        con.rollback()
    return con


def initialize():
    if CFG.exists() or DATA.exists():
        raise RuntimeError("Existing cluster or configuration, use start")
    BASE.mkdir(parents=True,exist_ok=True)
    with socket.socket() as s:
        try:
            s.bind((HOST,55432))
        except OSError:
            s.bind((HOST,0))
        port=s.getsockname()[1]
    cfg=dict(project="PR2-only",host=HOST,port=port,dbname=DB,user="pr2_owner",
             password=secrets.token_urlsafe(32),admin_password=secrets.token_urlsafe(32))
    pw=BASE/"initpw"
    with pw.open("x",encoding="ascii") as f:
        f.write(cfg["admin_password"]+"\n")
    try:
        run("initdb","-D","cluster","-U","pr2_admin","--locale=C","-E","UTF8",
            "--auth=scram-sha-256","--pwfile","initpw")
    finally:
        pw.unlink(missing_ok=True)
    CFG.write_text(json.dumps(cfg,indent=2),encoding="ascii")
    if os.name!="nt":
        CFG.chmod(0o600)
    start(create=True)


def start(create=False):
    cfg=config()
    if run("pg_ctl","-D","cluster","status",check=False)==3:
        run("pg_ctl","-D","cluster","-l","server.log","-o",
            f"-h {HOST} -p {cfg['port']} -c timezone=Asia/Shanghai -c password_encryption=scram-sha-256",
            "-w","start")
    with closing(connect(admin=True)) as conn:
        conn.autocommit=True
        with conn.cursor() as q:
            q.execute("SELECT system_identifier::text FROM pg_control_system()")
            identity=q.fetchone()[0]
            if create or not cfg.get("system_id"):
                q.execute("SELECT 1 FROM pg_roles WHERE rolname='pr2_owner'")
                if not q.fetchone():
                    q.execute("CREATE ROLE pr2_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %s",(cfg["password"],))
                q.execute("SELECT 1 FROM pg_database WHERE datname=%s",(DB,))
                if not q.fetchone():
                    q.execute(sql.SQL("CREATE DATABASE {} OWNER pr2_owner TEMPLATE template0 ENCODING 'UTF8'").format(sql.Identifier(DB)))
                q.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DB)))
                with closing(psycopg2.connect(host=HOST,port=cfg["port"],dbname=DB,user="pr2_admin",
                                             password=cfg["admin_password"],connect_timeout=5)) as app:
                    with app,app.cursor() as cur:
                        cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                        cur.execute("GRANT CREATE, USAGE ON SCHEMA public TO pr2_owner")
                cfg["system_id"]=identity
                CFG.write_text(json.dumps(cfg,indent=2),encoding="ascii")
    status()


def status():
    with closing(connect(admin=True)), closing(connect()) as conn, conn.cursor() as q:
        q.execute("SELECT current_database(),current_user,inet_server_addr(),inet_server_port(),current_setting('server_version'),to_regclass('public.work')")
        print(q.fetchone())


def stop():
    with closing(connect(admin=True)):
        pass
    run("pg_ctl","-D","cluster","-m","fast","-w","stop")


if __name__=="__main__":
    if len(sys.argv)!=2 or sys.argv[1] not in {"init","start","status","stop"}:
        raise SystemExit("Usage: python scripts/local_pg.py init|start|status|stop")
    dict(init=initialize,start=start,status=status,stop=stop)[sys.argv[1]]()
