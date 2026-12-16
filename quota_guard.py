"""Fail-closed cgroup-v2 CPU cap verification for the opt-in worker."""
import argparse, json, re
from fractions import Fraction
from pathlib import Path

def parse_percent(value):
    if not isinstance(value,str) or not re.fullmatch(r'[1-9][0-9]?|100',value):
        raise ValueError('integer CPU percent required (1..100)')
    return int(value)

def check_limit(text, expected):
    expected=parse_percent(str(expected))
    fields=text.split()
    if len(fields)!=2 or not all(x.isascii() and x.isdecimal() for x in fields):
        raise ValueError('missing or unlimited cgroup cpu.max')
    quota,period=map(int,fields)
    if quota<=0 or period<=0: raise ValueError('invalid cgroup cpu.max')
    actual=Fraction(100*quota,period)
    if actual>expected: raise ValueError('actual CPUQuota exceeds consent')
    return float(actual)

def cgroup_dir(pid='self',proc=Path('/proc'),base=Path('/sys/fs/cgroup')):
    lines=(proc/str(pid)/'cgroup').read_text().splitlines()
    rel=[x[3:] for x in lines if x.startswith('0::')]
    if len(rel)!=1 or not rel[0].startswith('/') or '..' in Path(rel[0]).parts:
        raise ValueError('cgroup v2 path unavailable')
    base=base.resolve(); path=(base/rel[0].lstrip('/')).resolve()
    if path==base or base not in path.parents: raise ValueError('worker must have a dedicated cgroup')
    return path

def verify_cap(expected,pid='self'):
    path=cgroup_dir(pid)
    actual=check_limit((path/'cpu.max').read_text(),expected)
    return {'expected_max_percent_of_one_cpu':parse_percent(str(expected)),'actual_percent_of_one_cpu':actual}

def verify_slice(expected,pid='self'):
    path=cgroup_dir(pid)
    slice_path=next((x for x in path.parents if x.name=='oros-pilot.slice'),None)
    if slice_path is None: raise ValueError('worker/coordinator is not in the agreed aggregate slice')
    return {'aggregate_max_percent_of_one_cpu':parse_percent(str(expected)),
            'actual_slice_percent_of_one_cpu':check_limit((slice_path/'cpu.max').read_text(),expected)}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--expected',required=True); p.add_argument('--pid',default='self'); a=p.parse_args()
    if a.pid!='self' and (not a.pid.isdecimal() or int(a.pid)<=0): p.error('invalid PID')
    try: print(json.dumps(verify_cap(a.expected,a.pid)))
    except (OSError,ValueError) as e: p.exit(1,'CPU quota verification failed: '+str(e)+'\n')

# Explicit multicore opt-in. The legacy one-core guard remains unchanged.
def worker_limits(cpu_percent,slots,memory_mib):
    for value,lo,hi in ((cpu_percent,1,1600),(slots,1,16),(memory_mib,128,65536)):
        if type(value) is not int or not lo<=value<=hi: raise ValueError('worker resource settings outside bounds')
    if cpu_percent>100*slots or slots>(cpu_percent+99)//100:
        raise ValueError('slots must equal the CPU ceiling rounded up to logical CPUs')
    return cpu_percent,slots,memory_mib

def verify_worker_cap(cpu_percent,slots,memory_mib,pid='self'):
    cpu_percent,slots,memory_mib=worker_limits(cpu_percent,slots,memory_mib)
    path=cgroup_dir(pid)
    parts=(path/'cpu.max').read_text().split()
    if len(parts)!=2 or not all(p.isascii() and p.isdecimal() for p in parts): raise ValueError('CPU cgroup is unlimited or missing')
    q,p=map(int,parts)
    if min(q,p)<=0: raise ValueError('invalid cgroup CPU limit')
    actual=Fraction(q*100,p)
    if actual>cpu_percent: raise ValueError('CPU exceeds explicit consent')
    mem=(path/'memory.max').read_text().strip()
    if not mem.isascii() or not mem.isdecimal() or not 0<int(mem)<=memory_mib*1024**2: raise ValueError('memory cgroup exceeds consent or unlimited')
    # Affinity prevents reporting impossible capacity, even inside a VM.
    import os
    logical=len(os.sched_getaffinity(0 if pid=='self' else int(pid)))
    if slots>logical: raise ValueError('more slots than available logical CPUs')
    return {'logical_cpus':logical,'cpu_millicores':max(1,int(min(actual,logical*100)*10)),'slots':slots,'memory_mib':int(mem)//1024**2}

if __name__=='__main__': main()
