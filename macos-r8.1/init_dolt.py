"""Initialize BN's own fresh Dolt server over its private UNIX socket."""
import json, os, secrets, sys
from pathlib import Path
import pymysql
from setup_macos import check, read, safe, store


def initialize(b, resume):
    z=b/'Dolt'
    path=safe(z/'config/credentials.json',b)
    socket=safe(b/'tmp/dolt-bn.sock',b)
    check(socket.is_socket() and socket.stat().st_uid==os.getuid(),'Private SQL socket unavailable')
    if resume:
        check(path.stat().st_uid==os.getuid() and not path.stat().st_mode & 0o077,'Private credentials required')
        c=read(path)
        check(c['initialized'] is False,'SQL already configured')
    else:
        c={'initialized':False,'root_password':secrets.token_urlsafe(36),'agent_password':secrets.token_urlsafe(36)}
        with path.open('x') as f:
            json.dump(c,f)
            f.flush()
            os.fsync(f.fileno())
    def connect(user,password):
        return pymysql.connect(unix_socket=str(socket),user=user,password=password,
                               database='knowledgework',autocommit=True,read_timeout=15,write_timeout=15)
    try:
        conn=connect('root',c['root_password'])
        first=False
    except pymysql.OperationalError as e:
        if e.args[0]!=1045:raise
        conn=connect('root','')
        first=True
    with conn,conn.cursor() as cur:
        cur.execute("SELECT DOLT_VERSION(),DATABASE()")
        version,db=cur.fetchone()
        check(db=='knowledgework','Unexpected database')
        cur.execute("SHOW TABLES")
        check({'research_records','research_sources'}=={t[0] for t in cur.fetchall()},'Expected a new schema')
        if first:
            cur.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s",(c['root_password'],))
        cur.execute("CREATE USER IF NOT EXISTS 'hermes_bn'@'localhost' IDENTIFIED BY %s",(c['agent_password'],))
        cur.execute("GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,ALTER,DROP,INDEX,EXECUTE ON knowledgework.* TO 'hermes_bn'@'localhost'")
    with connect('hermes_bn',c['agent_password']) as con,con.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM research_sources")
        check(cur.fetchone()[0]==0,'Unexpected preexisting records')
    c['initialized']=True
    store(path,c)
    store(z/'checks/sql-account-setup.json',dict(version=version,database=db,user='hermes_bn',
          root_password_set=True,private_socket=True,schema_initialized=True))


if __name__=='__main__':
    os.umask(0o077)
    check(len(sys.argv)==4 and sys.argv[1]=='--parent' and int(sys.argv[2])==os.getppid(),'Use services.py')
    initialize(Path(os.environ['BN_FRESH_SQL_ROOT']),sys.argv[3]=='resume')
