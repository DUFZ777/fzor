"""Owner-only local encrypted memory and optional local provider calls.
Not imported by coordinator or worker. No automatic memory transmission.
"""
import argparse, contextlib, getpass, hashlib, json, os, re, secrets, sqlite3, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from decimal import Decimal, ROUND_CEILING
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from protocol import canonical,loads,sha,b64,unb
from transport import NoRedirect

PROVIDERS=('openai','xai','gemini')
DEFAULT_DAILY_MICRO_USD=0
DEFAULT_DAILY_TOKENS=0
class Personal:
    def __init__(self,path):
        self.path=Path(path); key=(self.path/'master.key').read_bytes()
        if len(key)!=32: raise ValueError('bad master key')
        self.enc=AESGCM(HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=b'licore-personal-v1').derive(key))
        with self.db() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript('''CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,blob TEXT NOT NULL); CREATE TABLE IF NOT EXISTS config(provider TEXT PRIMARY KEY,blob TEXT NOT NULL); CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY,tokens INTEGER NOT NULL,microusd INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS usage(id TEXT PRIMARY KEY,blob TEXT NOT NULL); CREATE TABLE IF NOT EXISTS limits(id INTEGER PRIMARY KEY CHECK(id=1),tokens INTEGER,microusd INTEGER); INSERT OR IGNORE INTO limits VALUES(1,0,0);''')
    @classmethod
    def init(cls,path):
        p=Path(path); p.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd=os.open(p/'master.key',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'wb') as f: f.write(secrets.token_bytes(32)); f.flush(); os.fsync(f.fileno())
        return cls(p)
    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.path/'personal.db',timeout=5)) as c:
            c.execute('PRAGMA synchronous=FULL'); c.execute('PRAGMA busy_timeout=5000')
            with c: yield c
    def seal(self,obj,aad):
        n=secrets.token_bytes(12); return b64(n+self.enc.encrypt(n,canonical(obj),aad.encode()))
    def open(self,blob,aad):
        n=unb(blob); return loads(self.enc.decrypt(n[:12],n[12:],aad.encode()))
    def add(self,text):
        if not isinstance(text,str) or not 1<=len(text.encode())<=32768: raise ValueError('note size')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE'); i=c.execute('SELECT COALESCE(MAX(id),0)+1 FROM notes').fetchone()[0]
            c.execute('INSERT INTO notes VALUES(?,?)',(i,self.seal({'text':text,'time':int(time.time())},'note:'+str(i))))
        return i
    def search(self,query,k=5):
        words=set(re.findall(r'\w+',query.casefold())); scored=[]
        with self.db() as c: rows=c.execute('SELECT * FROM notes ORDER BY id DESC LIMIT 200').fetchall()
        for i,b in rows:
            note=self.open(b,'note:'+str(i)); score=len(words&set(re.findall(r'\w+',note['text'].casefold())))
            if score: scored.append((score,i,note['text']))
        return [{'id':i,'text':t} for _,i,t in sorted(scored,reverse=True)[:k]]
    def configure(self,p,model,key,in_price,out_price,max_output,max_input):
        if p not in PROVIDERS or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,100}',model) or not key or len(key)>1024 or any(c in key for c in '\r\n'): raise ValueError('model or key')
        if not 512<=max_output<=32768 or not 4096<=max_input<=1_000_000: raise ValueError('token cap')
        for x in (in_price,out_price):
            v=Decimal(x)
            if not v.is_finite() or not 0<v<=100000: raise ValueError('price must be positive USD per million tokens')
        data={'model':model,'key':key,'in_price':str(in_price),'out_price':str(out_price),'max_output':max_output,'max_input':max_input}
        with self.db() as c: c.execute('INSERT OR REPLACE INTO config VALUES(?,?)',(p,self.seal(data,'provider:'+p)))
    def budget(self,tokens,microusd):
        if type(tokens) is not int or type(microusd) is not int or not 0<=tokens<=100_000_000 or not 0<=microusd<=1_000_000_000: raise ValueError('budget range')
        with self.db() as c: c.execute('UPDATE limits SET tokens=?,microusd=? WHERE id=1',(tokens,microusd))
    def reserve(self,provider,prompt):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE'); row=c.execute('SELECT blob FROM config WHERE provider=?',(provider,)).fetchone()
            if not row: raise ValueError('provider not configured')
            cfg=self.open(row[0],'provider:'+provider)
            # Reserve explicit full input cap, not an optimistic tokenizer estimate.
            if len(prompt.encode())+2048>cfg['max_input']: raise ValueError('input exceeds conservative local gate')
            tokens=cfg['max_input']+cfg['max_output']; cost=int((Decimal(cfg['in_price'])*cfg['max_input']+Decimal(cfg['out_price'])*cfg['max_output']).to_integral_value(rounding=ROUND_CEILING))
            day=time.strftime('%Y-%m-%d',time.gmtime()); limits=c.execute('SELECT tokens,microusd FROM limits WHERE id=1').fetchone(); used=c.execute('SELECT tokens,microusd FROM daily WHERE day=?',(day,)).fetchone() or (0,0)
            if used[0]+tokens>limits[0] or used[1]+cost>limits[1]: raise ValueError('local daily reservation limit')
            c.execute('INSERT INTO daily VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET tokens=tokens+excluded.tokens,microusd=microusd+excluded.microusd',(day,tokens,cost)); rid=secrets.token_hex(16)
            record={'provider':provider,'model':cfg['model'],'reserved_tokens':tokens,'reserved_microusd':cost,'status':'reserved'}
            c.execute('INSERT INTO usage VALUES(?,?)',(rid,self.seal(record,'usage:'+rid)))
        return cfg,rid,record
    def finish(self,rid,record):
        with self.db() as c: c.execute('UPDATE usage SET blob=? WHERE id=?',(self.seal(record,'usage:'+rid),rid))
    def ask(self,p,prompt,confirmed=False,call=None):
        if not confirmed: raise ValueError('explicit consent to send prompt to provider required')
        if p not in PROVIDERS: raise ValueError('unknown provider')
        cfg,rid,record=self.reserve(p,prompt)
        try:
            result=(call or provider_call)(p,cfg,prompt); record.update(status=result['status'],usage=result.get('usage',{})); self.finish(rid,record)
            return {'request_id':rid,**result,'reservation':{'tokens':record['reserved_tokens'],'microusd':record['reserved_microusd']}}
        except Exception:
            record['status']='unknown_or_failed'; self.finish(rid,record); raise RuntimeError('provider request failed; reservation retained') from None
    def compare(self,providers,prompt,confirmed=False):
        if not confirmed: raise ValueError('explicit consent to send prompt to each selected provider required')
        if not providers or len(providers)>3 or len(set(providers))!=len(providers) or any(p not in PROVIDERS for p in providers): raise ValueError('invalid providers')
        def one(p):
            try: return {'provider':p,**self.ask(p,prompt,True)}
            except Exception: return {'provider':p,'status':'blocked_or_failed'}
        with ThreadPoolExecutor(max_workers=len(providers)) as pool: return list(pool.map(one,providers))
    def status(self):
        day=time.strftime('%Y-%m-%d',time.gmtime())
        with self.db() as c:
            used=c.execute('SELECT tokens,microusd FROM daily WHERE day=?',(day,)).fetchone() or (0,0); limit=c.execute('SELECT tokens,microusd FROM limits WHERE id=1').fetchone(); models={}
            for p,b in c.execute('SELECT * FROM config'): models[p]=self.open(b,'provider:'+p)['model']
        return {'day_utc':day,'reserved_tokens':used[0],'reserved_microusd':used[1],'daily_tokens':limit[0],'daily_microusd':limit[1],'models':models}
