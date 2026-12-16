"""One-host, real concurrent child processes; temporary keys/database; no external traffic."""
import argparse, json, os, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
from client import identity
from coordinator import Coordinator
from network_view import fetch
from protocol import OPS,compute,split,reduce,key_from,new_key,loads,verify,secrets
from quota_guard import verify_worker_cap
from transport import Client,make_server

ROOT=Path(__file__).resolve().parent

def run_lab(slots,memory,quota):
    cap=verify_worker_cap(quota,slots,memory)
    with tempfile.TemporaryDirectory(prefix='fz-multicore-') as tmp:
        d=Path(tmp); net=Coordinator(d/'compute.db',key_from(new_key()))
        server=make_server(net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        p=None
        try:
            url=f'http://127.0.0.1:{server.server_port}'
            for id,role in [('lab-requester','requester'),('lab-worker','worker')]:
                net.enroll(identity(d/(id+'.json'),id,role,url,net.public,None,True,role=='worker'))
            net.set_slots('lab-worker',slots)
            c=Client(loads((d/'lab-requester.json').read_bytes()))
            env={**os.environ,'OROS_CPU_QUOTA_PERCENT':str(quota),'FZOR_WORKER_SLOTS':str(slots),'FZOR_WORKER_MEMORY_MIB':str(memory)}
            p=subprocess.Popen([sys.executable,'-B',str(ROOT/'worker.py'),'--config',str(d/'lab-worker.json'),'--parallel',str(slots),'--memory-mib',str(memory)],env=env,start_new_session=True)
            params={'count':max(6,slots*2)*500000,'chunk':500000,'seed':5105}
            expected=reduce(OPS[2],[compute(OPS[2],x) for x in split(OPS[2],params)])
            start=time.monotonic(); cid=c.call('/v1/create',{'op':OPS[2],'params':params,'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
            peak=0; deadline=start+180
            while time.monotonic()<deadline:
                if p.poll() is not None: raise RuntimeError('worker exited before acceptance')
                with net.read() as db:
                    peak=max(peak,db.execute("SELECT count(*) FROM jobs WHERE state IN ('leased','verifying') AND campaign=?",(cid,)).fetchone()[0])
                    camp=db.execute('SELECT state,manifest FROM campaigns WHERE id=?',(cid,)).fetchone()
                if camp['state']=='done': break
                if camp['state']!='active': raise RuntimeError('campaign failed/review')
                time.sleep(.05)
            else: raise RuntimeError('campaign deadline exceeded')
            result=verify(c.public,loads(camp['manifest']))['result']; elapsed=time.monotonic()-start; s=fetch(c)
            if result!=expected or s['workers_online']!=1 or s['verified_worker_fragments']!=len(split(OPS[2],params)) or s['reported_cpu_millicores']<=0: raise RuntimeError('acceptance mismatch')
            if not min(slots,2)<=peak<=slots: raise RuntimeError('parallelism not demonstrated')
            out={'status':'pass','scope':'one-host temporary lab, aggregate cgroup includes coordinator','guard':cap,'workers_online':s['workers_online'],'verified_fragments':s['verified_worker_fragments'],'peak_in_flight_leases':peak,'authorized_slots':s['online_slots_authorized'],'reported_cpu_millicores':s['reported_cpu_millicores'],'reported_memory_mib':s['reported_memory_mib'],'seconds':round(elapsed,3),'exact_result':result}
            print(json.dumps(out,indent=2),flush=True);return out
        finally:
            if p is not None:
                # The dedicated process group contains the worker and its spawn children.
                try: os.killpg(p.pid,signal.SIGTERM)
                except ProcessLookupError: pass
                try: p.wait(8)
                except subprocess.TimeoutExpired: os.killpg(p.pid,signal.SIGKILL);p.wait()
                try: os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError: pass
            server.shutdown(); server.server_close();t.join(5)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--slots',type=int,required=True);a.add_argument('--memory-mib',type=int,required=True);a.add_argument('--cpu-quota',type=int,required=True);v=a.parse_args()
    run_lab(v.slots,v.memory_mib,v.cpu_quota)
