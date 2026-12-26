"""Closed, manually enrolled compute coordinator. No personal data or provider keys."""
import argparse, contextlib, json, os, re, secrets, sqlite3, threading, time
from pathlib import Path
from protocol import *

SCHEMA='''
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS identities(id TEXT PRIMARY KEY,role TEXT NOT NULL,public TEXT UNIQUE NOT NULL,active INTEGER NOT NULL DEFAULT 1,last INTEGER NOT NULL DEFAULT 0,online_since INTEGER NOT NULL DEFAULT 0,completed INTEGER NOT NULL DEFAULT 0,failed INTEGER NOT NULL DEFAULT 0,bad INTEGER NOT NULL DEFAULT 0,turn INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS worker_slots(id TEXT PRIMARY KEY,slots INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS worker_resources(id TEXT PRIMARY KEY,memory_mib INTEGER NOT NULL,slots INTEGER NOT NULL,reported INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS worker_capacity(id TEXT PRIMARY KEY,logical_cpus INTEGER NOT NULL,millicores INTEGER NOT NULL,reported INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS nonces(id TEXT,nonce TEXT,expiry INTEGER,PRIMARY KEY(id,nonce));
CREATE INDEX IF NOT EXISTS nonce_expiry ON nonces(expiry);
CREATE TABLE IF NOT EXISTS campaigns(id TEXT PRIMARY KEY,owner TEXT NOT NULL,op TEXT NOT NULL,params TEXT NOT NULL,created INTEGER NOT NULL,state TEXT NOT NULL,request_id TEXT NOT NULL,manifest TEXT,UNIQUE(owner,request_id));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,campaign TEXT NOT NULL,seq INTEGER NOT NULL,address TEXT NOT NULL,payload TEXT NOT NULL,state TEXT NOT NULL,generation INTEGER NOT NULL DEFAULT 0,attempts INTEGER NOT NULL DEFAULT 0,worker TEXT,lease TEXT,deadline INTEGER,result TEXT,source TEXT,UNIQUE(campaign,seq));
CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(state,campaign,seq);
CREATE INDEX IF NOT EXISTS jobs_worker ON jobs(worker,state);
CREATE INDEX IF NOT EXISTS jobs_deadline ON jobs(state,deadline);
CREATE INDEX IF NOT EXISTS camps_owner ON campaigns(owner,state,created);
CREATE TABLE IF NOT EXISTS failures(job TEXT,worker TEXT,n INTEGER NOT NULL,PRIMARY KEY(job,worker));
CREATE TABLE IF NOT EXISTS cache(address TEXT PRIMARY KEY,result TEXT NOT NULL,proof TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS contributions(address TEXT PRIMARY KEY,worker TEXT NOT NULL,receipt TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS contributions_worker ON contributions(worker,address);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,prev TEXT NOT NULL,data TEXT NOT NULL,hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_kind_at ON events(json_extract(data,'$.kind'),json_extract(data,'$.at'));
'''
class Conflict(ValueError): pass
class Busy(RuntimeError): pass
class Coordinator:
    wait_for_new_workers = False
    def __init__(self,path,key,clock=time.time,lease=LEASE,verify_ttl=VERIFY_TTL):
        self.path=Path(path); self.key=key; self.public=pub(key); self.clock=clock; self.lease=lease; self.verify_ttl=verify_ttl
        self.verify_slots=threading.BoundedSemaphore(2)
        with contextlib.closing(self.connect()) as c:
            c.execute('PRAGMA journal_mode=WAL'); c.executescript(SCHEMA)
        with self.tx() as c:
            row=c.execute("SELECT v FROM meta WHERE k='contract'").fetchone()
            if row and row[0]!=CONTRACT: raise ValueError('incompatible database')
            c.execute("INSERT OR IGNORE INTO meta VALUES('contract',?)",(CONTRACT,))
            row=c.execute("SELECT v FROM meta WHERE k='signing_key'").fetchone()
            if row and row[0]!=self.public: raise ValueError('wrong signing key')
            c.execute("INSERT OR IGNORE INTO meta VALUES('signing_key',?)",(self.public,))
    def now(self): return int(self.clock())
    def connect(self):
        c=sqlite3.connect(self.path,timeout=5,isolation_level=None); c.row_factory=sqlite3.Row
        c.execute('PRAGMA busy_timeout=5000'); c.execute('PRAGMA synchronous=FULL'); return c
    @contextlib.contextmanager
    def tx(self):
        with contextlib.closing(self.connect()) as c:
            c.execute('BEGIN IMMEDIATE')
            try: yield c; c.commit()
            except BaseException: c.rollback(); raise
    @contextlib.contextmanager
    def read(self):
        with contextlib.closing(self.connect()) as c:
            c.execute('PRAGMA query_only=ON'); c.execute('BEGIN'); yield c
    def event(self,c,kind,**data):
        last=c.execute('SELECT seq,hash FROM events ORDER BY seq DESC LIMIT 1').fetchone(); seq,prev=(last[0]+1,last[1]) if last else (1,'0'*64)
        v={'kind':kind,'at':self.now(),**data}; h=sha({'seq':seq,'prev':prev,'event':v})
        c.execute('INSERT INTO events VALUES(?,?,?,?)',(seq,prev,canonical(v).decode(),h))
    def checkpoint(self):
        with self.read() as c:
            last=c.execute('SELECT seq,hash FROM events ORDER BY seq DESC LIMIT 1').fetchone()
            return sign(self.key,{'domain':CONTRACT,'seq':last[0] if last else 0,'hash':last[1] if last else '0'*64})
    def check_checkpoint(self,anchor):
        a=verify(self.public,anchor); fields(a,'domain seq hash'); integer(a['seq'],0,2**63-1)
        if a['domain']!=CONTRACT: raise ValueError('anchor domain')
        with self.read() as c:
            prev='0'*64; seq=0; found=a['seq']==0 and a['hash']==prev
            for row in c.execute('SELECT * FROM events ORDER BY seq'):
                seq+=1; hh=sha({'seq':seq,'prev':prev,'event':loads(row['data'])})
                if row['seq']!=seq or row['prev']!=prev or row['hash']!=hh: raise ValueError('event chain integrity')
                prev=hh
                if seq==a['seq'] and hh==a['hash']: found=True
            if not found: raise ValueError('anchor mismatch / rollback')
        return True
    def enroll(self,identity):
        fields(identity,'id role public'); id=identity['id']; role=identity['role']; pk=identity['public']
        if not isinstance(id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}',id) or role not in ('worker','requester'): raise ValueError('identity')
        Ed25519PublicKey.from_public_bytes(unb(pk))
        with self.tx() as c:
            if c.execute('SELECT count(*) FROM identities WHERE role=? AND active=1',(role,)).fetchone()[0]>=5: raise Busy('closed pilot: at most five active identities per role')
            c.execute('INSERT INTO identities(id,role,public) VALUES(?,?,?)',(id,role,pk)); self.event(c,'enroll',id=id,role=role)
    def authenticate(self,path,envelope,role):
        if not isinstance(envelope,dict) or not isinstance(envelope.get('data'),dict): raise PermissionError('authorization')
        d=envelope['data']; fields(d,'v id path nonce ts body')
        if d['v']!=CONTRACT or d['path']!=path or type(d['ts']) is not int or abs(self.now()-d['ts'])>120 or not isinstance(d['nonce'],str) or not re.fullmatch('[0-9a-f]{32}',d['nonce']) or not isinstance(d['id'],str): raise PermissionError('request scope or clock')
        with self.read() as c: r=c.execute('SELECT * FROM identities WHERE id=? AND role=? AND active=1',(d['id'],role)).fetchone()
        if not r: raise PermissionError('identity unavailable')
        try: verify(r['public'],envelope)
        except Exception as e: raise PermissionError('invalid signature') from e
        with self.tx() as c:
            self.active(c,d['id'],role)
            c.execute('DELETE FROM nonces WHERE expiry<?',(self.now(),))
            # Bound valid signed requests per identity in the replay window.
            if c.execute('SELECT count(*) FROM nonces WHERE id=?',(d['id'],)).fetchone()[0]>=600: raise Busy('rate limit')
            try: c.execute('INSERT INTO nonces VALUES(?,?,?)',(d['id'],d['nonce'],d['ts']+121))
            except sqlite3.IntegrityError as e: raise PermissionError('replay') from e
            if role=='requester': self.touch(c,d['id'])
        return d['id'],d['body']
    def active(self,c,id,role):
        r=c.execute('SELECT * FROM identities WHERE id=? AND role=? AND active=1',(id,role)).fetchone()
        if not r: raise PermissionError('identity unavailable')
        return r
    def touch(self,c,id):
        now=self.now(); c.execute('UPDATE identities SET online_since=CASE WHEN last=0 OR last<? THEN ? ELSE online_since END,last=? WHERE id=?',(now-35,now,now,id))
    def fail(self,c,j,reason):
        if j['worker']:
            c.execute('INSERT INTO failures VALUES(?,?,1) ON CONFLICT(job,worker) DO UPDATE SET n=n+1',(j['id'],j['worker']))
            c.execute('UPDATE identities SET failed=failed+1 WHERE id=?',(j['worker'],))
        # A single worker cannot burn all attempts; if all currently authorized workers are exhausted, stop for review.
        eligible=c.execute("SELECT count(*) FROM identities i WHERE role='worker' AND active=1 AND COALESCE((SELECT n FROM failures f WHERE f.job=? AND f.worker=i.id),0)<2",(j['id'],)).fetchone()[0]
        state='review' if j['attempts']>=8 or (eligible==0 and not self.wait_for_new_workers) else 'ready'
        c.execute('UPDATE jobs SET state=?,generation=generation+1,worker=NULL,lease=NULL,deadline=NULL WHERE id=?',(state,j['id']))
        if state=='review': c.execute("UPDATE campaigns SET state='review' WHERE id=? AND state='active'",(j['campaign'],))
        self.event(c,'retry',job=j['id'],reason=reason,state=state)
    def expire(self,c):
        rows=c.execute("SELECT * FROM jobs WHERE state IN ('leased','verifying') AND deadline<=?",(self.now(),)).fetchall()
        for j in rows: self.fail(c,j,'deadline')
    def reap(self):
        with self.tx() as c: self.expire(c)
    def revoke(self,id):
        with self.tx() as c:
            c.execute('UPDATE identities SET active=0,last=0,online_since=0 WHERE id=?',(id,)); c.execute('DELETE FROM worker_capacity WHERE id=?',(id,)); c.execute('DELETE FROM worker_resources WHERE id=?',(id,))
            c.execute("UPDATE jobs SET state='cancelled',generation=generation+1,worker=NULL,lease=NULL,deadline=NULL WHERE campaign IN (SELECT id FROM campaigns WHERE owner=? AND state IN ('active','review')) AND state!='committed'",(id,))
            c.execute("UPDATE campaigns SET state='cancelled' WHERE owner=? AND state IN ('active','review')",(id,))
            for j in c.execute("SELECT * FROM jobs WHERE worker=? AND state IN ('leased','verifying')",(id,)).fetchall(): self.fail(c,j,'revoked')
            self.event(c,'revoke',id=id)
    def enable(self,id):
        with self.tx() as c:
            r=c.execute('SELECT role,active FROM identities WHERE id=?',(id,)).fetchone()
            if not r: raise ValueError('unknown identity')
            if not r['active'] and c.execute('SELECT count(*) FROM identities WHERE role=? AND active=1',(r['role'],)).fetchone()[0]>=5: raise Busy('closed pilot identity limit')
            if not r['active']:
                c.execute('DELETE FROM worker_capacity WHERE id=?',(id,)); c.execute('DELETE FROM worker_resources WHERE id=?',(id,)); c.execute('UPDATE identities SET active=1,last=0,online_since=0 WHERE id=?',(id,))
            self.event(c,'enable',id=id)
    def cache_get(self,c,op,p):
        a=address(op,p); row=c.execute('SELECT result,proof FROM cache WHERE address=?',(a,)).fetchone()
        if not row: return None
        r=loads(row['result']); proof=verify(self.public,loads(row['proof']))
        if proof!={'domain':CONTRACT,'address':a,'result_hash':sha(r),'verification':'exact'}: raise ValueError('cache integrity')
        validate_result(op,p,r); return row['result']
    def finish(self,c,cid):
        camp=c.execute('SELECT * FROM campaigns WHERE id=?',(cid,)).fetchone()
        if camp['state'] not in ('active','review'): return
        js=c.execute('SELECT * FROM jobs WHERE campaign=? ORDER BY seq',(cid,)).fetchall()
        if not js or any(j['state']!='committed' for j in js): return
        result=reduce(camp['op'],[loads(j['result']) for j in js]); m=sign(self.key,{'domain':CONTRACT,'campaign':cid,'owner':camp['owner'],'op':camp['op'],'params':loads(camp['params']),'result':result,'shards':[{'address':j['address'],'result_hash':sha(loads(j['result'])),'source':j['source']} for j in js]})
        c.execute("UPDATE campaigns SET state='done',manifest=? WHERE id=?",(canonical(m).decode(),cid)); self.event(c,'complete',campaign=cid,manifest_hash=sha(m))
    def create(self,owner,body):
        fields(body,'op params public_confirmed request_id')
        if body['public_confirmed'] is not True or not isinstance(body['request_id'],str) or not re.fullmatch('[0-9a-f]{32}',body['request_id']): raise ValueError('public confirmation/id required')
        op,p=body['op'],body['params']; parts=split(op,p); cid=secrets.token_hex(16)
        with self.tx() as c:
            self.active(c,owner,'requester')
            existing=c.execute('SELECT * FROM campaigns WHERE owner=? AND request_id=?',(owner,body['request_id'])).fetchone()
            if existing:
                if existing['op']!=op or existing['params']!=canonical(p).decode(): raise Conflict('request id reused with different input')
                return {'id':existing['id']}
            if c.execute("SELECT count(*) FROM campaigns WHERE owner=? AND state IN ('active','review')",(owner,)).fetchone()[0]>=3: raise Busy('owner queue limit')
            if c.execute("SELECT count(*) FROM campaigns WHERE state IN ('active','review')").fetchone()[0]>=15: raise Busy('global queue limit')
            if c.execute('SELECT count(*) FROM campaigns').fetchone()[0]>=1000: raise Busy('pilot storage limit; export and reset manually')
            c.execute('INSERT INTO campaigns VALUES(?,?,?,?,?,?,?,NULL)',(cid,owner,op,canonical(p).decode(),self.now(),'active',body['request_id']))
            for i,part in enumerate(parts):
                cached=self.cache_get(c,op,part); a=address(op,part)
                c.execute('INSERT INTO jobs(id,campaign,seq,address,payload,state,result,source) VALUES(?,?,?,?,?,?,?,?)',(cid+':'+str(i),cid,i,a,canonical(part).decode(),'committed' if cached else 'ready',cached,'cache-exact' if cached else None))
            self.event(c,'create',campaign=cid,owner=owner,op=op,shards=len(parts)); self.finish(c,cid)
        return {'id':cid}
    def slots(self,c,worker):
        row=c.execute('SELECT slots FROM worker_slots WHERE id=?',(worker,)).fetchone()
        return row[0] if row else 1
    def set_slots(self,worker,slots):
        integer(slots,1,16)
        with self.tx() as c:
            self.active(c,worker,'worker'); self.expire(c)
            if c.execute("SELECT count(*) FROM jobs WHERE worker=? AND state IN ('leased','verifying')",(worker,)).fetchone()[0]>slots:
                raise Conflict('drain leases before reducing slots')
            c.execute('INSERT INTO worker_slots VALUES(?,?) ON CONFLICT(id) DO UPDATE SET slots=excluded.slots',(worker,slots))
            c.execute('DELETE FROM worker_capacity WHERE id=?',(worker,))
            c.execute('DELETE FROM worker_resources WHERE id=?',(worker,))
            self.event(c,'worker_slots',worker=worker,slots=slots)
    def claim(self,worker,body,*,allowed_ops=None):
        # A local scheduler may narrow the operation set. The v1 client cannot widen it.
        allowed = OPS if allowed_ops is None else allowed_ops
        if (type(allowed) not in (tuple,list) or not 1 <= len(allowed) <= len(OPS)
                or any(op not in OPS for op in allowed) or len(set(allowed)) != len(allowed)):
            raise ValueError('invalid operation filter')
        fields(body,'contract')
        if body['contract']!=CONTRACT: raise ValueError('worker version')
        with self.tx() as c:
            self.active(c,worker,'worker'); self.touch(c,worker); self.expire(c)
            if c.execute("SELECT count(*) FROM jobs WHERE worker=? AND state IN ('leased','verifying')",(worker,)).fetchone()[0]>=self.slots(c,worker): return None
            j=c.execute('''
                SELECT j.*,a.op,a.owner FROM jobs j
                JOIN campaigns a ON a.id=j.campaign
                JOIN identities i ON i.id=a.owner
                WHERE j.state='ready' AND a.state='active' AND i.active=1
                  AND a.op IN (SELECT value FROM json_each(?))
                  AND COALESCE((SELECT n FROM failures f WHERE f.job=j.id AND f.worker=?),0)<2
                ORDER BY i.turn,a.created,a.id,j.seq LIMIT 1
            ''',(canonical(allowed).decode(),worker)).fetchone()
            if not j: return None
            # Fair round-robin across owners by latest assignment. Never delay first eligible pull.
            turn=c.execute('SELECT COALESCE(MAX(turn),0)+1 FROM identities').fetchone()[0]; c.execute('UPDATE identities SET turn=? WHERE id=?',(turn,j['owner']))
            lid=secrets.token_hex(16); gen=j['generation']+1; now=self.now(); deadline=now+self.lease
            c.execute("UPDATE jobs SET state='leased',generation=?,attempts=attempts+1,worker=?,lease=?,deadline=? WHERE id=?",(gen,worker,lid,deadline,j['id']))
            return sign(self.key,{'domain':CONTRACT,'worker':worker,'job':j['id'],'lease':lid,'generation':gen,'address':j['address'],'op':j['op'],'payload':loads(j['payload']),'issued_at':now,'expires_at':deadline,'lease_seconds':self.lease})
    def heartbeat(self,worker,body):
        fields(body,'contract');
        if body['contract']!=CONTRACT: raise ValueError('worker version')
        with self.tx() as c: self.active(c,worker,'worker'); self.touch(c,worker)
        return {'ok':True} # never extends a lease
    def matching(self,c,worker,b):
        j=c.execute('SELECT j.*,a.op,a.state AS camp_state FROM jobs j JOIN campaigns a ON a.id=j.campaign WHERE j.id=?',(b['job'],)).fetchone()
        if not j or j['worker']!=worker or j['lease']!=b['lease'] or j['generation']!=b['generation']: raise Conflict('stale lease')
        return j
    def nack(self,worker,b):
        fields(b,'job lease generation'); integer(b['generation'],1,2**63-1)
        with self.tx() as c:
            self.active(c,worker,'worker'); j=self.matching(c,worker,b)
            if j['state']!='leased' or j['deadline']<=self.now(): raise Conflict('lease unavailable')
            self.fail(c,j,'worker nack')
        return {'ok':True}
    def submit(self,worker,b):
        fields(b,'job lease generation result'); integer(b['generation'],1,2**63-1)
        if not self.verify_slots.acquire(False): raise Busy('verifier busy')
        try:
            with self.tx() as c:
                self.active(c,worker,'worker'); j=self.matching(c,worker,b)
                if j['state']=='committed' and j['result']==canonical(b['result']).decode(): return {'status':'committed','duplicate':True}
                if j['state']!='leased' or j['camp_state']!='active' or j['deadline']<=self.now(): raise Conflict('lease unavailable')
                p=loads(j['payload']); op=j['op']; validate_result(op,p,b['result'])
                c.execute("UPDATE jobs SET state='verifying',deadline=? WHERE id=?",(self.now()+self.verify_ttl,j['id']))
            # CPU-heavy verification is outside the SQLite write lock.
            expected=compute(op,p); correct=expected==b['result']; result=canonical(expected).decode()
            with self.tx() as c:
                self.active(c,worker,'worker'); j=self.matching(c,worker,b)
                if j['state']!='verifying' or j['deadline']<=self.now() or j['camp_state']!='active': raise Conflict('verification stale')
                if not correct:
                    c.execute('UPDATE identities SET active=0,bad=bad+1,last=0,online_since=0 WHERE id=?',(worker,))
                    c.execute('DELETE FROM worker_capacity WHERE id=?',(worker,))
                    c.execute('DELETE FROM worker_resources WHERE id=?',(worker,))
                    for outstanding in c.execute("SELECT * FROM jobs WHERE worker=? AND state IN ('leased','verifying')",(worker,)).fetchall():
                        self.fail(c,outstanding,'incorrect result / quarantine')
                    self.event(c,'quarantine',worker=worker)
                    return {'status':'rejected','quarantined':True}
                a=j['address']; proof=sign(self.key,{'domain':CONTRACT,'address':a,'result_hash':sha(expected),'verification':'exact'})
                fresh=c.execute('INSERT OR IGNORE INTO cache VALUES(?,?,?)',(a,result,canonical(proof).decode())).rowcount
                # One receipt per new exact cache address, no retroactive or duplicate credits.
                if fresh:
                    r=sign(self.key,{'domain':'fzor-contribution-v1','address':a,'result_hash':sha(expected),'worker':worker,'op':op,'units':p['hi']-p['lo'],'at':self.now(),'verification':'exact'})
                    c.execute('INSERT INTO contributions VALUES(?,?,?)',(a,worker,canonical(r).decode()))
                    self.event(c,'contribution',address=a,receipt_hash=sha(r))
                c.execute("UPDATE jobs SET state='committed',result=?,source='exact',deadline=NULL WHERE id=?",(result,j['id']))
                c.execute('UPDATE identities SET completed=completed+1 WHERE id=?',(worker,)); self.event(c,'commit',job=j['id'],generation=j['generation'],result_hash=sha(expected)); self.finish(c,j['campaign'])
                return {'status':'committed','duplicate':False}
        finally: self.verify_slots.release()
    def stop(self,owner,b):
        fields(b,'id')
        with self.tx() as c:
            self.active(c,owner,'requester')
            if not c.execute("UPDATE campaigns SET state='cancelled' WHERE id=? AND owner=? AND state IN ('active','review')",(b['id'],owner)).rowcount: raise Conflict('not cancellable')
            c.execute("UPDATE jobs SET state='cancelled',generation=generation+1,worker=NULL,lease=NULL,deadline=NULL WHERE campaign=? AND state!='committed'",(b['id'],)); self.event(c,'cancel',campaign=b['id'])
        return {'ok':True}
    def resume(self,cid):
        with self.tx() as c:
            if not c.execute("UPDATE campaigns SET state='active' WHERE id=? AND state='review'",(cid,)).rowcount: raise Conflict('not in review')
            c.execute("UPDATE jobs SET state='ready',attempts=0,generation=generation+1 WHERE campaign=? AND state='review'",(cid,)); c.execute('DELETE FROM failures WHERE job IN (SELECT id FROM jobs WHERE campaign=?)',(cid,)); self.event(c,'resume',campaign=cid)
    def status(self,owner,b):
        fields(b,'id')
        with self.read() as c:
            self.active(c,owner,'requester'); return self.snapshot(c,owner,b['id'])
    def snapshot(self,c,owner=None,cid=None):
        q='SELECT * FROM campaigns WHERE 1=1'; args=[]
        if owner is not None: q+=' AND owner=?'; args.append(owner)
        if cid is not None: q+=' AND id=?'; args.append(cid)
        camps=[]
        for a in c.execute(q+' ORDER BY created DESC,id LIMIT 30',args):
            stats={r[0]:r[1] for r in c.execute('SELECT state,count(*) FROM jobs WHERE campaign=? GROUP BY state',(a['id'],))}; cached=c.execute("SELECT count(*) FROM jobs WHERE campaign=? AND source='cache-exact'",(a['id'],)).fetchone()[0]
            camps.append({'id':a['id'],'owner':a['owner'],'op':a['op'],'state':a['state'],'counts':stats,'cached':cached,'manifest':loads(a['manifest']) if a['manifest'] and cid is not None else None})
        return {'campaigns':camps}
    def admin_status(self):
        with self.read() as c:
            out=self.snapshot(c); out['nodes']=[dict(r) for r in c.execute('SELECT id,role,active,last,online_since,completed,failed,bad FROM identities ORDER BY id')]; out['now']=self.now();
            for n in out['nodes']:
                n['online']=bool(n['active'] and n['last'] and self.now()-n['last']<=35); n['observed_uptime_s']=max(0,self.now()-n['online_since']) if n['online'] else 0
            return out
    def telemetry(self,worker,b):
        modern=isinstance(b,dict) and 'slots' in b
        fields(b,'contract logical_cpus cpu_millicores slots memory_mib' if modern else 'contract logical_cpus cpu_millicores')
        if b['contract']!=CONTRACT: raise ValueError('worker version')
        logical=integer(b['logical_cpus'],1,4096)
        with self.tx() as c:
            self.active(c,worker,'worker')
            if modern:
                slots=integer(b['slots'],1,min(logical,self.slots(c,worker)))
                cap=integer(b['cpu_millicores'],1,min(logical,slots)*1000)
                mem=integer(b['memory_mib'],128,65536)
                c.execute('INSERT INTO worker_resources VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET memory_mib=excluded.memory_mib,slots=excluded.slots,reported=excluded.reported',(worker,mem,slots,self.now()))
            else:
                cap=integer(b['cpu_millicores'],1,min(1000,logical*100))
                c.execute('DELETE FROM worker_resources WHERE id=?',(worker,))
            self.touch(c,worker)
            c.execute('INSERT INTO worker_capacity VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET logical_cpus=excluded.logical_cpus,millicores=excluded.millicores,reported=excluded.reported',(worker,logical,cap,self.now()))
        return {'ok':True}
    def network_stats(self,identity,body,role):
        fields(body,'contract')
        if body['contract']!=CONTRACT: raise ValueError('contract')
        now=self.now()
        with self.read() as c:
            own=self.active(c,identity,role)
            counts={r[0]:r[1] for r in c.execute('SELECT role,count(*) FROM identities WHERE active=1 GROUP BY role')}
            live={r[0]:r[1] for r in c.execute('SELECT role,count(*) FROM identities WHERE active=1 AND last>0 AND last BETWEEN ? AND ? GROUP BY role',(now-35,now))}
            capacity=c.execute("SELECT count(*),coalesce(sum(t.millicores),0),coalesce(sum(t.logical_cpus),0) FROM worker_capacity t JOIN identities i ON i.id=t.id WHERE i.role='worker' AND i.active=1 AND i.last>0 AND i.last BETWEEN ? AND ? AND t.reported BETWEEN ? AND ?",(now-35,now,now-90,now)).fetchone()
            busy=c.execute("SELECT count(DISTINCT j.worker) FROM jobs j JOIN identities i ON i.id=j.worker JOIN campaigns a ON a.id=j.campaign WHERE j.state IN ('leased','verifying') AND j.deadline>? AND a.state='active' AND i.active=1 AND i.last>0 AND i.last BETWEEN ? AND ?",(now,now-35,now)).fetchone()[0]
            slot_stats=c.execute("SELECT coalesce(sum(coalesce(s.slots,1)),0),coalesce(sum(CASE WHEN i.last>0 AND i.last BETWEEN ? AND ? THEN coalesce(s.slots,1) ELSE 0 END),0) FROM identities i LEFT JOIN worker_slots s ON s.id=i.id WHERE i.role='worker' AND i.active=1",(now-35,now)).fetchone()
            live_leases=c.execute("SELECT count(*) FROM jobs j JOIN identities i ON i.id=j.worker JOIN campaigns a ON a.id=j.campaign WHERE j.state IN ('leased','verifying') AND j.deadline>? AND a.state='active' AND i.active=1 AND i.last>0 AND i.last BETWEEN ? AND ?",(now,now-35,now)).fetchone()[0]
            mem=c.execute("SELECT count(*),coalesce(sum(r.memory_mib),0),coalesce(sum(r.slots),0) FROM worker_resources r JOIN worker_capacity t ON t.id=r.id JOIN identities i ON i.id=r.id WHERE i.role='worker' AND i.active=1 AND i.last>0 AND i.last BETWEEN ? AND ? AND r.reported BETWEEN ? AND ? AND t.reported BETWEEN ? AND ?",(now-35,now,now-90,now,now-90,now)).fetchone()
            jobs={r[0]:r[1] for r in c.execute("SELECT j.state,count(*) FROM jobs j JOIN campaigns a ON a.id=j.campaign WHERE a.state='active' GROUP BY j.state")}
            total=c.execute("SELECT coalesce(sum(completed),0),coalesce(sum(failed),0) FROM identities WHERE role='worker'").fetchone()
            cached=c.execute("SELECT count(*) FROM jobs WHERE source='cache-exact'").fetchone()[0]
            unique=c.execute('SELECT count(*) FROM cache').fetchone()[0]
            # Timestamps are integral seconds. Use (now - 60, now] exactly once.
            summary = c.execute("""
                SELECT a.op, count(*),
                       sum(json_extract(j.payload,'$.hi') - json_extract(j.payload,'$.lo'))
                FROM events e JOIN jobs j ON j.id=json_extract(e.data,'$.job')
                JOIN campaigns a ON a.id=j.campaign
                WHERE json_extract(e.data,'$.kind')='commit'
                  AND json_extract(e.data,'$.at') > ? AND json_extract(e.data,'$.at') <= ?
                GROUP BY a.op
            """, (now-60,now)).fetchall()
            recent = sum(row[1] for row in summary)
            work = {row[0]:row[2] for row in summary}
            result={'verified_units_last_60s_by_op':work,'verified_fragments_last_60s':recent,'domain':'fzor-network-stats-v1','version':VERSION,'at':now,'window_seconds':35,'capacity_window_seconds':90,'requester_credentials':counts.get('requester',0),'requesters_recent':live.get('requester',0),'workers_registered':counts.get('worker',0),'workers_online':live.get('worker',0),'workers_busy':busy,'workers_capacity_reported':capacity[0],'workers_capacity_unknown':live.get('worker',0)-capacity[0],'reported_logical_cpus':capacity[2],'reported_cpu_millicores':capacity[1],'gpu_compute_supported':False,'ready_fragments':jobs.get('ready',0),'leased_fragments':jobs.get('leased',0),'verifying_fragments':jobs.get('verifying',0),'verified_worker_fragments':total[0],'failed_attempts':total[1],'cache_hits':cached,'cache_entries':unique,'own':{'role':role,'completed':own['completed'],'failed':own['failed']} if role=='worker' else {'role':role,'campaigns':c.execute('SELECT count(*) FROM campaigns WHERE owner=?',(identity,)).fetchone()[0]}}
            result.update(worker_slots_authorized=slot_stats[0],online_slots_authorized=slot_stats[1],live_leases=live_leases,reported_memory_mib=mem[1],workers_memory_reported=mem[0],reported_active_slots=mem[2])
        return sign(self.key,result)
    def contribution(self,worker,b):
        fields(b,'contract after limit')
        if b['contract']!=CONTRACT or not isinstance(b['after'],str) or not re.fullmatch(r'(?:[a-f0-9]{64})?',b['after']): raise ValueError('cursor')
        limit=integer(b['limit'],1,100)
        with self.read() as c:
            self.active(c,worker,'worker')
            rows=c.execute('SELECT address,receipt FROM contributions WHERE worker=? AND address>? ORDER BY address LIMIT ?',(worker,b['after'],limit+1)).fetchall()
            out=[]
            for row in rows[:limit]:
                env=loads(row['receipt']); data=verify(self.public,env)
                if data['worker']!=worker or data['address']!=row['address'] or data['domain']!='fzor-contribution-v1': raise ValueError('receipt integrity')
                out.append(env)
            return sign(self.key,{'domain':'fzor-contribution-page-v1','worker':worker,'at':self.now(),'receipts':out,'next':rows[limit-1]['address'] if len(rows)>limit else None})
    def route(self,path,envelope):
        routes={'/v1/create':('requester',self.create),'/v1/status':('requester',self.status),'/v1/stop':('requester',self.stop),'/v1/claim':('worker',self.claim),'/v1/heartbeat':('worker',self.heartbeat),'/v1/nack':('worker',self.nack),'/v1/submit':('worker',self.submit)}
        if path in ('/v1/network','/v1/worker-network'):
            role='requester' if path=='/v1/network' else 'worker'
            identity,b=self.authenticate(path,envelope,role); return self.network_stats(identity,b,role)
        if path=='/v1/contribution':
            identity,b=self.authenticate(path,envelope,'worker'); return self.contribution(identity,b)
        if path=='/v1/telemetry':
            identity,b=self.authenticate(path,envelope,'worker'); return self.telemetry(identity,b)
        if path not in routes: raise ValueError('unknown route')
        role,fn=routes[path]; id,b=self.authenticate(path,envelope,role); return fn(id,b)

