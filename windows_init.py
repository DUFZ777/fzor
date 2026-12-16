"""Generate private keys only in the local, operator-protected Windows directory."""
import argparse,hashlib,re,shutil
from pathlib import Path
from protocol import loads,fields,Ed25519PublicKey,unb
from client import identity
from personal import Personal

def checked(path,digest):
    p=Path(path); raw=p.read_bytes()
    if not re.fullmatch('[a-fA-F0-9]{64}',digest) or hashlib.sha256(raw).hexdigest()!=digest.lower(): raise ValueError('fingerprint mismatch')
    return raw

def init(data,id,url,ca,ca_sha,public,public_sha,consent=False):
    data=Path(data).resolve()
    if not re.fullmatch('[A-Za-z0-9_-]{1,32}',id): raise ValueError('invalid identifier')
    if not data.is_dir() or any(data.iterdir()): raise ValueError('new empty ACL-protected directory required')
    ca_bytes=checked(ca,ca_sha); obj=loads(checked(public,public_sha)); pk=obj['public']; Ed25519PublicKey.from_public_bytes(unb(pk))
    (data/'ca.crt').write_bytes(ca_bytes)
    import json
    Personal.init(data/'personal')
    for role,config in [('requester',data/'personal'/'requester.json')]+([('worker',data/'worker'/'node.json')] if consent else []):
        value=identity(config,id+'-'+role,role,url,pk,str(data/'ca.crt'),False,role=='worker')
        f=data/(id+'-'+role+'.public.json'); f.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8'); print(str(f),hashlib.sha256(f.read_bytes()).hexdigest())

def main():
    p=argparse.ArgumentParser(); p.add_argument('--data',required=True); p.add_argument('--id',required=True); p.add_argument('--url',required=True); p.add_argument('--ca',required=True); p.add_argument('--ca-sha',required=True); p.add_argument('--public',required=True); p.add_argument('--public-sha',required=True); p.add_argument('--consent',action='store_true'); a=p.parse_args(); init(a.data,a.id,a.url,a.ca,a.ca_sha,a.public,a.public_sha,a.consent)
if __name__=='__main__': main()
