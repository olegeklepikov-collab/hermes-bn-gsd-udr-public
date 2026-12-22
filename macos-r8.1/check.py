"""Local installation integrity and optional live registration. No model call."""
import argparse, json, os, subprocess, sys
from pathlib import Path
from setup_macos import check, read, sha, clean_env, GS, MEM
import yaml


def verify_files(base, expected, root):
    for name,value in expected.items():
        path=base/name
        check(not path.is_symlink() and path.resolve(strict=True).is_relative_to(root)
              and sha(path)==value,'Changed or missing file '+str(path))
    return len(expected)


def registration(b,home):
    os.environ.update(HERMES_HOME=str(home),HERMES_SHARED_AUTH_DIR=str(b/'data/shared'),HERMES_BN_ROOT=str(b))
    sys.path.insert(0,str(b/'hermes-agent'))
    from hermes_cli.plugins import discover_plugins
    from hermes_cli import execution_control as ec
    from hermes_constants import get_hermes_home
    discover_plugins()
    check(get_hermes_home().resolve()==home,'Wrong active profile')
    required=read(home/'execution-controls.json')['required']
    for kind,names in required.items():
        for name in names:
            check((str(home),kind,name) in ec._callbacks,'Missing '+kind+' '+name+' for '+home.name)
    print('Registered',home.name,sum(len(v) for v in required.values()),flush=True)


def run(root, connected=False):
    check(root.resolve()==root and read(root/'deployment/r8.1-state.json')['root']==str(root),'Wrong or relocated tree')
    b=root/'runtime/Hermes BN'
    u=root/'runtime/Hermes UDR'
    g=b/GS
    kit=root/'install-support/repair-r8/code'
    check((root/'deployment/FINALIZED.json').is_file(),'Complete fresh preparation first')
    sys.path[:0]=[str(g),str(kit)]
    from bn_gsd.tool_policy import ToolPolicy, transport_digest
    from foundation_setup import verify_pair
    pair=verify_pair(u)
    result={'signed_pair':{k:x['version'] for k,x in pair.items()},'profiles':{},'connected_check':connected}
    stamp=read(b/'hermes-agent/install-stamp.json')
    core_json=read(g/'release/core-manifest.json')
    check(stamp['commit']==core_json['hermes_commit'] and stamp['baseVersion']=='0.22.2' and
          stamp['updateMechanism']=='external' and stamp['dirty'],'Wrong base stamp')
    check((u/'software/R-runtime').resolve()==root/'ru','Wrong UDR R')
    check(read(b/'Memory/settings.json')['openrouter_key_file']==str(u/'state/authority/openrouter.key'),'Wrong embedding key path')
    result['core']=verify_files(b/'hermes-agent',read(g/'release/core-manifest.json')['files'],root)
    result['memory']=verify_files(b/MEM,read(b/MEM/'manifest.json'),root)
    bridge=u/'operator/bn-bridge'
    result['bridge']=verify_files(bridge,read(bridge/'source-manifest.json'),root)
    bead=read(u/'state/adapters/beads-runtime.json')
    check(Path(bead['executable'])==u/'software/bin/bd' and sha(Path(bead['executable']))==bead['sha256'],'Wrong UDR Beads')
    env=clean_env()
    for prefix in [b/'hermes-agent/venv',b/'DocumentRuntime/venv',b/'Dolt/runtime',b/'ASReview/runtime',b/'Cognee/software/venv',u/'software/observability/phoenix-venv',u/'software/hermes/.venv',u/'software/zvec',
                   u/'software/foundation-graph',u/'software/graphiti/mcp_server/.venv',u/'software/serena',u/'software/mirage/.venv']:
        py=prefix/'bin/python'
        check(py.resolve(strict=True).is_relative_to(root),'Wrong interpreter '+str(py))
        out=subprocess.check_output([py,'-I','-B','-c','import json,sys;print(json.dumps([sys.prefix,sys.base_prefix]))'],text=True,env=env)
        prefix_value,base=json.loads(out)
        check(Path(prefix_value).resolve()==prefix and Path(base).resolve().is_relative_to(root),'Invalid environment '+str(py))
    for home in (b/'data',b/'data/profiles/bn-gsd-only',b/'data/profiles/bn-udr-only'):
        v=yaml.safe_load((home/'config.yaml').read_text())
        required=read(home/'execution-controls.json')['required']
        names={'bn-common-memory'}
        if home.name!='bn-udr-only':names.add('bn-gsd')
        if home.name!='bn-gsd-only':names.add('bn-udr-host')
        check(set(required)=={'tool','tool_result','llm','auxiliary'} and all(set(x)==names for x in required.values()),'Controller mismatch '+home.name)
        check(v.get('execution_controls_required') is True,'Mandatory controls missing')
        m=v['mcp_servers']
        entries=v['plugins']['entries']
        check('bn-work-status' in v['plugins']['enabled'] and entries['bn-work-status']['enabled'],'Status plugin disabled')
        check(m['context']['command']==str(b/'hermes-agent/venv/bin/python') and m['context']['args']==[
             str(b/MEM/'bn_memory/server.py'),str(b/'Memory/settings.json')],'Context path mismatch')
        if 'bn-udr-host' in names:
            check(m['udr']['command']==str(bridge/'serve') and entries['bn-udr-host']['settings']['udr_root']==str(u),'Bridge mismatch')
        else:check('udr' not in m and 'bn-udr-host' not in entries,'UDR in GSD-only')
        row={'controllers':sorted(names),'mcp_defined':len(m),'mcp_enabled':sum(bool(x.get('enabled',True)) for x in m.values())}
        if 'bn-gsd' in names:
            settings=read(Path(entries['bn-gsd']['settings']['settings_file']))
            check(set(settings.get('config_execution_bindings_sha256',{}))=={str(home/'config.yaml')},'Unbound profile')
            policy=ToolPolicy(settings).policy['entries']
            check(len(policy)==(443 if home.name=='bn-gsd-only' else 448),'Tool policy incomplete')
            for name in m:
                check(transport_digest(m[name])==settings['mcp_transport_digests'][name],'Unapproved transport '+name)
            row.update(tool_rules=len(policy),pins=len(settings['local_adapter_sha256']))
        else:check('bn-gsd' not in entries,'GSD in UDR-only')
        if connected:
            check(all(entries[n].get('enabled') and n not in v['plugins']['disabled'] for n in names),'Disabled controller '+home.name)
            check(m['context']['enabled'] and ('udr' not in m or m['udr']['enabled']),'Disabled local transport')
            subprocess.run([sys.executable,'-B',__file__,root,'--register',home],cwd=b/'workspace',env=env,check=True,timeout=180)
        result['profiles'][home.name]=row
    if connected:
        from foundation_setup import verify
        from foundation_setup import describe
        check(not describe(u)['missing'],'Local service unavailable or ownership mismatch')
        health=verify(u)
        check(health['status']=='healthy','Foundation is not healthy')
        result['foundation']=health['status']
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('--connected',action='store_true')
    p.add_argument('--register',type=Path,help=argparse.SUPPRESS)
    a=p.parse_args()
    if a.register:registration(a.root/'runtime/Hermes BN',a.register)
    else:run(a.root,a.connected)
