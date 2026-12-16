"""Measure same-contract shards under the operator's actual CPUQuota; never submits jobs."""
import argparse,json,math,statistics,time
from protocol import *
def main():
    p=argparse.ArgumentParser(); p.add_argument('--repeats',type=int,default=5); p.add_argument('--max-chunk',type=int,default=100000); a=p.parse_args()
    integer(a.repeats,1,30); integer(a.max_chunk,1000,1000000); rows=[]
    for op in OPS:
        for n in sorted(set([1000,a.max_chunk]+[v for v in (10000,100000) if v<=a.max_chunk])):
            part={'lo':2,'hi':n+2} if op==OPS[0] else {'lo':0,'hi':n,'seed':88,**({'offset':10**15,'spread':50} if op==OPS[1] else {})}
            walls=[]; cpus=[]
            for i in range(a.repeats):
                t=time.monotonic(); cpu=time.process_time(); compute(op,part); walls.append(time.monotonic()-t); cpus.append(time.process_time()-cpu)
            rows.append({'op':op,'chunk':n,'repeats':a.repeats,'wall_p50_s':statistics.median(walls),'wall_p95_s':sorted(walls)[math.ceil(.95*len(walls))-1],'cpu_p50_s':statistics.median(cpus),'within_20s_margin':max(walls)<20})
    print(json.dumps({'version':VERSION,'warning':'Use actual systemd CPUQuota; small sample p95 is descriptive; choose largest common safe shard size across all workers, leave margin for spawn/network.','rows':rows},indent=2))
if __name__=='__main__':main()
