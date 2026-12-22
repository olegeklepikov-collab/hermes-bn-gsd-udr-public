#!/usr/bin/env python3
"""Hermes BN r8.1. Operate only on an explicitly selected, fresh r8 tree."""
from pathlib import Path
import argparse, contextlib, hashlib, json, os, platform, re, secrets, shutil
import socket, subprocess, sys, tempfile, time, unicodedata
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE/'payload'
MANIFEST = 'f00e7a5e441d98cb6401d42c0d4d46e861f55199b4c515120dae2e0474f9e1a3'
VERIFIER = '0f05ebb334571c6a383ac4092bc3fdef6c563300787dde1dd8f3ec040c344b8f'
PORTS = dict(iii=62434, rest=62411, stream=62412, viewer=62413, bolt=62487, browser=62474,
             embeddings=62491, graphiti=62400, phoenix=62406, grpc=62417, otlp=62418, metrics=62419, dolt=33697, lab=60694, labworker=60695)
GS = 'GSD/releases/0.2.13-hermes-0.22.2-r4'
MEM = 'Memory/releases/1.4.2'
REV = 'macos-r8.1'


def check(cond, message):
    if not cond:
        raise ValueError(message)


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024), b''):
            h.update(data)
    return h.hexdigest()


def read(p):
    return json.loads(p.read_text(encoding='utf8'))


def safe(p, root):
    check(p.is_absolute() and p.is_relative_to(root) and '..' not in p.parts
          and not p.is_symlink() and p.parent.resolve() == p.parent,
          'Unexpected path or symlink: '+str(p))
    return p


def store(p, data, mode=0o600):
    if not isinstance(data, (bytes, str)):
        data = json.dumps(data, ensure_ascii=False, indent=2)+'\n'
    if isinstance(data, str):
        data = data.encode()
    check(not p.is_symlink(), 'Refusing a symlink: '+str(p))
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as temp:
        os.fchmod(temp.fileno(), mode)
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, p)


def clean_env():
    env = {k:os.environ[k] for k in ('HOME','USER','LOGNAME','TMPDIR','LANG','LC_ALL','TERM','SSH_TTY') if k in os.environ}
    env.update(PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
               PYTHONDONTWRITEBYTECODE='1', DO_NOT_TRACK='1', BD_DISABLE_METRICS='1',
               DOLT_DISABLE_EVENT_FLUSH='1', PYTHONNOUSERSITE='1')
    return env


def ports_for(root, offset):
    ports = {k:v+offset for k,v in PORTS.items()}
    check(all(1024<=v<=65535 for v in ports.values()), 'Port offset outside supported range')
    return ports


def preflight(root, tz, offset, owner):
    check(platform.system()=='Darwin' and platform.machine()=='arm64' and os.getuid()!=0, 'Native macOS arm64, non-root user required')
    check(Path('/usr/bin/sandbox-exec').is_file(), 'System document isolation unavailable')
    check(root.is_dir() and root.stat().st_uid==os.getuid() and not root.is_symlink(), 'Use your own fresh directory')
    check(re.fullmatch(r'/[A-Za-z0-9_./-]+',str(root)) and len(str(root/'rb/env').encode())<=49
          and len(str(root/'ru').encode())<=50, 'Use a shorter ASCII root without spaces for binary R packages')
    check(re.fullmatch(r'[A-Za-z0-9_+./-]+',tz), 'Bad timezone')
    ZoneInfo(tz)
    if owner:
        check(re.fullmatch('[1-9][0-9]{0,19}',owner), 'Numeric Telegram user ID required')
    for rel in ['rb','ru','bootstrap','deployment/prepared.json','deployment/UDR-prepared.json','deployment/FINALIZED.json',
                'deployment/r8.1-state.json','runtime/Hermes BN/Memory/settings.json','runtime/Hermes BN/Memory/state/memory.sqlite',
                'runtime/Hermes BN/Beads/workspace/.beads','runtime/Hermes BN/Dolt/databases/knowledgework',
                'runtime/Hermes BN/data/auth.json','runtime/Hermes BN/data/.env','runtime/Hermes BN/GSD/operator/settings.json',
                'runtime/Hermes UDR/operator/bn-bridge/host-state.sqlite','runtime/Hermes UDR/profile/auth.json','runtime/Hermes UDR/profile/foundation','runtime/Hermes UDR/state/authority/bn-bridge.key']:
        target=safe(root/rel,root)
        check(not target.exists(),'Already initialized or not pristine: '+rel)
    manifest=safe(root/'MANIFEST.jsonl',root)
    check(sha(manifest)==MANIFEST and sha(safe(root/'verify.py',root))==VERIFIER,'Wrong base release or damaged verifier')
    ports=ports_for(root,offset)
    for name,port in ports.items():
        with socket.socket() as sock:
            try:sock.bind(('127.0.0.1',port))
            except OSError as exc:raise ValueError('Port unavailable: '+name+' '+str(port)+'; select another --port-offset') from exc
    for p in (root/'runtime/Hermes BN', root/'runtime/Hermes UDR',root/'deployment',root/'install-support'):
        check(p.is_dir() and not p.is_symlink(), 'Invalid installation root '+str(p))
    check(shutil.which('minisign',path=clean_env()['PATH']), 'Install minisign before preparation')
    check(os.access('/Library/Frameworks/R.framework/Resources/bin/Rscript',os.X_OK) and
          Path('/Applications/R.app').is_dir(),'Install R 4.6.1 for arm64 before preparation')
    rv=subprocess.check_output(['/Library/Frameworks/R.framework/Resources/bin/Rscript','--vanilla','-e',
        'cat(as.character(getRversion()),R.version$arch)'],env=clean_env(),text=True)
    check(rv.strip() in ('4.6.1 aarch64','4.6.1 arm64'),'A different R.framework needs a separate compatibility review')
    return ports


