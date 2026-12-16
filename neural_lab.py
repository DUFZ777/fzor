"""Optional CPU-only research lab. Train toy transformer, sign shards, run local stage processes.
Never imported by the coordinator. No sockets, arbitrary model loaders or network downloads.
"""
import argparse, json, math, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from protocol import canonical, key_from, new_key, pub, loads, fields, integer
from neural_registry import STAGES, CONFIG, create_manifest, load_manifest, load_shard, digest

LIMIT=65536

def deps():
    import torch
    from torch import nn
    from safetensors.torch import load, save_file
    torch.set_num_threads(1)
    return torch,nn,load,save_file

def modules():
    torch,nn,_,_=deps(); c=CONFIG; w=c['width']
    class Embed(nn.Module):
        def __init__(self):
            super().__init__(); self.token=nn.Embedding(c['vocab'],w); self.pos=nn.Embedding(c['context'],w)
        def forward(self,x): return self.token(x)+self.pos(torch.arange(x.shape[1],device=x.device))
    class Block(nn.Module):
        def __init__(self):
            super().__init__(); self.n1=nn.LayerNorm(w); self.attn=nn.MultiheadAttention(w,c['heads'],dropout=0,batch_first=True); self.n2=nn.LayerNorm(w); self.ff=nn.Sequential(nn.Linear(w,c['ffn']),nn.GELU(),nn.Linear(c['ffn'],w))
        def forward(self,x):
            y=self.n1(x); mask=torch.ones(x.shape[1],x.shape[1],dtype=torch.bool,device=x.device).triu(1)
            x=x+self.attn(y,y,y,attn_mask=mask,need_weights=False)[0]; return x+self.ff(self.n2(x))
    return nn.Sequential(Embed(),Block(),Block(),nn.Sequential(nn.LayerNorm(w),nn.Linear(w,c['vocab'])))

def batch(torch,g,n=32):
    start=torch.randint(0,CONFIG['vocab'],(n,1),generator=g)
    stride=torch.randint(1,5,(n,1),generator=g)
    z=(start+stride*torch.arange(CONFIG['context']+1))%CONFIG['vocab']
    return z[:,:-1],z[:,1:]

def train(root,steps=160):
    integer(steps,10,500)
    torch,nn,_,save_file=deps(); torch.manual_seed(42); torch.use_deterministic_algorithms(True)
    model=modules(); g=torch.Generator().manual_seed(7); evalg=torch.Generator().manual_seed(999)
    x,y=batch(torch,evalg,256); opt=torch.optim.AdamW(model.parameters(),lr=.004)
    def loss(a,b): return nn.functional.cross_entropy(model(a).reshape(-1,CONFIG['vocab']),b.reshape(-1))
    with torch.no_grad(): before=float(loss(x,y))
    for _ in range(steps):
        a,b=batch(torch,g); opt.zero_grad(); loss(a,b).backward(); opt.step()
    model.eval()
    with torch.no_grad(): after=float(loss(x,y))
    for stage,layer in zip(STAGES,model): save_file({k:v.detach().contiguous() for k,v in layer.state_dict().items()},str(root/(stage+'.safetensors')))
    key=key_from(new_key()); raw=canonical(create_manifest(root,key)); (root/'manifest.json').write_bytes(raw)
    return model,pub(key),digest(raw),{'parameters':sum(p.numel() for p in model.parameters()),'steps':steps,'training_tokens':steps*32*CONFIG['context'],'evaluation_loss_before':before,'evaluation_loss_after':after,'synthetic_data':True,'evaluation_note':'Independent seeded sample of same synthetic distribution; not a natural-language or out-of-distribution benchmark.'}

def validate_input(stage,value):
    if not isinstance(value,list) or not 1<=len(value)<=CONFIG['context']: raise ValueError('sequence bound')
    if stage=='embedding':
        for v in value: integer(v,0,CONFIG['vocab']-1)
    else:
        for row in value:
            if not isinstance(row,list) or len(row)!=CONFIG['width']: raise ValueError('activation shape')
            for v in row:
                if type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6: raise ValueError('activation range')
    return value

