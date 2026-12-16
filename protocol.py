"""LiCore closed pilot wire contract. Only bounded integer/public generated work."""
import base64, hashlib, json, math, secrets, time
from fractions import Fraction
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
VERSION='0.6.0-rc1'; CONTRACT='licore-public-int-v1'; LEASE=45; VERIFY_TTL=45
OPS=('prime-count-v1','variance-int-v1','monte-carlo-pi-v1')
MAX_BODY=65536; MASK=(1<<64)-1

def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')
def _pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('duplicate JSON key')
        out[k]=v
    return out

def finite_float(s):
    v=float(s)
    if not math.isfinite(v): raise ValueError('nonfinite JSON')
    return v
def loads(raw): return json.loads(raw,object_pairs_hook=_pairs,parse_float=finite_float,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
def sha(x): return hashlib.sha256(canonical(x)).hexdigest()
def b64(x): return base64.urlsafe_b64encode(x).decode('ascii')
def unb(x): return base64.b64decode(x,altchars=b'-_',validate=True)
def pub(key): return b64(key.public_key().public_bytes_raw())
def sign(key,x): return {'data':x,'signature':b64(key.sign(canonical(x)))}
def verify(public,envelope):
    if set(envelope)!={'data','signature'}: raise ValueError('envelope')
    Ed25519PublicKey.from_public_bytes(unb(public)).verify(unb(envelope['signature']),canonical(envelope['data']))
    return envelope['data']
def key_from(s): return Ed25519PrivateKey.from_private_bytes(unb(s))
def new_key(): return b64(Ed25519PrivateKey.generate().private_bytes_raw())
def integer(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi: raise ValueError('integer outside bounds')
    return v
def fields(p,keys):
    if not isinstance(p,dict) or set(p)!=set(keys.split()): raise ValueError('unexpected fields')
def address(op,p): return sha({'domain':CONTRACT,'op':op,'payload':p})
def mix(x):
    x=(x+0x9E3779B97F4A7C15)&MASK
    x=((x^(x>>30))*0xBF58476D1CE4E5B9)&MASK
    x=((x^(x>>27))*0x94D049BB133111EB)&MASK
    return x^(x>>31)
def prime_count(lo,hi):
    sieve=bytearray(b'\x01')*(hi-lo)
    for p in range(2,math.isqrt(hi-1)+1):
        if any(p%d==0 for d in range(2,math.isqrt(p)+1)): continue
        start=max(p*p,((lo+p-1)//p)*p)-lo
        if start<len(sieve): sieve[start::p]=b'\x00'*((len(sieve)-1-start)//p+1)
    return sum(sieve)
def split(op,p):
    if op=='prime-count-v1':
        fields(p,'limit chunk'); n=integer(p['limit'],2,100_000_000); k=integer(p['chunk'],1000,1_000_000); start,end=2,n+1; extra={}
    elif op in OPS[1:]:
        fields(p,'count chunk seed' if op==OPS[2] else 'count chunk seed offset spread')
        n=integer(p['count'],1,100_000_000); k=integer(p['chunk'],1000,1_000_000); start,end=0,n
        extra={'seed':integer(p['seed'],0,MASK)}
        if op==OPS[1]: extra.update(offset=integer(p['offset'],-10**15,10**15),spread=integer(p['spread'],1,10**9))
    else: raise ValueError('operation not allowed')
    if (end-start+k-1)//k>500: raise ValueError('max 500 shards')
    return [{'lo':i,'hi':min(end,i+k),**extra} for i in range(start,end,k)]
def validate_part(op,p):
    if op not in OPS: raise ValueError('operation not allowed')
    fields(p,'lo hi' if op==OPS[0] else 'lo hi seed' if op==OPS[2] else 'lo hi seed offset spread')
    lo=integer(p['lo'],2 if op==OPS[0] else 0,100_000_000); hi=integer(p['hi'],lo+1,min(lo+1_000_000,100_000_001))
    if op!=OPS[0]: integer(p['seed'],0,MASK)
    if op==OPS[1]: integer(p['offset'],-10**15,10**15); integer(p['spread'],1,10**9)
    return lo,hi
def compute(op,p):
    lo,hi=validate_part(op,p)
    if op==OPS[0]: return {'count':prime_count(lo,hi)}
    seed=p['seed']; n=hi-lo
    if op==OPS[1]:
        s=q=0; spread=p['spread']; offset=p['offset']
        for i in range(lo,hi):
            v=offset+mix((seed+i)&MASK)%spread; s+=v; q+=v*v
        return {'n':n,'sum':s,'sum_sq':q}
    hits=0; radius=1<<32; r2=radius*radius
    for i in range(lo,hi):
        a=mix((seed+2*i)&MASK)>>32; b=mix((seed+2*i+1)&MASK)>>32
        hits+=a*a+b*b<r2
    return {'n':n,'hits':hits}
def validate_result(op,p,r):
    lo,hi=validate_part(op,p); n=hi-lo
    if op==OPS[0]: fields(r,'count'); integer(r['count'],0,n)
    elif op==OPS[1]:
        fields(r,'n sum sum_sq'); integer(r['n'],n,n); integer(r['sum'],-10**22,10**22); integer(r['sum_sq'],0,10**38)
    else: fields(r,'n hits'); integer(r['n'],n,n); integer(r['hits'],0,n)
def rational(n,d):
    f=Fraction(n,d); return {'numerator':str(f.numerator),'denominator':str(f.denominator),'approx':format(float(f),'.17g')}
def reduce(op,results):
    if not results: raise ValueError('empty result')
    if op==OPS[0]: return {'prime_count':sum(r['count'] for r in results)}
    n=sum(r['n'] for r in results)
    if op==OPS[1]:
        s=sum(r['sum'] for r in results); q=sum(r['sum_sq'] for r in results); v=n*q-s*s
        return {'n':n,'mean':rational(s,n),'population_variance':rational(v,n*n),'sample_variance':rational(v,n*(n-1)) if n>1 else None}
    h=sum(r['hits'] for r in results); return {'n':n,'hits':h,'pi_estimate':rational(4*h,n)}
def request(key,id,path,body):
    return sign(key,{'v':CONTRACT,'id':id,'path':path,'nonce':secrets.token_hex(16),'ts':int(time.time()),'body':body})