def check_bundle(root):
    subprocess.run([sys.executable,'-I','-B',str(root/'verify.py'),str(root)],check=True,env=clean_env(),cwd=root)


def apply_files(root, ports, tz):
    b=root/'runtime/Hermes BN'
    u=root/'runtime/Hermes UDR'
    changes=read(PAYLOAD/'changes.json')
    tzfiles=read(PAYLOAD/'tz-restore.json')
    controlled=set(tzfiles)
    controlled.update(row['path'] for row in changes)
    controlled.update(['runtime/Hermes UDR/software/R-runtime']+[
        'runtime/Hermes UDR/software/python-managed/cpython-3.'+str(i)+'-macos-aarch64-none' for i in (11,12,13)])
    idx={}
    with (root/'MANIFEST.jsonl').open() as f:
        for line in f:
            record=json.loads(line)
            if record['path'] in controlled:idx[record['path']]=record
    for row in changes:
        q=safe(root/row['path'],root)
        src=safe(PAYLOAD/'files'/row['path'],PAYLOAD)
        check(sha(src)==row['new'],'Damaged patch file '+row['path'])
        if row['old'] is None:
            check(not q.exists() and row['path'] not in idx, 'Unexpected existing file '+row['path'])
        else:
            check(sha(q)==row['old']==idx[row['path']]['sha256'],'Unexpected source '+row['path'])
    for n in tzfiles:
        p=safe(root/n,root)
        check(sha(p)==idx[n]['sha256'] and b'__TIMEZONE__' in p.read_bytes(), 'Unexpected timezone table '+n)
    replacements=[]
    for name,r in idx.items():
        if r['type']!='symlink':continue
        link=root/name
        check(link.parent.resolve()==link.parent and link.is_symlink() and os.readlink(link)==r['target'],'Unexpected runtime alias '+name)
        if link.name=='R-runtime':
            dest=root/'ru'
        else:
            dest=link.parent/Path(r['target']).name
            check(dest.is_dir() and not dest.is_symlink() and dest.parent==link.parent,'Missing owned CPython version')
        replacements.append((link,os.path.relpath(dest,link.parent)))
    check(len(replacements)==4,'Expected four runtime aliases')
    for link,target in replacements:
        tmp=link.with_name('.r81-link-'+secrets.token_hex(5))
        tmp.symlink_to(target)
        os.replace(tmp,link)
    for row in changes:
        q=root/row['path']
        store(q,(PAYLOAD/'files'/row['path']).read_bytes(),q.stat().st_mode & 0o777 if row['old'] else 0o600)
    # The upstream timezone database always contains Asia/Dubai, even when the
    # owner's current zone is different. Restore only the exact r8 entries.
    for name in tzfiles:
        q=root/name
        store(q,q.read_bytes().replace(b'__TIMEZONE__',b'Asia/Dubai'),q.stat().st_mode & 0o777)
    for name in ('Zotero/scripts/check-write-mcp.py','data/skills/research/tavily-knowledge-work/references/profiles.json'):
        q=b/name
        store(q,q.read_bytes().replace(b'__TIMEZONE__',tz.encode()))
    cfg=read(b/'Memory/settings.template.json')
    cfg['source_access'].update(path_aliases={},telegram_owner_ids=[])
    cfg.update(embedding_provider='openrouter',embedding_url='https://openrouter.ai/api/v1/embeddings',
               openrouter_key_file='__HERMES_UDR_ROOT__/state/authority/openrouter.key')
    cfg.pop('voyage_key_file',None)
    store(b/'Memory/settings.template.json',cfg)
    store(b/'PubMed/config/vendor.json',dict(implementation='Hermes BN direct NCBI E-utilities and PMC Cloud',
          previous_optional_package_required=False,version='macos-r8.1'))
    # Keep historical root-level instructions available without making them
    # the entry point for this prepared copy.
    for name in ['INSTALL-macOS-Apple-Silicon.md','AUDIT.md','PROMPT.md']:
        doc=safe(root/name,root)
        if doc.is_file():
            old=safe(root/'deployment'/('archive-r8-'+name),root)
            check(not old.exists(),'Existing document history')
            store(old,doc.read_bytes())
        store(doc,(HERE/name).read_bytes())
    for name in ('README.md','CURRENT-SETUP.md'):
        doc=safe(root/name,root)
        store(doc,'# Hermes BN r8.1 · macOS\n\n[Действующая инструкция](INSTALL-macOS-Apple-Silicon.md) · [Аудит](AUDIT.md) · [Задание агенту](PROMPT.md)\n\n## Архивная справка прошлой поставки. Команды ниже не применяйте к r8.1\n\n'+doc.read_text())
    mod=b/MEM/'manifest.json'
    memory=read(mod)
    memory['bn_memory/openrouter_bn.py']=sha(b/MEM/'bn_memory/openrouter_bn.py')
    for name in memory:memory[name]=sha(safe(mod.parent/name,root))
    store(mod,memory)
    # Replace default endpoints before any seal, preserving role-specific choices.
    port_map={str(PORTS[k]):str(v) for k,v in ports.items()}
    files=[*sorted((u/'state/services').glob('*.json')),u/'profile/config.yaml',
           u/'software/neo4j-community-5.26.31/conf/neo4j.conf',u/'software/observability/collector.yaml',
           b/'Memory/settings.template.json',b/'Dolt/config/server.yaml',b/'Dolt/workspace_api.py',
           b/'ASReview/api.py', b/'ASReview/scripts/lab-service.py',b/'ASReview/environment.sh',b/'bin/asreview-bn-lab-server',
           *(b/'Dolt/scripts'/n for n in ['client-cli.py','native-mcp.py','setup-accounts.py','service.py'])]
    pattern=re.compile(r'(?<!\d)('+'|'.join(port_map)+r')(?!\d)')
    for q in files:
        t=pattern.sub(lambda m:port_map[m[0]],q.read_text())
        t=t.replace('/opt/homebrew/opt/node@24/bin/node','__HERMES_BN_ROOT__/runtime/node/bin/node')
        store(q,t,q.stat().st_mode & 0o777)
    q=u/'profile/plugins/.install-metadata.json'
    v=read(q)
    for name,kind in [('hermes-foundation-bridge','foundation'),('ultra-deep-research','research')]:
        v[name]['source']=(u/'software'/(kind+'-release')/(kind+'-source')).as_uri()
    store(q,v)
    for env,source in [(b/'hermes-agent/venv',b/'hermes-agent'),(u/'software/hermes/.venv',u/'software/hermes')]:
        for q in env.glob('lib/python*/site-packages/hermes_agent-*.dist-info/direct_url.json'):
            meta=read(q);meta['url']=source.as_uri();store(q,meta)
    q=u/'software/observability/collector.yaml'
    collector= 'service:\n  telemetry:\n    metrics:\n      readers:\n        - pull:\n            exporter:\n              prometheus:\n                host: 127.0.0.1\n                port: '+str(ports['metrics'])+'\n'
    source=q.read_text()
    check(source.count('service:\n')==1,'Unexpected collector configuration')
    store(q,source.replace('service:\n',collector))
    q=b/'Dolt/config/server.yaml'
    store(q,q.read_text().replace('system_variables: {}','system_variables:\n  secure_file_priv: '+str(b/'Dolt/local-state/no-file-exchange')))
    for name in ['iii','agentmemory','neo4j','embeddings','graphiti','phoenix','collector','gateway','dolt']:
        spec=u/'state/services'/(name+'.json')
        v=read(spec)
        v['name']='bn-'+hashlib.sha256(str(root).encode()).hexdigest()[:10]+'-'+name
        if name=='agentmemory':v['env']['III_VIEWER_PORT']=str(ports['viewer'])
        if name=='embeddings':
            v['argv'][1]='__HERMES_UDR_ROOT__/operator/openrouter_embeddings.py'
            v['env']['BN_EMBED_PORT']=str(ports['embeddings'])
        if name=='phoenix':
            v['env']['PHOENIX_GRPC_PORT']=str(ports['grpc'])
            v['argv']+=['--no-internet']
        if name=='neo4j':
            v['env']['NEO4J_CONF']='__HERMES_UDR_ROOT__/software/neo4j-community-5.26.31/conf'
        if name=='graphiti':
            v['env']['SEMAPHORE_LIMIT']='2'
        store(spec,v)
    # The service labels are unique per installation.
    for p,label in [(b/'Dolt/scripts/service.py','local.hermes.bn.dolt'),(b/'ASReview/scripts/lab-service.py','local.hermes.bn.asreview')]:
        store(p,p.read_text().replace(label,label+'-'+hashlib.sha256(str(root).encode()).hexdigest()[:10]))
    q=b/'Dolt/scripts/setup-accounts.py'
    store(q,"raise SystemExit('Use services.py --initialize from the verified macos-r8.1 kit for new local SQL accounts')\n")
    # Keep the repair distribution self-consistent after updating its drivers.
    k=root/'install-support/repair-r8'
    for f in (k/'fresh-deployment').glob('*.py'):
        store(f,(root/'deployment'/f.name).read_bytes())
    checksum=k/'SHA256SUMS'
    store(checksum,''.join(sha(q)+'  '+str(q.relative_to(k))+'\n' for q in sorted(k.rglob('*'))
        if q.is_file() and not q.is_symlink() and q!=checksum and '__pycache__' not in q.parts))
    return len(changes)


