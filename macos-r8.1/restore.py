"""Fetch the self-contained public r8 archive. Each part is verified before use."""
from pathlib import Path
import argparse, hashlib, json, os, shutil, subprocess, urllib.parse
from setup_macos import sha, check, safe
EXPECTED='ff3d89a4f78b807bffeea9eea10c274e48103ee18a67a53f6b569c7bba262b5f'


def publish(tmp, final):
    # Atomic publication without overwriting existing files. Drop only our temporary link.
    os.link(tmp,final)
    tmp.unlink()


def fetch(url, path, item):
    temp=path.with_suffix(path.suffix+'.download')
    check(not temp.is_symlink(),'Unexpected symlink')
    if temp.exists():
        info=temp.stat()
        check(temp.is_file() and info.st_uid==os.getuid() and info.st_nlink==1
              and info.st_size<=item['bytes'],'Invalid partial file')
    if not temp.exists() or temp.stat().st_size<item['bytes']:
        subprocess.run(['/usr/bin/curl','-q','--fail','--show-error','--location','--proto','=https',
            '--proto-redir','=https','--retry','3','--retry-delay','3','--connect-timeout','35',
            '--speed-limit','4096','--speed-time','120','--continue-at','-','--output',temp,url],check=True)
    check(temp.stat().st_size==item['bytes'] and sha(temp)==item['sha256'],'Check failed, keep partial and use a clean folder')
    publish(temp,path)


def main():
    os.umask(0o077)
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--parts-dir',type=Path,required=True)
    a.add_argument('--output-dir',type=Path,required=True)
    a.add_argument('--download',action='store_true')
    opts=a.parse_args()
    meta=Path(__file__).resolve().with_name('recovery-set.json')
    check(sha(meta)==EXPECTED,'Unknown manifest')
    bundle=json.loads(meta.read_text())
    item,=bundle['archives']
    check(item['role']=='complete' and len(item['parts'])==33 and bundle['mode']=='new-user','Wrong archive')
    archive=item['archive']
    folder=opts.parts_dir/'complete'
    for p in (folder,opts.output_dir):
        p.mkdir(mode=0o700,parents=True,exist_ok=True)
        check(p.is_absolute() and p.resolve()==p and p.stat().st_uid==os.getuid(),'Private absolute directory required')
    dest=safe(opts.output_dir/archive['name'],opts.output_dir)
    if dest.exists():
        check(dest.stat().st_size==archive['bytes'] and sha(dest)==archive['sha256'],'Existing output differs')
        print('Already verified',dest)
        return
    total=0
    for i,part in enumerate(item['parts'],1):
        check(i==part['index'] and part['offset']==total and Path(part['name']).name==part['name'],'Wrong part order')
        path=safe(folder/part['name'],folder)
        if not path.exists() and opts.download:
            url='https://github.com/'+item['repository']+'/releases/download/'+item['tag']+'/'+urllib.parse.quote(part['name'])
            fetch(url,path,part)
        else:check(path.is_file() and path.stat().st_size==part['bytes'] and sha(path)==part['sha256'],'Missing or damaged '+path.name)
        total+=part['bytes']
        print('Verified',i,'of',len(item['parts']),flush=True)
    check(total==archive['bytes'],'Wrong full size')
    temp=dest.with_suffix(dest.suffix+'.partial')
    h=hashlib.sha256()
    with temp.open('xb') as dst:
        for part in item['parts']:
            with (folder/part['name']).open('rb') as src:
                for chunk in iter(lambda:src.read(4*1024*1024),b''):
                    dst.write(chunk)
                    h.update(chunk)
        dst.flush()
        os.fsync(dst.fileno())
    check(h.hexdigest()==archive['sha256'],'Assembled file differs')
    publish(temp,dest)
    print('Verified',dest)


if __name__=='__main__':main()