def provider_call(p,cfg,prompt):
    m=cfg['model']; cap=cfg['max_output']; headers={'Content-Type':'application/json'}
    if p=='openai':
        url='https://api.openai.com/v1/responses'; headers['Authorization']='Bearer '+cfg['key']; data={'model':m,'input':prompt,'max_output_tokens':cap,'store':False}
    elif p=='xai':
        url='https://api.x.ai/v1/chat/completions'; headers['Authorization']='Bearer '+cfg['key']; data={'model':m,'messages':[{'role':'user','content':prompt}],'max_completion_tokens':cap,'stream':False}
    else:
        url='https://generativelanguage.googleapis.com/v1beta/models/'+m+':generateContent'; headers['x-goog-api-key']=cfg['key']; data={'contents':[{'parts':[{'text':prompt}]}],'generationConfig':{'maxOutputTokens':cap}}
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(urllib.request.Request(url,data=canonical(data),headers=headers,method='POST'),timeout=180) as r:
        raw=r.read(8_000_001)
        if len(raw)>8_000_000: raise ValueError('provider response too large')
        v=loads(raw)
    if p=='openai':
        text='\n'.join(part.get('text','') for item in v.get('output',[]) if item.get('type')=='message' for part in item.get('content',[]) if part.get('type')=='output_text'); status=v.get('status','unknown'); usage=v.get('usage',{})
    elif p=='xai':
        choice=(v.get('choices') or [{}])[0]; text=choice.get('message',{}).get('content') or ''; status=choice.get('finish_reason','unknown'); usage=v.get('usage',{})
    else:
        candidate=(v.get('candidates') or [{}])[0]; text='\n'.join(part.get('text','') for part in candidate.get('content',{}).get('parts',[]) if not part.get('thought')); status=candidate.get('finishReason','unknown'); usage=v.get('usageMetadata',{})
    return {'status':status if text else 'empty_visible_response:'+str(status),'text':text,'usage':usage}
