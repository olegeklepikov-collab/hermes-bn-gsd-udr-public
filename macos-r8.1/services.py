"""Foreground supervisor for this copy only. Ctrl+C stops only its own children."""
from pathlib import Path
import argparse, json, os, secrets, signal, socket, subprocess, sys, time
from setup_macos import read, clean_env, check, safe, store
import psutil


def is_listener(port, parent):
    ids=subprocess.run(['/usr/sbin/lsof','-nP','-t','-iTCP:'+str(port),'-sTCP:LISTEN'],
                       capture_output=True,text=True,timeout=8)
    listeners={int(s) for s in ids.stdout.split() if s.isdigit()}
    if not listeners or parent.poll() is not None:return False
    scope={parent.pid}|{x.pid for x in psutil.Process(parent.pid).children(recursive=True)}
    return listeners.issubset(scope)


def fresh_db(u,port,env,verify_only=False):
    # Driver is supplied by the isolated graph environment, not the BN Python.
    source="""from neo4j import GraphDatabase
from pathlib import Path
import sys, time
p=Path(sys.argv[1])
pw=p.read_text().strip()
uri='bolt://127.0.0.1:'+sys.argv[2]
for attempt in range(0 if sys.argv[3]=='verify' else 12):
    try:
        with GraphDatabase.driver(uri,auth=('neo4j','neo4j'),connection_timeout=3) as d:
            with d.session(database='system') as s:
                s.run('ALTER CURRENT USER SET PASSWORD FROM $initial TO $new', initial='neo4j', new=pw).consume()
        break
    except Exception as ex:
        if type(ex).__name__ not in ('ServiceUnavailable','SessionExpired') or attempt==11:
            raise SystemExit('New private Neo4j database setup failed: '+type(ex).__name__)
        time.sleep(1)
for attempt in range(8):
    try:
        with GraphDatabase.driver(uri,auth=('neo4j',pw),connection_timeout=3) as d:
            d.verify_connectivity()
        break
    except Exception as ex:
        if type(ex).__name__ not in ('ServiceUnavailable','SessionExpired') or attempt==7:
            raise SystemExit('Private database verification failed: '+type(ex).__name__)
        time.sleep(1)
"""
    pw=safe(u/'state/authority/neo4j.password',u)
    if not verify_only:
        with pw.open('x') as handle:handle.write(secrets.token_urlsafe(36)+'\n')
    subprocess.run([u/'software/foundation-graph/bin/python','-I','-B','-c',source,pw,str(port),'verify' if verify_only else 'new'],
                   check=True,env=env,timeout=100,cwd=u)


