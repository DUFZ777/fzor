"""Bounded, opt-in parallel compute children; no arbitrary commands or model/API keys."""
import argparse, multiprocessing, os, sys, time, threading
from pathlib import Path
from protocol import *
from transport import Client,RemoteError
from quota_guard import verify_cap,verify_worker_cap,worker_limits
from concurrent.futures import ThreadPoolExecutor

def child(op,p,conn):
    try: conn.send(compute(op,p))
    finally: conn.close()
def run_part(op,p,timeout,cancel=None):
    ctx=multiprocessing.get_context('spawn'); recv,send=ctx.Pipe(duplex=False); proc=ctx.Process(target=child,args=(op,p,send)); proc.start(); send.close()
    try:
        deadline=time.monotonic()+max(0,timeout)
        while True:
            if cancel is not None and cancel.is_set(): raise TimeoutError('compute cancelled')
            left=deadline-time.monotonic()
            if left<=0: raise TimeoutError('compute timeout')
            if recv.poll(min(.1,left)): return recv.recv()
    finally:
        recv.close(); proc.join(.1)
        if proc.is_alive(): proc.terminate(); proc.join(1)
        if proc.is_alive(): proc.kill(); proc.join()

def step(client):
    start=time.monotonic(); env=client.call('/v1/claim',{'contract':CONTRACT},timeout=8)
    if env is None: return 'idle'
    g=client.check_grant(env); scope={k:g[k] for k in ('job','lease','generation')}
    # Heartbeats only describe presence, never renew a lease.
    stop=threading.Event()
    def heart():
        while not stop.wait(10):
            try: client.call('/v1/heartbeat',{'contract':CONTRACT},timeout=5)
            except Exception: pass
    thread=threading.Thread(target=heart,daemon=True); thread.start()
    try: return finish_step(client,g,scope,start)
    finally: stop.set(); thread.join(6)

def finish_step(client,g,scope,start,cancel=None):
    # Monotonic time avoids wall-clock skew while computing.
    remain=min(g['lease_seconds']-(time.monotonic()-start),g['expires_at']-time.time())-2
    try:
        if remain<=0: raise TimeoutError('lease has no remaining compute budget')
        result=run_part(g['op'],g['payload'],min(40,remain)) if cancel is None else run_part(g['op'],g['payload'],min(40,remain),cancel)
    except (TimeoutError,EOFError,ValueError,OSError):
        try: client.call('/v1/nack',scope,timeout=5)
        except Exception: pass
        return 'nack'
    payload={**scope,'result':result}
    while True:
        if cancel is not None and cancel.is_set(): return 'cancelled; lease expires'
        try: return client.call('/v1/submit',payload,timeout=55)['status']
        except RemoteError as e:
            if e.code==403: raise
            if e.code not in (429,503): return 'not accepted'
        except (OSError,TimeoutError): pass
        if time.monotonic()-start>=g['lease_seconds']+VERIFY_TTL: return 'ack unknown'
        time.sleep(1)

class RateGate:
    def __init__(self,interval=.30):
        self.lock=threading.Lock(); self.next=0; self.interval=interval
    def wait(self):
        with self.lock:
            now=time.monotonic(); delay=max(0,self.next-now)
            if delay: time.sleep(delay)
            self.next=time.monotonic()+self.interval

class GatedClient(Client):
    def __init__(self,cfg,gate):
        super().__init__(cfg); self.gate=gate
    def call(self,*args,**kwargs):
        self.gate.wait(); return super().call(*args,**kwargs)