def main():
    os.umask(0o077); p=argparse.ArgumentParser(); p.add_argument('--data',required=True); s=p.add_subparsers(dest='cmd',required=True); s.add_parser('init'); s.add_parser('status')
    q=s.add_parser('note'); q.add_argument('file'); q=s.add_parser('search'); q.add_argument('query'); q=s.add_parser('budget'); q.add_argument('--tokens',type=int,required=True); q.add_argument('--microusd',type=int,required=True)
    q=s.add_parser('provider'); q.add_argument('name',choices=PROVIDERS); q.add_argument('model'); q.add_argument('--input-price',required=True); q.add_argument('--output-price',required=True); q.add_argument('--max-input',type=int,default=8192); q.add_argument('--max-output',type=int,default=8192)
    q=s.add_parser('ask'); q.add_argument('name',choices=PROVIDERS); q.add_argument('file'); q.add_argument('--confirm-send',action='store_true'); q=s.add_parser('compare'); q.add_argument('file'); q.add_argument('--providers',nargs='+',choices=PROVIDERS,required=True); q.add_argument('--confirm-send',action='store_true'); a=p.parse_args()
    if a.cmd=='init': Personal.init(a.data); out={'ok':True}
    else:
        v=Personal(a.data)
        if a.cmd=='status': out=v.status()
        elif a.cmd=='note': out={'id':v.add(Path(a.file).read_text())}
        elif a.cmd=='search': out=v.search(a.query)
        elif a.cmd=='budget': v.budget(a.tokens,a.microusd); out=v.status()
        elif a.cmd=='provider': v.configure(a.name,a.model,getpass.getpass('Local provider key: '),a.input_price,a.output_price,a.max_output,a.max_input); out={'ok':True}
        elif a.cmd=='compare': out=v.compare(a.providers,Path(a.file).read_text(),a.confirm_send)
        else: out=v.ask(a.name,Path(a.file).read_text(),a.confirm_send)
    print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
