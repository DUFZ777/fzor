"""One bounded compute child at a time; no arbitrary commands or model/API keys."""
import argparse, multiprocessing, os, sys, time, threading
from pathlib import Path
from protocol import *
from transport import Client,RemoteError
from quota_guard import verify_cap

def child(op,p,conn):
    try: conn.send(compute(op,p))
    finally: conn.close()
def run_part(op,p,timeout):
    ctx=multiprocessing.get_context('spawn'); recv,send=ctx.Pipe(duplex=False); proc=ctx.Process(target=child,args=(op,p,send)); proc.start(); send.close()
    try:
        if not recv.poll(max(0,timeout)): raise TimeoutError('compute timeout')
        return recv.recv()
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

def finish_step(client,g,scope,start):
    # Monotonic time avoids wall-clock skew while computing.
    remain=min(g['lease_seconds']-(time.monotonic()-start),g['expires_at']-time.time())-2
    try:
        if remain<=0: raise TimeoutError('lease has no remaining compute budget')
        result=run_part(g['op'],g['payload'],min(40,remain))
    except (TimeoutError,EOFError,ValueError,OSError):
        try: client.call('/v1/nack',scope,timeout=5)
        except Exception: pass
        return 'nack'
    payload={**scope,'result':result}
    while True:
        try: return client.call('/v1/submit',payload,timeout=55)['status']
        except RemoteError as e:
            if e.code==403: raise
            if e.code not in (429,503): return 'not accepted'
        except (OSError,TimeoutError): pass
        if time.monotonic()-start>=g['lease_seconds']+VERIFY_TTL: return 'ack unknown'
        time.sleep(1)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--once',action='store_true'); p.add_argument('--windows-percent',type=int); a=p.parse_args(); cfg=loads(Path(a.config).read_bytes());
    if cfg.get('consent') is not True or cfg.get('role')!='worker': raise SystemExit('explicit consent and worker identity required')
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