def run_parallel(cfg,slots,capacity,stop=None):
    """One identity, at most slots concurrent leases/children. No new leases on shutdown."""
    stop=stop or threading.Event(); gate=RateGate(); control=GatedClient(cfg,gate)
    next_report=next_claim=0; backoff=1; tasks=set()
    with ThreadPoolExecutor(max_workers=slots,thread_name_prefix='fz-slot') as pool:
        try:
            while not stop.is_set():
                # Check *actual* limits, not the dashboard's preferences, before every claim.
                cap=capacity()
                now=time.monotonic()
                for f in tuple(tasks):
                    if f.done():
                        tasks.remove(f); print(f.result(),flush=True)
                if now>=next_report:
                    try:
                        control.call('/v1/heartbeat',{'contract':CONTRACT},timeout=5)
                        try: control.call('/v1/telemetry',{'contract':CONTRACT,**cap},timeout=5)
                        except RemoteError as e:
                            if e.code==403: raise
                            # Old coordinators may reject modern capacity. Never fake an old capacity.
                        next_report=time.monotonic()+10
                    except RemoteError as e:
                        if e.code==403: raise
                        next_report=time.monotonic()+2
                    except (OSError,ValueError,TimeoutError): next_report=time.monotonic()+2
                if len(tasks)<slots and now>=next_claim and not stop.is_set():
                    start=time.monotonic()
                    try:
                        env=control.call('/v1/claim',{'contract':CONTRACT},timeout=8)
                        if env is None:
                            next_claim=time.monotonic()+1; backoff=1
                        else:
                            g=control.check_grant(env); scope={k:g[k] for k in ('job','lease','generation')}
                            tasks.add(pool.submit(finish_step,GatedClient(cfg,gate),g,scope,start,stop))
                            next_claim=time.monotonic(); backoff=1
                    except RemoteError as e:
                        if e.code==403: raise
                        next_claim=time.monotonic()+backoff; backoff=min(30,backoff*2)
                    except (OSError,ValueError,TimeoutError):
                        next_claim=time.monotonic()+backoff; backoff=min(30,backoff*2)
                stop.wait(.05)
        finally:
            stop.set()

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--once',action='store_true'); p.add_argument('--windows-percent',type=int); p.add_argument('--parallel',type=int,default=1); p.add_argument('--memory-mib',type=int); a=p.parse_args(); cfg=loads(Path(a.config).read_bytes());
    if cfg.get('consent') is not True or cfg.get('role')!='worker': raise SystemExit('explicit consent and worker identity required')
    if not 1<=a.parallel<=16: p.error('parallel slots 1..16')
    modern=a.memory_mib is not None
    if a.parallel>1 and not modern: p.error('explicit --memory-mib and hard resource limits required')
    if modern and a.once: p.error('--once is available in legacy mode only')
    if modern:
        try:
            if os.name=='nt':
                from windows_guard import WindowsGuard
                wg=WindowsGuard(a.windows_percent,slots=a.parallel,memory_mib=a.memory_mib,modern=True)
                capacity=wg.verify
            else:
                if a.windows_percent is not None: raise ValueError('Windows-only option')
                if os.environ.get('FZOR_WORKER_SLOTS')!=str(a.parallel) or os.environ.get('FZOR_WORKER_MEMORY_MIB')!=str(a.memory_mib): raise ValueError('missing explicit resource environment')
                percent=int(os.environ['OROS_CPU_QUOTA_PERCENT'])
                worker_limits(percent,a.parallel,a.memory_mib)
                capacity=lambda:verify_worker_cap(percent,a.parallel,a.memory_mib)
                capacity()
            run_parallel(cfg,a.parallel,capacity)
        except (OSError,ValueError,KeyError,RemoteError) as e:
            print('worker stopped: resource limits or authorization unavailable',file=sys.stderr)
            raise SystemExit(77)
        return
    # systemd workers must demonstrate the cap at runtime, not only in unit text.
    expected=os.environ.get('OROS_CPU_QUOTA_PERCENT')
    if Path(a.config).resolve()==Path('/var/lib/licore-pilot-worker/node.json') or expected is not None:
        try: verify_cap(expected)
        except (OSError,ValueError): raise SystemExit(77)
    guard=None
    if os.name=='nt':
        if a.windows_percent is None: raise SystemExit('Windows requires explicit --windows-percent 1..10')
        from windows_guard import WindowsGuard
        try: guard=WindowsGuard(a.windows_percent)
        except (OSError,ValueError) as e: raise SystemExit('Windows resource guard refused startup: '+str(e))
    elif a.windows_percent is not None: raise SystemExit('Windows option on non-Windows')
    client=Client(cfg); pause=2; next_report=0
    while True:
        try:
            capacity=None
            if guard is not None: capacity=guard.verify()
            elif expected is not None:
                actual=verify_cap(expected)['actual_percent_of_one_cpu']
                capacity={'logical_cpus':os.cpu_count() or 1,'cpu_millicores':int(actual*10)}
        except (OSError,ValueError): raise SystemExit(77)
        if capacity and capacity['cpu_millicores']>0 and time.monotonic()>=next_report:
            try: client.call('/v1/telemetry',{'contract':CONTRACT,**capacity},timeout=5)
            except RemoteError as e:
                if e.code==403: raise SystemExit(77)
                # Older RC3 coordinator does not know this optional route.
            except (OSError,ValueError,TimeoutError): pass
            next_report=time.monotonic()+15
        try: state=step(client); print(state,flush=True); pause=.5 if state=='committed' else 2
        except RemoteError as e:
            if e.code==403: print('worker not authorized; check enrollment, clock or quarantine',file=sys.stderr); raise SystemExit(77)
            pause=min(30,pause*2)
        except (OSError,ValueError,TimeoutError): pause=min(30,pause*2)
        if a.once: return
        time.sleep(pause)
if __name__=='__main__': main()