def stage_run(root,public,pin,stage,value):
    if stage not in STAGES: raise ValueError('unknown stage')
    value=validate_input(stage,value); m=load_manifest(root,public,pin); raw=load_shard(root,m,stage)
    torch,_,load,_=deps(); layer=modules()[STAGES.index(stage)]; data=load(raw)
    ref=layer.state_dict()
    if set(ref)!=set(data) or any(v.shape!=data[k].shape or v.dtype!=data[k].dtype or not torch.isfinite(data[k]).all() for k,v in ref.items()): raise ValueError('weight shape/dtype/range')
    layer.load_state_dict(data,strict=True); layer.eval()
    with torch.no_grad(): out=layer(torch.tensor(value,dtype=torch.long if stage=='embedding' else torch.float32).unsqueeze(0)).squeeze(0)
    if not torch.isfinite(out).all(): raise ValueError('nonfinite output')
    return out.tolist()

def pipeline(root,public,pin,tokens,replicas=(),recovery=None):
    value=tokens
    for stage in STAGES:
        for candidate in (root,*replicas):
            try:
                p=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'stage','--root',str(candidate),'--public',public,'--pin',pin,'--stage',stage],input=canonical({'value':value}),capture_output=True,timeout=60,check=True)
                if len(p.stdout)>LIMIT: raise ValueError('stage response bound')
                obj=loads(p.stdout); fields(obj,'value')
                out=obj['value']; width=CONFIG['vocab'] if stage=='head' else CONFIG['width']
                if not isinstance(out,list) or len(out)!=len(value) or any(not isinstance(row,list) or len(row)!=width or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6 for v in row) for row in out): raise ValueError('stage response shape')
                value=out
                if candidate!=root and recovery is not None: recovery.append(stage)
                break
            except (subprocess.SubprocessError,OSError,ValueError,TypeError):
                continue
        else: raise RuntimeError('No verified stage replica: '+stage)
    return value

def demo(steps=160):
    torch,_,_,_=deps(); t=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='fzor-neural-') as tmp:
        root=Path(tmp)/'primary'; root.mkdir(); model,public,pin,report=train(root,steps)
        replica=Path(tmp)/'replica'; shutil.copytree(root,replica)
        tokens=[1,3,5,7,9,11]
        with torch.no_grad(): ref=model(torch.tensor(tokens).unsqueeze(0)).squeeze(0)
        distributed=torch.tensor(pipeline(root,public,pin,tokens))
        err=float((ref-distributed).abs().max())
        if not torch.allclose(ref,distributed,rtol=1e-5,atol=1e-5): raise RuntimeError('sharded inference mismatch')
        # Prove a one-byte mutation is rejected before tensor loading.
        p=root/'block0.safetensors'; raw=p.read_bytes(); p.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        try: load_shard(root,load_manifest(root,public,pin),'block0')
        except ValueError: pass
        else: raise RuntimeError('tamper accepted')
        recovery=[]; recovered=torch.tensor(pipeline(root,public,pin,tokens,(replica,),recovery))
        if recovery!=['block0'] or not torch.allclose(ref,recovered,rtol=1e-5,atol=1e-5): raise RuntimeError('replica recovery failed')
        return {**report,'architecture':'tiny causal transformer; 2 blocks','stages':len(STAGES),'max_logit_error':err,'predicted_next_token':int(distributed[-1].argmax()),'tamper_rejected':True,'replica_recovered_stages':recovery,'replica_max_logit_error':float((ref-recovered).abs().max()),'elapsed_s':round(time.monotonic()-t,3),'torch':torch.__version__,'scope':'one CPU machine, separate local processes, synthetic tokens; not WAN, not large LLM, no speedup claim'}

def main():
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='cmd',required=True); d=s.add_parser('demo'); d.add_argument('--steps',type=int,default=160); d=s.add_parser('stage'); d.add_argument('--root',required=True); d.add_argument('--public',required=True); d.add_argument('--pin',required=True); d.add_argument('--stage',choices=STAGES,required=True); a=p.parse_args()
    if a.cmd=='demo': print(json.dumps(demo(a.steps),indent=2)); return
    raw=sys.stdin.buffer.read(LIMIT+1)
    if len(raw)>LIMIT: raise ValueError('stage request bound')
    v=loads(raw); fields(v,'value'); print(canonical({'value':stage_run(Path(a.root),a.public,a.pin,a.stage,v['value'])}).decode())
if __name__=='__main__': main()
