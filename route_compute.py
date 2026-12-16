"""Conservative local-first routing for the three bounded mathematical contracts.
No free-form LLM plans, private data export, provider calls or implicit network fallback.
"""
import argparse, hashlib, json, math, os, time
from pathlib import Path
from protocol import OPS, VERSION, CONTRACT, split, reduce, compute, loads
from benchmark_pilot import campaign, summary
from probe import probe, read

MAX_PROFILE_AGE=24*3600

def context():
    p=probe()
    # Local-only fingerprint. Do not publish raw profiles. No credentials in context.
    machine=read('/etc/machine-id')
    return {'machine':hashlib.sha256(machine.encode()).hexdigest() if machine else None,
            'platform':p['platform'],'logical_cpus':p['logical_cpus'],'effective_cpus':p['effective_cpus']}

def shape(op,params):
    # Seed varies between independent cold measurements; all other parameters must match.
    return {'op':op,'params':{k:v for k,v in params.items() if k!='seed'}}

def target(cfg):
    if cfg.get('role')!='requester': raise ValueError('requester only')
    from protocol import sha
    return sha({k:cfg[k] for k in ('url','coordinator_public','id')})

def decide(op,params,profile=None,ctx=None,now=None,network_allowed=False,network_target=None):
    split(op,params)
    if not network_allowed: return 'local','network not explicitly permitted'
    if not profile: return 'local','no matching benchmark evidence'
    now=time.time() if now is None else now
    ctx=context() if ctx is None else ctx
    try:
        if not network_target or profile['target']!=network_target or not ctx.get('machine') or profile['version']!=VERSION or profile['contract']!=CONTRACT or profile['context']!=ctx or profile['shape']!=shape(op,params):
            return 'local','benchmark environment or workload differs'
        age=now-profile['measured_at']
        if not 0<=age<=MAX_PROFILE_AGE: return 'local','benchmark is stale or future-dated'
        rows=profile['pairs']; n=len(split(op,params))
        if len(rows)!=30 or len({r['seed'] for r in rows})!=30: return 'local','30 independent pairs required'
        for r in rows:
            if r['shards']!=n or r['cold_cached']!=0 or r['warm_cached']!=n: return 'local','invalid cache state in evidence'
            for k in ('local_ms','cold_ms','warm_ms'):
                if type(r[k]) not in (int,float) or not math.isfinite(r[k]) or r[k]<=0: return 'local','invalid timings'
        local=summary([r['local_ms'] for r in rows])['p95_ms']; cold=summary([r['cold_ms'] for r in rows])['p95_ms']
        if cold<.8*local: return 'shared','measured cold p95 beats local by more than 20%'
        return 'local','cold network did not clear the 20% margin'
    except (TypeError,KeyError,ValueError,OverflowError,AttributeError): return 'local','invalid benchmark evidence'

def main():
    p=argparse.ArgumentParser(); p.add_argument('op',choices=OPS); p.add_argument('params'); p.add_argument('--mode',choices=('auto','local','shared'),default='auto'); p.add_argument('--profile'); p.add_argument('--config'); p.add_argument('--public-confirmed',action='store_true'); p.add_argument('--dry-run',action='store_true'); p.add_argument('--timeout',type=int,default=600); a=p.parse_args()
    if not 10<=a.timeout<=1800: p.error('timeout 10..1800 seconds')
    params=loads(a.params); parts=split(a.op,params); profile=None
    if a.profile:
        try: profile=loads(Path(a.profile).read_bytes())
        except (OSError,ValueError): profile=None
    allowed=bool(a.config and a.public_confirmed)
    if a.mode=='shared' and not allowed: p.error('shared mode requires --config and --public-confirmed')
    if a.mode=='auto':
        network_target=None
        if allowed and profile:
            try: network_target=target(loads(Path(a.config).read_bytes()))
            except (OSError,ValueError,TypeError,KeyError,AttributeError): pass
        mode,reason=decide(a.op,params,profile,network_allowed=allowed,network_target=network_target)
    else: mode,reason=a.mode,'explicit operator choice'
    out={'version':VERSION,'contract':CONTRACT,'op':a.op,'route':mode,'reason':reason,'shards':len(parts)}
    if not a.dry_run:
        if mode=='local':
            t=time.monotonic(); cpu=time.process_time(); out['result']=reduce(a.op,[compute(a.op,x) for x in parts]); out['wall_ms']=(time.monotonic()-t)*1000; out['cpu_ms']=(time.process_time()-cpu)*1000
        else:
            from transport import Client
            cfg=loads(Path(a.config).read_bytes())
            if cfg.get('role')!='requester': raise ValueError('requester only')
            out.update(campaign(Client(cfg),a.op,params,a.timeout))
    print(json.dumps(out,indent=2))
if __name__=='__main__': main()
