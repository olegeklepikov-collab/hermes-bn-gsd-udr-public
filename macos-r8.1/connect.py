"""Prepare or verify Foundation and submit the existing bounded profile connection plan."""
from pathlib import Path
import argparse, json, os, sys, subprocess
from setup_macos import read, check, clean_env, store


def main():
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    r=a.root
    b=r/'runtime/Hermes BN'
    u=r/'runtime/Hermes UDR'
    f=r/'install-support/repair-r8/code'
    cli=b/'hermes-agent/venv/bin/python'
    check(r.resolve()==r and read(r/'deployment/r8.1-state.json')['status']=='prepared','Fresh prepared installation required')
    check(read(r/'deployment/r8.1-state.json')['root']==str(r),'Relocation not supported')
    os.umask(0o077)
    env=clean_env()
    env.update(HERMES_HOME=str(b/'data'),HERMES_SHARED_AUTH_DIR=str(b/'data/shared'),HERMES_BN_ROOT=str(b))
    def run(*args,quiet=False):
        out=subprocess.run([cli,'-B',*args],env=env,cwd=r,check=True,stdout=subprocess.PIPE if quiet else None,text=True)
        if quiet:return json.loads(out.stdout)
    setup=[f/'foundation_setup.py','--udr-root',u]
    run(Path(__file__).with_name('check.py'),r,quiet=True)
    path=r/'deployment/connection-r8.1.json'
    if not a.apply:
        run(*setup)
        print('Plan only. Establish the seven Foundation checks, then enable the required local plugins, context and UDR in their profiles.')
        return
    check((u/'state/authority/neo4j.password').is_file() and read(b/'Dolt/config/credentials.json')['initialized'] is True,
          'Start and initialize owned services first')
    run(*setup,'--apply')
    health=run(*setup,'--verify',quiet=True)
    check(health['status']=='healthy','Foundation not ready')
    print('Verified:',', '.join(health['components']),flush=True)
    if not path.exists():
        cmd=[f/'repair.py','--bn-root',b,'--udr-root',u,'--connect','--profiles-only']
        plan=run(*cmd,quiet=True)
        receipt=run(*cmd,'--apply','--expected-plan-sha256',plan['plan_sha256'],quiet=True)
        check(receipt['status']=='applied','Profile connection not confirmed')
        store(path,receipt)
    run(Path(__file__).with_name('check.py'),r,'--connected')
    print('Local connection verified. Application receipt:',read(path)['application'])


if __name__=='__main__':main()
