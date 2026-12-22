"""Provision new local credentials, pin the running Zotero or admit a single known MCP."""
import argparse, getpass, hashlib, http.client, json, os, re, subprocess, sys, time
from pathlib import Path
import yaml
from dotenv import dotenv_values
from setup_macos import read, check, store, safe, GS

HEADERS={
  'firecrawl':('FIRECRAWL_API_KEY','Authorization','Bearer '),
  'exa':('EXA_API_KEY','x-api-key',''),
  'keenable':('KEENABLE_API_KEY','X-API-Key',''),
  'keenable-select':('KEENABLE_API_KEY','X-API-Key',''),
  'nimble':('NIMBLE_API_KEY','Authorization','Bearer '),
  'parallel-search':('PARALLEL_API_KEY','Authorization','Bearer '),
  'parallel-task':('PARALLEL_API_KEY','Authorization','Bearer '),
  'consensus':('MCP_CONSENSUS_API_KEY','Authorization','Bearer ')}
OAUTH={'scite','undermind','alphaxiv','pendar','openalex'}
ENV_KEYS={v[0] for v in HEADERS.values()}|{'TAVILY_API_KEY'}
def digest(v):
    return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def ask(prompt):
    check(sys.stdin.isatty() and sys.stderr.isatty(),'Use a private local terminal')
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('error',getpass.GetPassWarning)
        value=getpass.getpass(prompt+' (hidden): ').strip()
    check(bool(re.fullmatch(r"[a-zA-Z0-9._~+/:=-]{5,3000}",value)),'Invalid key format')
    return value


