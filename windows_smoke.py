"""Explicit native Windows guard check; does not contact the network."""
import argparse,json,time,os
from windows_guard import WindowsGuard
from worker import run_part
from protocol import compute,OPS

def main():
    p=argparse.ArgumentParser(); p.add_argument('--percent',type=int,required=True); p.add_argument('--consent',action='store_true'); a=p.parse_args()
    if os.name!='nt' or not a.consent: p.error('requires Windows and explicit consent')
    guard=WindowsGuard(a.percent); first=guard.verify(); payload={'lo':0,'hi':100000,'seed':123}; t=time.monotonic(); result=run_part(OPS[2],payload,40); elapsed=time.monotonic()-t; final=guard.verify()
    # Reference work also runs inside the same capped job.
    if result!=compute(OPS[2],payload): raise SystemExit('math mismatch')
    print(json.dumps({'initial_cap':first,'final_cap':final,'elapsed_s':round(elapsed,3),'math_match':True,'note':'native API limit query, not measured CPU utilization; inspect OS counters separately'},indent=2))
if __name__=='__main__': main()
