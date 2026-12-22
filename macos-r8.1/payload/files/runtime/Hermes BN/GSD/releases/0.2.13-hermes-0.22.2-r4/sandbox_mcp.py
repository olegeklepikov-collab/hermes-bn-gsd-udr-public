#!/usr/bin/env python3
"""Launch only the installed local R adapter under the same mandatory OS sandbox."""
from pathlib import Path
import argparse,json,os,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bn_gsd.sandbox import profile,environment
p=argparse.ArgumentParser();p.add_argument('--settings',required=True);a=p.parse_args();settings=json.loads(Path(a.settings).read_text())
from hermes_constants import get_hermes_home
root=Path(settings['runtime_root']); command=Path(settings.get('r_native_home',str(Path(settings['r_runtime'])/'env/lib/R')))/'bin/Rscript'
# A stdio child does not inherit the host plugin's Python imports.
import hashlib
cfg=root/'Memory/settings.json'
if settings.get('source_access_config'):
    if (str(cfg)!=settings['source_access_config'] or cfg.is_symlink() or
        settings['local_adapter_sha256'].get(str(cfg))!=hashlib.sha256(cfg.read_bytes()).hexdigest()):
        raise PermissionError('memory_settings_not_admitted')
    package=Path(json.loads(cfg.read_text())['package_root'])
    if package.resolve() != root/'Memory/releases/1.4.2':raise PermissionError('unexpected_memory_package')
    for n in ('__init__.py','source_access.py'):
        f=package/'bn_memory'/n
        if f.is_symlink() or settings['local_adapter_sha256'].get(str(f))!=hashlib.sha256(f.read_bytes()).hexdigest():
            raise PermissionError('source_reader_not_admitted')
    sys.path.insert(0,str(package))
os.chdir(settings['workspace'])
os.execve('/usr/bin/sandbox-exec',['sandbox-exec','-p',profile(settings),str(command),'--vanilla',str(root/'R/scripts/server.R')],environment(settings))
