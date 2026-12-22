"""Tests use temporary data only. No network and no model authorization."""
import os,sys,json,hashlib
from pathlib import Path
import pytest
KIT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(KIT))
import setup_macos as s
import restore
sys.path.insert(0,str(KIT/'payload/files/runtime/Hermes UDR/operator'))
import openrouter_bn as e


def test_integrity():
    assert s.sha(KIT/'recovery-set.json')==restore.EXPECTED
    data=s.read(KIT/'recovery-set.json')['archives'][0]
    offset=0
    for i,row in enumerate(data['parts'],1):
        assert row['index']==i and row['offset']==offset
        offset+=row['bytes']
    assert len(data['parts'])==33 and offset==data['archive']['bytes']==18371819515
    edits=s.read(KIT/'payload/changes.json')
    assert {row['path'] for row in edits}=={str(p.relative_to(KIT/'payload/files')) for p in (KIT/'payload/files').rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    for row in edits:
        p=KIT/'payload/files'/row['path']
        assert not p.is_symlink() and s.sha(p)==row['new']


def test_match_both_routes():
    mem=KIT/'payload/files/runtime/Hermes BN'/s.MEM/'bn_memory/openrouter_bn.py'
    assert mem.read_bytes()==Path(e.__file__).read_bytes()


def test_ports(tmp_path):
    a=s.ports_for(tmp_path,-12000)
    assert len(set(a.values()))==len(a) and a['iii']==50434 and a['viewer']==a['rest']+2
    with pytest.raises(ValueError):s.ports_for(tmp_path,10000)


def test_secret(tmp_path):
    key=tmp_path/'key'
    s.store(key,'test-only')
    assert e.secret(key)=='test-only'
    link=tmp_path/'link'
    link.symlink_to(key)
    with pytest.raises(OSError):e.secret(link)
    key.chmod(0o644)
    with pytest.raises(PermissionError):e.secret(key)


def test_does_not_follow(tmp_path):
    a=tmp_path/'a'
    a.mkdir()
    b=tmp_path/'b'
    b.symlink_to(a)
    with pytest.raises(ValueError):s.safe(b/'bad',tmp_path)
    with pytest.raises(ValueError):s.safe(tmp_path/'..'/'bad',tmp_path)
    with pytest.raises(ValueError):s.store(b,'bad')


def test_vector_order():
    rows=[dict(index=i,embedding=[1.0]*1024) for i in (1,0)]
    assert e.validate(dict(model=e.MODEL,data=rows),2)['data']==rows[::-1]


@pytest.mark.parametrize('bad',[None,[],[1]*1023,[False]*1024,[0]*1024,[float('nan')]*1024,[1]*1025])
def test_reject_vector(bad):
    with pytest.raises(ValueError):e.validate(dict(model=e.MODEL,data=[dict(index=0,embedding=bad)]),1)


@pytest.mark.parametrize('index',[True,0,2,-1])
def test_reject_index(index):
    data=[{'index':i,'embedding':[1.]*1024} for i in (0,index)]
    with pytest.raises(ValueError):e.validate(dict(model=e.MODEL,data=data),2)


def test_wrong_model():
    with pytest.raises(ValueError):e.validate({'model':'unapproved','data':[{'index':0,'embedding':[1.]*1024}]},1)


def test_credential_free(tmp_path):
    from access import ask
    if sys.stdin.isatty():pytest.skip('No interactive prompts in test')
    with pytest.raises(ValueError):ask('never saved')


def test_cache_and_route_separation(tmp_path,monkeypatch):
    sys.path.insert(0,str(Path(os.environ['HERMES_BN_ROOT'])/s.MEM))
    from bn_memory.store import Store
    from bn_memory.embeddings import Embeddings
    from bn_memory import openrouter_bn as transport
    cfg={'embedding_provider':'openrouter','openrouter_key_file':'unavailable','state_root':str(tmp_path/'mem')}
    db=Store(tmp_path/'mem',cfg)
    db.initialize()
    calls=[]
    def fake(texts,purpose,key):
        calls.append((len(texts),purpose))
        return {'usage':None,'data':[dict(index=i,embedding=[1.0]+[0.0]*1023) for i in range(len(texts))]}
    monkeypatch.setattr(transport,'submit',fake)
    worker=Embeddings(db,cfg)
    for purpose in ['document','document','query']:
        assert len(worker.many(['один','один','два'],purpose))==3
    assert calls==[(2,'document'),(2,'query')]
    with db.db() as c:
        assert c.execute('select count(*) from vectors').fetchone()[0]==4