def supervise(root,init,graph,trace,resume):
    state=read(root/'deployment/r8.1-state.json')
    check(root.resolve()==root and state['root']==str(root) and (root/'deployment/FINALIZED.json').is_file(),'Wrong installation')
    ports=state['ports']
    u=root/'runtime/Hermes UDR'
    b=root/'runtime/Hermes BN'
    logs=u/'state/logs'
    logs.mkdir(mode=0o700,exist_ok=True)
    db=u/'state/neo4j/data'
    creds=b/'Dolt/config/credentials.json'
    neo=u/'state/authority/neo4j.password'
    for p in (db,creds,neo,logs):safe(p,root)
    if init:
        check(not neo.exists() and not any(db.iterdir()) and not creds.exists() and
              not (b/'Dolt/local-state/server/privileges.db').exists(),'Only a new, empty instance supports --initialize')
    elif resume:
        check(neo.is_file() and ((not creds.exists() and not (b/'Dolt/local-state/server/privileges.db').exists())
              or (creds.is_file() and read(creds)['initialized'] is False)),'No interrupted Dolt setup found')
    else:
        check(neo.is_file() and read(creds)['initialized'] is True,'Inspect local database initialization first')
    if graph:
        check((u/'state/authority/openrouter.key').is_file(),'Missing OpenRouter key')
    names=['iii','agentmemory','neo4j','bn-dolt']
    if graph:names+=['embeddings','graphiti']
    if trace:names+=['phoenix','collector']
    waits={'iii':'rest','neo4j':'bolt','bn-dolt':'dolt','embeddings':'embeddings',
           'graphiti':'graphiti','phoenix':'phoenix','collector':'otlp'}
    for key in ['iii','stream','browser','viewer']+(['grpc','metrics'] if trace else [])+[waits[n] for n in names if n in waits]:
        with socket.socket() as sock:
            try:sock.bind(('127.0.0.1',ports[key]))
            except OSError:raise SystemExit('Port unavailable: '+key+' '+str(ports[key]))
    children=[]
    env=clean_env()
    env.update(LANG='en_US.UTF-8',LC_ALL='en_US.UTF-8',DOLT_DISABLE_VERSION_CHECK='1')
    def stop(signum,frame):raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM,stop)
    def alive():
        for n,p in children:
            if p.poll() is not None:raise RuntimeError(n+' exited, inspect '+str(logs/(n+'.log')))
    try:
        for name in names:
            if name=='bn-dolt':
                spec=dict(argv=[str(b/'bin/dolt-bn-server')],cwd=str(b/'Dolt/databases'),env={})
            else:spec=read(safe(u/'state/services'/(name+'.json'),root))
            check(Path(spec['argv'][0]).resolve(strict=True).is_relative_to(root)
                  and Path(spec['cwd']).resolve(strict=True).is_relative_to(root),'Foreign service path '+name)
            with safe(logs/(name+'.log'),root).open('ab') as f:
                proc=subprocess.Popen(spec['argv'],env=dict(env,**spec['env']),cwd=spec['cwd'],stdin=subprocess.DEVNULL,
                                      stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
            children.append((name,proc))
            if name in waits:
                port=ports[waits[name]]
                deadline=time.monotonic()+120
                while not is_listener(port,proc):
                    alive()
                    if time.monotonic()>deadline:raise TimeoutError(name+' did not bind its expected port')
                    time.sleep(.6)
                if name=='phoenix':check(is_listener(ports['grpc'],proc),'Private Phoenix gRPC listener missing')
                if name=='neo4j':fresh_db(u,port,env,verify_only=not init)
                if name=='bn-dolt' and (init or resume):
                    subprocess.run([b/'Dolt/runtime/bin/python','-B',Path(__file__).with_name('init_dolt.py'),
                                   '--parent',str(os.getpid()),'resume' if resume and creds.is_file() else 'new'],
                                   env=dict(env,BN_FRESH_SQL_ROOT=str(b)),
                                   cwd=b/'Dolt',check=True,timeout=60)
            elif name=='agentmemory':
                import http.client
                deadline=time.monotonic()+90
                while True:
                    alive()
                    h=http.client.HTTPConnection('127.0.0.1',ports['rest'],timeout=4,source_address=('127.0.0.1',0))
                    try:
                        h.request('GET','/agentmemory/health')
                        res=h.getresponse()
                        if res.status==200:
                            answer=json.loads(res.read(1024*1024))
                            if answer.get('status')=='healthy' and answer.get('version')=='0.9.29':break
                    except (OSError,ValueError,http.client.HTTPException):pass
                    finally:h.close()
                    if time.monotonic()>deadline:raise TimeoutError('No AgentMemory 0.9.29 health response, inspect local network and logs')
                    time.sleep(1)
            else:time.sleep(1)
            alive()
            print('Started',name,flush=True)
        print('LOCAL SERVICES STARTED. Verify Foundation separately. Ctrl+C to stop.',flush=True)
        while True:
            time.sleep(2)
            alive()
    except KeyboardInterrupt:pass
    finally:
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        signal.signal(signal.SIGINT,signal.SIG_IGN)
        for n,p in reversed(children):
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGTERM)
                except ProcessLookupError:continue
                try:p.wait(timeout=45)
                except subprocess.TimeoutExpired:print('Check shutdown manually:',n,p.pid,file=sys.stderr)


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('--initialize',action='store_true',help='Initialize only two fresh local databases')
    p.add_argument('--graph',action='store_true')
    p.add_argument('--telemetry',action='store_true')
    p.add_argument('--resume-dolt',action='store_true')
    a=p.parse_args()
    if a.initialize and a.resume_dolt:p.error('Choose only one initialization mode')
    supervise(a.root,a.initialize,a.graph,a.telemetry,a.resume_dolt)
