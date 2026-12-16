"""Requester CLI. Public numeric tasks only; private data and LLM text excluded."""
import argparse, json, os, time
from pathlib import Path
from protocol import *
from transport import Client

def write_secret(path,obj):
    path=Path(path); path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'wb') as f: f.write(canonical(obj)+b'\n'); f.flush(); os.fsync(f.fileno())
def identity(path,id,role,url,public,ca,allow_http=False,consent=False):
    private=new_key(); k=key_from(private)
    cfg={'id':id,'role':role,'url':url,'coordinator_public':public,'ca':ca,'allow_loopback_http':allow_http,'private':private,'consent':consent}
    Client(cfg); write_secret(path,cfg); return {'id':id,'role':role,'public':pub(k)}
def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); s=p.add_subparsers(dest='cmd',required=True)
    q=s.add_parser('init'); q.add_argument('--id',required=True); q.add_argument('--role',choices=['worker','requester'],required=True); q.add_argument('--url',required=True); q.add_argument('--public',required=True); q.add_argument('--ca'); q.add_argument('--allow-loopback-http',action='store_true'); q.add_argument('--consent',action='store_true')
    q=s.add_parser('create'); q.add_argument('op',choices=OPS); q.add_argument('params'); q.add_argument('--public-confirmed',action='store_true'); q.add_argument('--request-id',default=None)
    q=s.add_parser('status'); q.add_argument('id',nargs='?'); q=s.add_parser('wait'); q.add_argument('id'); q.add_argument('--timeout',type=int,default=600); q=s.add_parser('stop'); q.add_argument('id'); a=p.parse_args()
    if a.cmd=='init': out=identity(a.config,a.id,a.role,a.url,a.public,a.ca,a.allow_loopback_http,a.consent)
    else:
        c=Client(loads(Path(a.config).read_bytes()))
        if a.cmd=='create':
            if not a.public_confirmed: raise SystemExit('explicit --public-confirmed required')
            rid=a.request_id or secrets.token_hex(16); print('request_id='+rid,file=__import__('sys').stderr,flush=True)
            out=c.call('/v1/create',{'op':a.op,'params':loads(a.params),'public_confirmed':True,'request_id':rid})
        elif a.cmd=='stop': out=c.call('/v1/stop',{'id':a.id})
        else:
            until=time.monotonic()+(a.timeout if a.cmd=='wait' else 0)
            while True:
                out=c.call('/v1/status',{'id':a.id}); camps=out['campaigns']
                for camp in camps:
                    if camp['manifest']:
                        m=verify(c.public,camp['manifest']);
                        if m['campaign']!=camp['id'] or m['owner']!=c.id or m['domain']!=CONTRACT: raise ValueError('manifest scope')
                if a.cmd=='status' or not camps or camps[0]['state']!='active' or time.monotonic()>=until: break
                time.sleep(2)
    print(json.dumps(out,indent=2,ensure_ascii=False))
if __name__=='__main__': main()
