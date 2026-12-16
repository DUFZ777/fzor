"""Read-only resource inventory; never launches GPU compute."""
import argparse,json,os,platform,math
from pathlib import Path

def read(p,default=''):
    try: return Path(p).read_text().strip()
    except OSError: return default

def probe(percent=10):
    n=len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else os.cpu_count() or 1
    effective=float(n); cg=read('/proc/self/cgroup')
    rel=next((x.split(':',2)[2] for x in cg.splitlines() if x.startswith('0::')),'/')
    base=Path('/sys/fs/cgroup'); p=base/rel.lstrip('/')
    while True:
        fields=read(p/'cpu.max').split()
        if len(fields)==2 and fields[0]!='max': effective=min(effective,int(fields[0])/int(fields[1]))
        if p==base or base not in p.parents: break
        p=p.parent
    ram=0
    for line in read('/proc/meminfo').splitlines():
        if line.startswith('MemAvailable:'): ram=int(line.split()[1])//1024
    gpu=[]
    for p in Path('/sys/bus/pci/devices').glob('*'):
        if read(p/'class').startswith('0x03'):
            gpu.append({'pci':p.name,'vendor':read(p/'vendor'),'device':read(p/'device')})
    return {'platform':platform.machine(),'logical_cpus':n,'effective_cpus':effective,'available_ram_mib':ram,'detected_gpu':gpu,'gpu_compute':False,'cpu_quota_percent_of_one_core':min(100,effective*percent),'consent_percent':percent}
def quota_string(value):
    if not math.isfinite(value) or not 1<=value<=100: raise ValueError('safe integer CPU quota unavailable; do not start worker')
    return str(math.floor(value))+'%'

if __name__=='__main__':
    a=argparse.ArgumentParser(); a.add_argument('--percent',type=int,default=10); a.add_argument('--quota',action='store_true'); q=a.parse_args()
    if not 1<=q.percent<=10: raise SystemExit('pilot CPU budget 1–10%')
    v=probe(q.percent); print(quota_string(v['cpu_quota_percent_of_one_core']) if q.quota else json.dumps(v,indent=2))
