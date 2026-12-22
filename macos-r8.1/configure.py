"""Initialize new profiles. Called only by setup_macos.py before sealing."""
import subprocess, sys, argparse, json, os, secrets, uuid
from pathlib import Path
import yaml
from setup_macos import read, check, store


def save_yml(path, value):
    store(path, yaml.safe_dump(value, allow_unicode=True, sort_keys=False))


def configure(root, owner):
    rec=read(root/'deployment/r8.1-state.json')
    check(rec['status']=='preparing' and rec['steps'][-1]=='Memory' and rec['root']==str(root),'Fresh prepared copy required')
    ports=rec['ports']
    b=root/'runtime/Hermes BN'
    u=root/'runtime/Hermes UDR'
    st=u/'state'
    identity=b/'Identity/policy.json'
    token=st/'authority/embedding-local.token'
    graph=st/'graphiti/config.yaml'
    iii=st/'agentmemory/iii-native.json'
    for p in [token,graph,iii,identity,root/'deployment/FINALIZED.json']:
        check(not p.is_symlink() and not p.exists(),'Existing file, refusing to replace '+str(p))
    for p in [*(st/n for n in ['agentmemory/snapshots','neo4j/data','neo4j/logs','neo4j/run','mirage/data','beads-local','observability/phoenix-data']),
              b/'Dolt/local-state/server',b/'Cognee/operator/receipts',u/'operator/receipts',u/'workspace/default',
              u/'workspace/bn-research-runs',u/'workspace/research-runs',b/'GSD/diagnostics']:
        p.mkdir(mode=0o700, exist_ok=True, parents=True)
    templates=u/'source/docs/setup/config'
    c=json.loads((templates/'iii-native.json.example').read_text().replace('/ABSOLUTE/UDR_STATE',str(st)))
    targets={'iii-worker-manager':'iii','iii-http':'rest','iii-stream':'stream'}
    for w in c['workers']:
        if w['name'] in targets:
            w['config'].update(host='127.0.0.1',port=ports[targets.pop(w['name'])])
    check(not targets,'Missing iii worker')
    store(iii,c)
    group='bn-'+uuid.uuid4().hex[:16]
    g=yaml.safe_load((templates/'graphiti.yaml.example').read_text())
    g['server'].update(host='127.0.0.1',port=ports['graphiti'],transport='http')
    g['llm'].update(model='gpt-6.1-sol',providers={})
    g['embedder'].update(model='voyage-4-large',dimensions=1024)
    g['embedder']['providers']['openai']['api_url']=f"http://127.0.0.1:{ports['embeddings']}/v1"
    g['database']['providers']['neo4j']['uri']=f"bolt://127.0.0.1:{ports['bolt']}"
    g['graphiti']['group_id']=group
    save_yml(graph,g)
    store(token,secrets.token_urlsafe(36)+'\n')
    cfg=u/'profile/config.yaml'
    v=yaml.safe_load(cfg.read_text())
    v.setdefault('monitoring',{})['install_id']=str(uuid.uuid4())
    v.setdefault('auth',{})['adopt_external_logins']=False
    v.setdefault('agent',{})['reasoning_effort']='high'
    save_yml(cfg,v)
    core=b/'hermes-agent'
    versions=read(root/'CURRENT-VERSIONS.json')['versions']
    check(versions['Hermes_commit']=='d923a5eb487a17c0a68801bba9ef0f56c81040a8' and
          versions['Hermes_BN']=='0.22.2' and not (core/'install-stamp.json').exists(),'Unexpected core identity')
    subprocess.run([sys.executable, core/'scripts/write_install_stamp.py','--output',core/'install-stamp.json',
        '--base-version',versions['Hermes_BN'],'--display-version','0.22.2+bn.r8.1','--source','local',
        '--commit',versions['Hermes_commit'],'--dirty','--distance','0','--update-mechanism','external',
        '--branch','bn-macos-r8.1'],cwd=core,check=True)
    bridge=u/'operator/bn-bridge'
    check(not (bridge/'host-state.sqlite').exists(),'Existing UDR registry')
    subprocess.run([u/'software/hermes/.venv/bin/python','-B','-c',
        'import backend; c=backend.db(); c.close()'],cwd=bridge,check=True,
        env=dict(os.environ,HERMES_HOME=str(bridge/'profile'),HERMES_FOUNDATION_ROOT=str(u/'profile/foundation')))
    bindings={}
    cross=b/'Crossref/config/settings.json'
    settings=read(cross)
    if not settings.get('email'):
        settings.update(mode='public',user_agent='HermesBN-Crossref/1.0',email_authorized=False,minimum_interval_seconds=1.1)
        store(cross,settings)
    for home in (b/'data',b/'data/profiles/bn-gsd-only',b/'data/profiles/bn-udr-only'):
        cfg=home/'config.yaml'
        v=yaml.safe_load(cfg.read_text())
        v['model'].update(default='gpt-6.1-sol',provider='openai-codex')
        v.setdefault('auth',{})['adopt_external_logins']=False
        if 'asreview' in v.get('mcp_servers',{}):
            v['mcp_servers']['asreview']['connect_timeout']=150
        for m in v.get('mcp_servers',{}).values():
            if 'url' in m:
                m['lazy']=True
                m['strict_redirect_headers']=True
                if m.get('oauth',{}).get('client_name'):m['oauth']['client_name']='Hermes BN (macOS)'
        plugin=v['plugins']
        plugin['entries']['bn-work-status']={'enabled':True}
        plugin['enabled']=list(dict.fromkeys(plugin['enabled']+['bn-work-status']))
        plugin['disabled']=[n for n in plugin['disabled'] if n!='bn-work-status']
        if home.name!='bn-gsd-only':
            for k, tools in v['platform_toolsets'].items():
                if k in ('cli','gui','telegram','api_server') and 'udr_multiagent' not in tools:
                    tools.append('udr_multiagent')
        save_yml(cfg,v)
        soul=home/'SOUL.md'
        if not soul.exists():store(soul,(b/'data/SOUL.md').read_bytes())
        bindings['main' if home.name=='data' else home.name]=str(soul)
    store(identity,dict(schema_version=1,instance_id=str(uuid.uuid4()),agent_id='hermes-bn',profile_bindings=bindings))
    subprocess.run([sys.executable,b/'Identity/identity_store.py','capture','--reason','Neutral profiles at installation'],check=True)
    mem=b/'Memory/settings.json'
    v=read(mem)
    v['source_access']['telegram_owner_ids']=[owner] if owner else []
    store(mem,v)


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('--owner',default='')
    a=p.parse_args()
    configure(a.root,a.owner)