def load(path):
    p=Path(path); return Coordinator(p/'compute.db',key_from((p/'signing.key').read_text().strip()))
def main():
    p=argparse.ArgumentParser(); p.add_argument('--data',required=True); s=p.add_subparsers(dest='cmd',required=True)
    q=s.add_parser('set-slots'); q.add_argument('id'); q.add_argument('slots',type=int); s.add_parser('init'); e=s.add_parser('enroll'); e.add_argument('identity'); e.add_argument('--sha256',required=True,help='expected fingerprint from independent trusted channel'); r=s.add_parser('revoke'); r.add_argument('id'); r=s.add_parser('enable'); r.add_argument('id'); r=s.add_parser('resume'); r.add_argument('id'); s.add_parser('status'); s.add_parser('checkpoint'); r=s.add_parser('check'); r.add_argument('anchor'); a=p.parse_args(); path=Path(a.data)
    if a.cmd=='init':
        path.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd=os.open(path/'signing.key',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as f: f.write(new_key()+'\n')
    net=load(path)
    if a.cmd=='init': out={'public':net.public,'contract':CONTRACT}
    elif a.cmd=='enroll':
        raw=Path(a.identity).read_bytes()
        if not __import__('hmac').compare_digest(__import__('hashlib').sha256(raw).hexdigest(),a.sha256.lower()): raise SystemExit('enrollment fingerprint mismatch')
        net.enroll(loads(raw)); out={'ok':True}
    elif a.cmd in ('revoke','enable','resume'): getattr(net,a.cmd)(a.id); out={'ok':True}
    elif a.cmd=='set-slots': net.set_slots(a.id,a.slots); out={'ok':True}
    elif a.cmd=='status': out=net.admin_status()
    elif a.cmd=='checkpoint': out=net.checkpoint()
    else: out={'ok':net.check_checkpoint(loads(Path(a.anchor).read_bytes()))}
    print(json.dumps(out,indent=2,ensure_ascii=False))
if __name__=='__main__': main()
