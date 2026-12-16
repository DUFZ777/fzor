"""Typed local compiler boundary: untrusted LLM output is data, never executable code."""
import argparse,json,sys
from pathlib import Path
from protocol import fields, loads, split, reduce, compute, sha, integer
MAX_PLAN=4096
MAX_LOCAL_UNITS=1_000_000

def parse_plan(raw):
    if not isinstance(raw,bytes) or len(raw)>MAX_PLAN: raise ValueError('plan size')
    p=loads(raw); fields(p,'schema op params')
    if p['schema']!='fzor-compute-plan-v1': raise ValueError('plan schema')
    parts=split(p['op'],p['params']); units=sum(x['hi']-x['lo'] for x in parts)
    return p,parts,units

def execute(raw,approved_digest=None):
    p,parts,units=parse_plan(raw); d=sha(p)
    if approved_digest is None: return {'plan':p,'digest':d,'fragments':len(parts),'units':units,'executed':False,'scope':'local only; requires owner approval'}
    if approved_digest!=d: raise ValueError('approval does not match canonical plan')
    if units>MAX_LOCAL_UNITS: raise ValueError('local plan budget exceeded; operator may use existing bounded compute CLI separately')
    return {'digest':d,'executed':True,'result':reduce(p['op'],[compute(p['op'],x) for x in parts])}

def main():
    p=argparse.ArgumentParser(); p.add_argument('plan'); p.add_argument('--approve'); a=p.parse_args()
    with Path(a.plan).open('rb') as f: raw=f.read(MAX_PLAN+1)
    print(json.dumps(execute(raw,a.approve),indent=2))
if __name__=='__main__':main()
