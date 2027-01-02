"""Reproducible five-process TLS test; not a WAN or Ubuntu service test."""
import argparse, json, os, secrets, subprocess, sys, tempfile, threading, time
from pathlib import Path
from protocol import *
from coordinator import Coordinator
from transport import Client,make_server
from client import identity
ROOT=Path(__file__).resolve().parent

def _poll_demo(coordinator, campaigns, lost):
    # The final commit can happen during a status request. A 'done' campaign
    # must be checked against a job snapshot taken after that response.
    statuses = tuple(
        client.call('/v1/status', {'id': campaign})['campaigns'][0]
        for client, campaign in campaigns
    )
    with coordinator.read() as db:
        job = db.execute(
            'SELECT state, worker, generation FROM jobs WHERE id = ?', (lost,)
        ).fetchone()
    return statuses, job


def run():
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); cert=d/'tls.crt'; key=d/'tls.key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=LiCore demo','-addext','subjectAltName=IP:127.0.0.1','-addext','basicConstraints=critical,CA:TRUE','-keyout',str(key),'-out',str(cert)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        n=Coordinator(d/'db',key_from(new_key()),lease=5,verify_ttl=10); server=make_server(n,'127.0.0.1',0,str(cert),str(key)); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start(); url='https://127.0.0.1:'+str(server.server_port)
        procs=[]; start=time.monotonic()
        try:
            for id,role in [('r1','requester'),('r2','requester')]+[(f'w{i}','worker') for i in range(1,6)]:
                n.enroll(identity(d/(id+'.json'),id,role,url,n.public,str(cert),consent=role=='worker'))
            c1=Client(loads((d/'r1.json').read_bytes())); c2=Client(loads((d/'r2.json').read_bytes()))
            def create(c,op,params): return c.call('/v1/create',{'op':op,'params':params,'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
            params1={'count':16000,'chunk':1000,'seed':88,'offset':10**15,'spread':50}; params2={'count':16000,'chunk':1000,'seed':123}; a=create(c1,OPS[1],params1); b=create(c2,OPS[2],params2)
            # Worker 1 receives a real signed grant over TLS, then gets killed.
            cmd="from transport import Client; from protocol import *; from pathlib import Path; import sys,time; c=Client(loads(Path(sys.argv[1]).read_bytes())); g=c.check_grant(c.call('/v1/claim',{'contract':CONTRACT})); print(canonical(g).decode(),flush=True); time.sleep(120)"
            p=subprocess.Popen([sys.executable,'-B','-c',cmd,str(d/'w1.json')],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True); procs.append(p)
            line=p.stdout.readline(); assert line,'first worker did not acquire'; g=loads(line); p.kill(); p.wait(5); p.stdout.close(); lost=g['job']; killed=time.monotonic()
            for i in range(2,6):
                p=subprocess.Popen([sys.executable,'-B',str(ROOT/'worker.py'),'--config',str(d/f'w{i}.json')],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); procs.append(p)
            recovered = None
            campaigns = ((c1, a), (c2, b))
            until = time.monotonic() + 70
            while time.monotonic() < until:
                n.reap()
                (out1, out2), job = _poll_demo(n, campaigns, lost)
                if recovered is None and job['state'] == 'committed':
                    recovered = {
                        'seconds_after_kill': round(time.monotonic() - killed, 3),
                        'worker': job['worker'],
                        'generation': job['generation'],
                    }
                if out1['state'] == out2['state'] == 'done':
                    break
                time.sleep(.25)
            else:
                raise TimeoutError('Demo campaigns did not finish within 70 seconds')
            if (not recovered or recovered['worker'] not in {'w2', 'w3', 'w4', 'w5'}
                    or recovered['generation'] <= g['generation']):
                raise AssertionError('Lost fragment was not committed by a replacement worker')
            wall=time.monotonic()-start; checks=[]
            for op,p,s in [(OPS[1],params1,out1),(OPS[2],params2,out2)]:
                local_start=time.monotonic(); ref=reduce(op,[compute(op,x) for x in split(op,p)]); local_ms=(time.monotonic()-local_start)*1000
                m=verify(n.public,s['manifest']); assert m['result']==ref
                checks.append({'op':op,'result':ref,'shards':len(m['shards']),'local_ms':round(local_ms,3),'match':True})
            warm_start=time.monotonic(); warm=create(c1,OPS[1],params1); cached=c1.call('/v1/status',{'id':warm})['campaigns'][0]; warm_ms=(time.monotonic()-warm_start)*1000
            assert cached['state']=='done' and cached['cached']==16
            workers=[r for r in n.admin_status()['nodes'] if r['role']=='worker']; assert sum(r['completed'] for r in workers)==32
            return {'version':VERSION,'test':'five distinct worker processes via localhost HTTPS; worker 1 killed after claim','lease_seconds_test':5,'production_lease_seconds':LEASE,'cold_two_campaigns_wall_ms_including_setup':round(wall*1000,3),'lost_fragment':lost,'recovered':recovered,'checks':checks,'warm_cache_shards':cached['cached'],'warm_create_status_ms':round(warm_ms,3),'workers':[{k:r[k] for k in ('id','completed','failed','bad')} for r in workers],'limitations':'No WAN, no cgroup CPU limit, full exact recompute, no live API, no speedup claim.'}
        finally:
            for p in procs:
                if p.poll() is None: p.terminate()
            for p in procs:
                try: p.wait(3)
                except subprocess.TimeoutExpired: p.kill(); p.wait()
            server.shutdown(); server.server_close(); thread.join(3)
if __name__=='__main__': print(json.dumps(run(),indent=2,ensure_ascii=False))
