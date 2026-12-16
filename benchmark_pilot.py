"""Paired cold/warm/local timings, explicit public synthetic jobs; no paid API."""
import argparse,json,math,secrets,statistics,time
from pathlib import Path
from protocol import *
from transport import Client

def summary(xs):
    return {'p50_ms':round(statistics.median(xs),3),'p95_ms':round(sorted(xs)[math.ceil(.95*len(xs))-1],3)}
def campaign(c,op,params,timeout):
    start=time.monotonic(); cid=c.call('/v1/create',{'op':op,'params':params,'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
    try:
        while True:
            r=c.call('/v1/status',{'id':cid})['campaigns'][0]
            if r['state']=='done':
                m=verify(c.public,r['manifest'])
                if (m['campaign'],m['owner'],m['domain'])!=(cid,c.id,CONTRACT): raise ValueError('manifest scope')
                return {'wall_ms':(time.monotonic()-start)*1000,'cached':r['cached'],'shards':len(m['shards']),'result':m['result']}
            if r['state']!='active' or time.monotonic()-start>=timeout: raise RuntimeError('campaign not done: '+cid+' '+r['state'])
            time.sleep(.5)
    except BaseException:
        try: c.call('/v1/stop',{'id':cid},timeout=5)
        except Exception: pass
        raise

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--op',choices=OPS[1:],default=OPS[1]); p.add_argument('--count',type=int,default=16000); p.add_argument('--chunk',type=int,default=1000); p.add_argument('--pairs',type=int,default=30); p.add_argument('--timeout',type=int,default=600); p.add_argument('--public-confirmed',action='store_true'); p.add_argument('--profile-out',help='local-only routing profile, never publish'); a=p.parse_args()
    if not a.public_confirmed: raise SystemExit('explicit public workload consent required')
    if a.profile_out and (a.pairs!=30 or Path(a.profile_out).exists()): p.error('profile requires 30 pairs and a new output file')
    integer(a.pairs,1,30); integer(a.timeout,10,1800); cfg=loads(Path(a.config).read_bytes());
    if cfg.get('role')!='requester': raise ValueError('requester only')
    c=Client(cfg); rows=[]
    from route_compute import context, shape, target
    ctx=context()
    for i in range(a.pairs):
        params={'count':a.count,'chunk':a.chunk,'seed':secrets.randbits(64),**({'offset':10**15,'spread':50} if a.op==OPS[1] else {})}; parts=split(a.op,params)
        t=time.monotonic(); cpu=time.process_time(); ref=reduce(a.op,[compute(a.op,x) for x in parts]); local=(time.monotonic()-t)*1000; cpu=(time.process_time()-cpu)*1000
        cold=campaign(c,a.op,params,a.timeout); warm=campaign(c,a.op,params,a.timeout)
        if cold['result']!=ref or warm['result']!=ref or cold['cached']!=0 or warm['cached']!=len(parts): raise RuntimeError('result or cache state mismatch')
        rows.append({'seed':params['seed'],'local_ms':local,'local_cpu_ms':cpu,'cold_ms':cold['wall_ms'],'warm_ms':warm['wall_ms'],'shards':len(parts),'cold_cached':cold['cached'],'warm_cached':warm['cached']}); print('pair '+str(i+1)+'/'+str(a.pairs),file=__import__('sys').stderr,flush=True)
    if a.profile_out:
        if a.pairs!=30: raise ValueError('routing profile requires exactly 30 pairs')
        if ctx!=context(): raise ValueError('resource context changed during benchmark')
        from client import write_secret
        write_secret(a.profile_out,{'version':VERSION,'contract':CONTRACT,'context':ctx,'target':target(cfg),'shape':shape(a.op,params),'measured_at':int(time.time()),'pairs':rows})
    print(json.dumps({'version':VERSION,'op':a.op,'count':a.count,'chunk':a.chunk,'pairs':rows,'summary':{k:summary([r[k] for r in rows]) for k in ('local_ms','cold_ms','warm_ms')},'limitations':'Includes polling delay. Worker/coordinator CPU, traffic and NACK must be collected separately. Run local requester baseline on S1 under matching CPUQuota. No speedup assumption.'},indent=2))
if __name__=='__main__':main()
