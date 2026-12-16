"""One-PC, loopback-only, temporary FZOR lab. No existing network or keys touched."""
import argparse, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
from client import identity
from coordinator import Coordinator
from network_view import fetch, serve
from protocol import OPS, key_from, new_key, loads, verify, secrets
from transport import Client, make_server

ROOT=Path(__file__).resolve().parent

def run_lab(parent, worker_args, show=True, require_capacity=True):
    with tempfile.TemporaryDirectory(prefix='local-lab-',dir=parent) as tmp:
        d=Path(tmp); net=Coordinator(d/'compute.db',key_from(new_key()))
        server=make_server(net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        worker=None
        try:
            url=f'http://127.0.0.1:{server.server_port}'
            for id,role in [('local-requester','requester'),('local-worker','worker')]:
                net.enroll(identity(d/(id+'.json'),id,role,url,net.public,None,True,role=='worker'))
            c=Client(loads((d/'local-requester.json').read_bytes()))
            worker=subprocess.Popen([sys.executable,'-B',str(ROOT/'worker.py'),'--config',str(d/'local-worker.json'),*worker_args],cwd=ROOT)
            def check_alive():
                if worker.poll() is not None: raise RuntimeError(f'Worker stopped (exit {worker.returncode}); do not bypass resource guard')
            until=time.monotonic()+35
            while True:
                check_alive(); s=fetch(c)
                if s['workers_online']==1 and (not require_capacity or s['reported_cpu_millicores']>0): break
                if time.monotonic()>until: raise RuntimeError('No real worker heartbeat/capacity received')
                time.sleep(.25)
            cid=c.call('/v1/create',{'op':OPS[0],'params':{'limit':10000,'chunk':10000},'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
            until=time.monotonic()+60
            while True:
                check_alive(); net.reap(); a=c.call('/v1/status',{'id':cid})['campaigns'][0]
                if a['state']=='done': break
                if a['state']!='active' or time.monotonic()>until: raise RuntimeError('Local campaign did not complete')
                time.sleep(.25)
            m=verify(c.public,a['manifest']); s=fetch(c)
            if m['campaign']!=cid or m['owner']!=c.id or m['result']!={'prime_count':1229} or s['verified_worker_fragments']!=1: raise RuntimeError('Reference result or commit count mismatch')
            print('LOCAL LAB ONLY: actual worker online; primes <=10000 = 1229; one verified commit.',flush=True)
            if show:
                print('Dashboard is loopback-only, NOT the remote shared network. Ctrl+C stops local lab.',flush=True); serve(c,local_lab=True)
            return s
        finally:
            if worker is not None:
                if worker.poll() is None: worker.terminate()
                try: worker.wait(5)
                except subprocess.TimeoutExpired: worker.kill(); worker.wait(5)
            server.shutdown(); server.server_close(); t.join(5)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--data',required=True); p.add_argument('--percent',type=int,default=10); p.add_argument('--consent',action='store_true'); a=p.parse_args()
    if os.name!='nt' or not a.consent or not 1<=a.percent<=10: p.error('Windows and explicit CPU consent 1..10% required')
    parent=Path(a.data).resolve()
    if not parent.is_dir(): p.error('ACL-protected directory required; use start-local.ps1')
    run_lab(parent,['--windows-percent',str(a.percent)])
if __name__=='__main__': main()
