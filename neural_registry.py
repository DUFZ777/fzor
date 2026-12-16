"""Offline, pinned, signed manifests for the bounded toy neural lab. Not a WAN loader."""
import hashlib, re, stat
from pathlib import Path
from protocol import canonical, fields, integer, loads, sign, verify

DOMAIN='fzor-tiny-neural-v1'
STAGES=('embedding','block0','block1','head')
MAX_SHARD=1024*1024
CONFIG={'vocab':16,'width':32,'context':12,'layers':2,'heads':4,'ffn':64}

def read_bounded(path,limit):
    p=Path(path)
    if p.is_symlink() or not stat.S_ISREG(p.stat().st_mode): raise ValueError('regular non-symlink file required')
    with p.open('rb') as f: raw=f.read(limit+1)
    if len(raw)>limit: raise ValueError('file exceeds limit')
    return raw

def digest(raw): return hashlib.sha256(raw).hexdigest()

def validate_manifest(m):
    fields(m,'domain architecture config files')
    if m['domain']!=DOMAIN or m['architecture']!='tiny-causal-transformer-v1' or canonical(m['config'])!=canonical(CONFIG): raise ValueError('unsupported neural contract')
    if not isinstance(m['files'],list) or len(m['files'])!=len(STAGES): raise ValueError('stage count')
    for stage,f in zip(STAGES,m['files']):
        fields(f,'stage file bytes sha256')
        if f['stage']!=stage or f['file']!=stage+'.safetensors': raise ValueError('stage path')
        integer(f['bytes'],1,MAX_SHARD)
        if not isinstance(f['sha256'],str) or not re.fullmatch('[a-f0-9]{64}',f['sha256']): raise ValueError('digest')
    return m

def create_manifest(root,key):
    files=[]
    for stage in STAGES:
        name=stage+'.safetensors'; raw=read_bounded(Path(root)/name,MAX_SHARD)
        files.append({'stage':stage,'file':name,'bytes':len(raw),'sha256':digest(raw)})
    return sign(key,validate_manifest({'domain':DOMAIN,'architecture':'tiny-causal-transformer-v1','config':CONFIG,'files':files}))

def load_manifest(root,public,expected_digest):
    raw=read_bounded(Path(root)/'manifest.json',16384)
    if digest(raw)!=expected_digest: raise ValueError('manifest pin mismatch')
    return validate_manifest(verify(public,loads(raw)))

def load_shard(root,m,stage):
    validate_manifest(m)
    if stage not in STAGES: raise ValueError('unknown stage')
    f=m['files'][STAGES.index(stage)]
    raw=read_bounded(Path(root)/f['file'],f['bytes'])
    if len(raw)!=f['bytes'] or digest(raw)!=f['sha256']: raise ValueError('weight integrity failure')
    return raw