def run(args,root,env=None):
    subprocess.run(list(map(str,args)),check=True,cwd=root,env=env or clean_env())


def prepare(root, tz, offset, owner, ports):
    b=root/'runtime/Hermes BN';u=root/'runtime/Hermes UDR';d=root/'deployment'
    state=d/'r8.1-state.json'
    with state.open('x') as f:json.dump({'status':'started','revision':REV},f)
    record={'root':str(root),'revision':REV,'timezone':tz,'ports':ports,'offset':offset,'steps':[],
            'status':'preparing','accounts_authorized':False,'services_started':False}
    def mark(n):
        record['steps'].append(n);store(state,record);print('OK',n,flush=True)
    apply_files(root,ports,tz);mark('overlay')
    run([sys.executable,'-B',d/'prepare.py','--r-runtime',root/'rb','--init-local-databases'],root)
    mark('BN')
    py=b/'hermes-agent/venv/bin/python'
    run([py,'-B',d/'prepare-udr.py','--r-runtime',root/'ru','--timezone',tz,'--host-bootstrap',root/'bootstrap'],root)
    mark('UDR')
    run([py,'-B',d/'prepare-memory.py'],root);mark('Memory')
    command=[py,'-B',root/'install-support/configure-search-portability.py','--root',root,'--timezone',tz]
    plan=json.loads(subprocess.check_output(command,env=clean_env(),cwd=root))
    run(command+['--apply','--expected-plan-sha256',plan['plan_sha256']],root)
    run([py,'-B',HERE/'configure.py',root,'--owner',owner or ''],root)
    mark('profiles-and-services')
    run([py,'-B',d/'finalize-prepared.py'],root);mark('finalize')
    run([py,'-B',HERE/'check.py',root],root)
    record['status']='prepared';mark('local-check')
    print('PREPARED. Start owned dependencies and verify Foundation before --connect.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--timezone',default='UTC')
    parser.add_argument('--port-offset',type=int,default=0)
    parser.add_argument('--owner-id')
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--apply',action='store_true')
    action.add_argument('--verify-only',action='store_true')
    a=parser.parse_args()
    os.umask(0o077)
    root=a.root.expanduser().absolute()
    check(root.resolve(strict=True)==root,'Use the canonical, non-symlink path')
    if a.verify_only:
        check(sha(safe(root/'MANIFEST.jsonl',root))==MANIFEST and sha(safe(root/'verify.py',root))==VERIFIER,'Wrong base release or damaged verifier')
        check_bundle(root)
        return
    ports=preflight(root,a.timezone,a.port_offset,a.owner_id)
    print(json.dumps(dict(root=str(root),ports=ports,revision=REV,timezone=a.timezone,apply=a.apply)))
    if a.apply:
        check_bundle(root)
        prepare(root,a.timezone,a.port_offset,a.owner_id,ports)


if __name__=='__main__':
    main()