def create(p,data):
    if not isinstance(data,str):data=json.dumps(data,ensure_ascii=False)+'\n'
    with p.open('x') as f:
        os.fchmod(f.fileno(),0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def credentials(root,b,home,key,owner):
    states=root/'runtime/Hermes UDR/state/authority'
    if key in ('openrouter','openalex-api','ncbi'):
        dest={'openrouter':states/'openrouter.key','openalex-api':b/'OpenAlex/credentials.json',
              'ncbi':b/'PubMed/credentials.env'}[key]
        safe(dest,root)
        check(not dest.exists(),'Credential already exists')
        value=ask(key)
        create(dest,{'api_key':value} if key=='openalex-api' else ('NCBI_API_KEY=' if key=='ncbi' else '')+value+'\n')
    elif key in ('crossref-contact','pubmed-contact'):
        public=key=='crossref-contact'
        dest=safe(b/('Crossref/config/settings.json' if public else 'PubMed/config/contact.json'),root)
        v=read(dest)
        check(not v.get('email'),'An existing technical contact is configured')
        check(sys.stdin.isatty(),'Use an interactive terminal')
        addr=input('Authorized technical email for '+key+': ').strip()
        check(re.fullmatch(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',addr),'Invalid email')
        v['email']=addr
        if public:v.update(email_authorized=True,mode='polite',user_agent='HermesBN-Crossref/1.0 (mailto:'+addr+')')
        store(dest,v)
    else:
        dest=safe(home/'.env',root)
        previous=dest.read_text() if dest.exists() else ''
        if dest.exists():
            check(dest.is_file() and dest.stat().st_uid==os.getuid() and not dest.stat().st_mode & 0o077,'Expected a private .env')
        cfg=dotenv_values(dest,interpolate=False) if dest.exists() else {}
        if key=='telegram':
            check(home==b/'data' and owner and re.fullmatch('[1-9][0-9]{0,19}',owner),'Main profile and numeric --owner-id required')
            ids=read(b/'Memory/settings.json')['source_access']['telegram_owner_ids']
            check(not ids or ids==[owner],'Owner is different from the preconfigured ID')
            check(not any(k.startswith(('TELEGRAM_','GATEWAY_ALLOW_ALL')) for k in cfg),'Review existing Telegram configuration first')
            value=ask('Telegram BotFather token')
            check(re.fullmatch('[0-9]+:[A-Za-z0-9_-]{25,}',value),'Invalid bot token')
            add={'TELEGRAM_ALLOWED_USERS':owner,'GATEWAY_ALLOW_ALL_USERS':'false','TELEGRAM_ALLOW_ALL_USERS':'false','TELEGRAM_BOT_TOKEN':value}
            if not ids:print('No Telegram owner file grant. Telegram access does not grant outside-project file access.')
        else:
            check(key in ENV_KEYS and key not in cfg,'Unknown or existing key')
            add={key:ask(key)}
        check((dest.read_text() if dest.exists() else '')==previous,'Concurrent configuration change')
        store(dest,previous+('\n' if previous and not previous.endswith('\n') else '')+
              ''.join(n+'='+v+'\n' for n,v in add.items()))
    print('Private setting saved. Provider authorization still needs a real test.')


def pin_zotero(b,apply):
    import psutil
    z=b/'Zotero'
    path=safe(z/'config/identity.json',b)
    cfg=read(path)
    check(cfg['base_url']=='http://127.0.0.1:23119/api/' and Path(cfg['profile'])==z/'profile' and
          Path(cfg['data'])==z/'data','Unexpected Zotero target')
    def owner():
        r=subprocess.run(['/usr/sbin/lsof','-nP','-t','-sTCP:LISTEN','-iTCP:23119'],capture_output=True,text=True,check=True)
        ids={int(n) for n in r.stdout.split()}
        check(len(ids)==1,'One local Zotero listener expected')
        proc=psutil.Process(ids.pop())
        args=proc.cmdline()
        check(proc.uids().real==os.getuid() and Path(proc.exe()).resolve()==(z/'app/Zotero.app/Contents/MacOS/zotero').resolve()
              and '-profile' in args and args[args.index('-profile')+1]==str(z/'profile'),'Wrong Zotero process or profile')
        return proc.pid,proc.create_time()
    pid=owner()
    con=http.client.HTTPConnection('127.0.0.1',23119,timeout=6,source_address=('127.0.0.1',0))
    try:
        con.request('GET','/api/',headers={'Zotero-API-Version':'3'})
        res=con.getresponse()
        sid=res.getheader('Zotero-Server-ID')
        check(res.status==200 and sid and owner()==pid,'Zotero local API or server ID not confirmed')
    finally:con.close()
    if cfg['server_id']==sid:print('Zotero identity matches');return
    check(cfg['server_id']=='__ZOTERO_SERVER_ID__' and not (z/'config/authorization.json').exists(),'Prior identity or grant found')
    print('Verified local process, profile and server ID. Write access was not requested.')
    if apply:
        cfg['server_id']=sid
        store(path,cfg)


def connection(root,b,home,name,apply,disable):
    config=safe(home/'config.yaml',root)
    old=config.read_bytes()
    cfg=yaml.safe_load(old)
    check(name not in ('context','udr') and name in cfg['mcp_servers'],'Use the core installer for protected transports')
    target=cfg['mcp_servers'][name]
    check(isinstance(target,dict) and not ('command' in target and 'url' in target),'Invalid transport')
    settings=safe(b/'GSD/operator/settings.json' if home==b/'data' else home/'settings.json',root)
    seals=read(settings)
    sys.path.insert(0,str(b/GS))
    from bn_gsd.tool_policy import ToolPolicy
    policy=ToolPolicy(seals).policy['entries']
    count=sum(1 for row in policy.values() if row.get('server')==name)
    check(count>0 and seals['mcp_transport_digests'].get(name)==digest(target),'Unreviewed transport or new tools. Review manually.')
    if not disable:
        keys=dotenv_values(home/'.env',interpolate=False) if (home/'.env').exists() else {}
        if name in HEADERS:
            key,header,prefix=HEADERS[name]
            check(keys.get(key),'Save '+key+' first')
            target['headers']={header:prefix+'$'+'{'+key+'}'}
        elif name in OAUTH:
            target['auth']='oauth'
            target['lazy']=False
        elif name=='tavily':check(keys.get('TAVILY_API_KEY'),'Save TAVILY_API_KEY first')
        elif name=='zotero':pin_zotero(b,False);check(read(b/'Zotero/config/identity.json')['server_id']!='__ZOTERO_SERVER_ID__','Pin Zotero first')
        elif name=='pubmed':check(read(b/'PubMed/config/contact.json').get('email'),'Provide authorized PubMed contact first')
    target['enabled']=not disable
    print(json.dumps({'profile':home.name,'server':name,'target':target.get('url') or target.get('command'),
        'admitted_methods':count,'new_enabled':target['enabled'],'network_tested':False,'apply':apply}))
    if not apply or seals['mcp_transport_digests'][name]==digest(target):return
    fresh=yaml.safe_dump(cfg,allow_unicode=True,sort_keys=False).encode()
    check(yaml.safe_load(fresh)==cfg,'Unsafe YAML conversion')
    stamp=str(time.time_ns())
    backup=home/'connection-backups'/stamp
    safe(backup,root).mkdir(mode=0o700,parents=True)
    previous=settings.read_bytes()
    check(config.read_bytes()==old and json.loads(previous)==seals,'Concurrent change')
    create(backup/'config.yaml',old.decode())
    create(backup/'settings.json',previous.decode())
    seals['mcp_transport_digests'][name]=digest(target)
    try:
        store(config,fresh)
        check(settings.read_bytes()==previous,'Concurrent settings change')
        store(settings,seals)
        ToolPolicy(read(settings))
    except Exception:
        if config.read_bytes()==fresh:store(config,old)
        if read(settings)==seals:store(settings,previous)
        raise
    print('Applied. Private backup',backup)


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('action',choices=['secret','zotero','enable','disable'])
    parser.add_argument('name',nargs='?')
    parser.add_argument('--profile',choices=['main','bn-gsd-only'],default='main')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--owner-id')
    a=parser.parse_args()
    root=a.root
    check(root.resolve()==root and read(root/'deployment/r8.1-state.json')['root']==str(root),'Invalid installation')
    b=root/'runtime/Hermes BN'
    home=b/'data' if a.profile=='main' else b/'data/profiles/bn-gsd-only'
    if a.action=='secret':credentials(root,b,home,a.name,a.owner_id)
    elif a.action=='zotero':pin_zotero(b,a.apply)
    else:connection(root,b,home,a.name,a.apply,a.action=='disable')
