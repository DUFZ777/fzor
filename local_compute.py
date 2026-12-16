"""Local control baseline; same versioned operations as the collective queue."""
import argparse,json,time
from protocol import *
def main():
    p=argparse.ArgumentParser(); p.add_argument('op',choices=OPS); p.add_argument('params'); a=p.parse_args(); t=time.monotonic(); cpu=time.process_time(); parts=split(a.op,loads(a.params)); result=reduce(a.op,[compute(a.op,x) for x in parts]); print(json.dumps({'contract':CONTRACT,'op':a.op,'shards':len(parts),'result':result,'wall_ms':round((time.monotonic()-t)*1000,3),'cpu_ms':round((time.process_time()-cpu)*1000,3)},indent=2))
if __name__=='__main__': main()
