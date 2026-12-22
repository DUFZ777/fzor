import contextlib, itertools, json, os, shutil, sqlite3, tempfile, threading, time, unittest, http.client
from pathlib import Path
from unittest.mock import Mock, patch
from fractions import Fraction
from protocol import *
from coordinator import Coordinator, Conflict, Busy
from transport import Client, make_server, RemoteError
from personal import Personal
from client import identity

class ProtocolTests(unittest.TestCase):
    def test_known_primes(self):
        for n,k in [(2,1),(10,4),(100,25),(1_000_000,78498)]: self.assertEqual(compute(OPS[0],{'lo':2,'hi':n+1})['count'],k)
    def test_variance_large_offset(self):
        p={'count':3001,'chunk':1000,'seed':7,'offset':10**15,'spread':5}; parts=split(OPS[1],p); r=reduce(OPS[1],[compute(OPS[1],v) for v in parts]); x=[p['offset']+mix(p['seed']+i)%p['spread'] for i in range(p['count'])]; mu=Fraction(sum(x),len(x)); ref=sum((z-mu)**2 for z in x)/len(x); got=r['population_variance']; self.assertEqual(Fraction(int(got['numerator']),int(got['denominator'])),ref)
    def test_variance_permutation(self):
        ps=split(OPS[1],{'count':3000,'chunk':1000,'seed':2,'offset':0,'spread':20}); rs=[compute(OPS[1],p) for p in ps]; self.assertTrue(all(reduce(OPS[1],q)==reduce(OPS[1],rs) for q in itertools.permutations(rs)))
    def test_single_value(self):
        r=reduce(OPS[1],[{'n':1,'sum':9,'sum_sq':81}]); self.assertIsNone(r['sample_variance']); self.assertEqual(r['population_variance']['numerator'],'0')
    def test_monte_carlo_partition(self):
        p={'count':10001,'chunk':1000,'seed':99}; r=reduce(OPS[2],[compute(OPS[2],x) for x in split(OPS[2],p)]); p['chunk']=100000; self.assertEqual(r,reduce(OPS[2],[compute(OPS[2],x) for x in split(OPS[2],p)])); self.assertLess(abs(float(r['pi_estimate']['approx'])-3.14159),.15)
    def test_address(self):
        a={'seed':1,'lo':0,'hi':1000}; self.assertEqual(address(OPS[2],a),address(OPS[2],dict(reversed(list(a.items()))))); self.assertNotEqual(address(OPS[2],a),address(OPS[2],{**a,'seed':2})); self.assertNotEqual(address(OPS[0],a),address(OPS[2],a))
    def test_duplicate_json(self):
        for v in ('{"a":1,"a":2}','{"x":NaN}','{"x":Infinity}'):
            with self.assertRaises(ValueError): loads(v)
    def test_disallowed_operations(self):
        with self.assertRaises(ValueError): compute('shell',{'code':'whoami'})
    def test_bounds(self):
        for p in ({'limit':10**12,'chunk':1000},{'limit':True,'chunk':1000},{'limit':10,'chunk':1},{'limit':100_000_000,'chunk':1000},{'limit':10,'chunk':1000,'prompt':'secret'}):
            with self.assertRaises(ValueError): split(OPS[0],p)
    def test_bad_result_schema(self):
        for v in ({'count':True},{'count':1.0},{'count':1001},{'count':1,'extra':'x'}):
            with self.assertRaises(ValueError): validate_result(OPS[0],{'lo':2,'hi':1000},v)
    def test_signature(self):
        k=key_from(new_key()); s=sign(k,{'x':1}); self.assertEqual(verify(pub(k),s),{'x':1}); s['data']['x']=2
        with self.assertRaises(Exception): verify(pub(k),s)
class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.path=Path(self.tmp.name); self.t=int(time.time()); self.key=key_from(new_key()); self.net=Coordinator(self.path/'net.db',self.key,clock=lambda:self.t,lease=3,verify_ttl=3); self.keys={}
        for i,r in [('a','requester'),('b','requester'),('w1','worker'),('w2','worker'),('w3','worker')]:
            self.keys[i]=key_from(new_key()); self.net.enroll({'id':i,'role':r,'public':pub(self.keys[i])})
    def body(self,op=OPS[0],params=None,rid=None): return {'op':op,'params':params or {'limit':4000,'chunk':1000},'public_confirmed':True,'request_id':rid or secrets.token_hex(16)}
    def create(self,owner='a',**kw): return self.net.create(owner,self.body(**kw))['id']
    def claim(self,w='w1'): return self.net.claim(w,{'contract':CONTRACT})
    def scope(self,g): return {k:g[k] for k in ('job','lease','generation')}
    def submit(self,g,w='w1',result=None): return self.net.submit(w,{**self.scope(g),'result':compute(g['op'],g['payload']) if result is None else result})
    def drain(self,w='w1'):
        while (env:=self.claim(w)) is not None: self.submit(env['data'],w)
    def status(self,cid,owner='a'): return self.net.status(owner,{'id':cid})['campaigns'][0]
    def test_full_manifest_and_cache(self):
        cid=self.create(); self.drain(); s=self.status(cid); self.assertEqual(s['state'],'done'); self.assertEqual(verify(self.net.public,s['manifest'])['result']['prime_count'],550); sig=s['manifest']; self.assertEqual(self.status(cid)['manifest'],sig); cid2=self.create(); self.assertEqual(self.status(cid2)['cached'],4); self.assertEqual(self.status(cid2)['state'],'done')
    def test_timeout_retry(self):
        cid=self.create(); g=self.claim()['data']; self.t+=3; self.net.reap(); h=self.claim('w2')['data']; self.assertEqual(h['job'],g['job']); self.assertGreater(h['generation'],g['generation']); self.assertRaises(Conflict,self.submit,g); self.submit(h,'w2'); self.drain('w2'); self.assertEqual(self.status(cid)['state'],'done')
    def test_demo_observes_recovery_during_status_request(self):
        from pilot_demo import _poll_demo

        # One campaign is already complete. The last outstanding fragment
        # of the other is reassigned, then committed during its status call.
        finished = self.create('b', params={'limit': 500, 'chunk': 1000})
        self.drain('w3')
        current = self.create(params={'limit': 1000, 'chunk': 1000})
        lost = self.claim('w1')['data']
        self.t += 3
        self.net.reap()
        replacement = self.claim('w2')['data']
        self.assertEqual(replacement['job'], lost['job'])

        def finish_and_report(path, body):
            self.assertEqual(path, '/v1/status')
            self.submit(replacement, 'w2')
            return self.net.status('a', body)

        first, second = Mock(spec=Client), Mock(spec=Client)
        first.call.side_effect = finish_and_report
        second.call.return_value = self.net.status('b', {'id': finished})
        statuses, job = _poll_demo(self.net, ((first, current), (second, finished)), lost['job'])
        self.assertEqual([s['state'] for s in statuses], ['done', 'done'])
        self.assertEqual((job['state'], job['worker']), ('committed', 'w2'))
        self.assertGreater(job['generation'], lost['generation'])

    def test_heartbeat_no_extension(self):
        self.create(); g=self.claim()['data']; self.t+=2; self.net.heartbeat('w1',{'contract':CONTRACT}); self.t+=1; self.net.reap(); self.assertEqual(self.claim('w2')['data']['job'],g['job'])
    def test_bad_result_quarantine(self):
        cid=self.create(); g=self.claim()['data']; out=self.submit(g,result={'count':0}); self.assertEqual(out['status'],'rejected'); self.assertRaises(PermissionError,self.claim); self.assertEqual(self.status(cid)['counts'].get('committed',0),0); self.assertEqual(self.net.admin_status()['nodes'][2]['bad'],1); self.drain('w2'); self.assertEqual(self.status(cid)['state'],'done')
    def test_wrong_worker(self):
        self.create(); g=self.claim()['data']; self.assertRaises(Conflict,self.submit,g,'w2')
    def test_ack_replay_idempotent(self):
        self.create(); g=self.claim()['data']; self.submit(g); self.assertTrue(self.submit(g)['duplicate']); self.assertEqual(self.net.admin_status()['nodes'][2]['completed'],1)
    def test_claim_one_at_time(self):
        self.create(); self.claim(); self.assertIsNone(self.claim())
    def test_revocation_fences(self):
        self.create(); g=self.claim()['data']; self.net.revoke('w1'); self.assertRaises(PermissionError,self.submit,g); self.assertEqual(self.claim('w2')['data']['job'],g['job'])
    def test_cancel_fences(self):
        cid=self.create(); g=self.claim()['data']; self.net.stop('a',{'id':cid}); self.assertRaises(Conflict,self.submit,g); self.assertEqual(self.status(cid)['state'],'cancelled'); self.assertIsNone(self.claim('w2'))
    def test_isolation(self):
        cid=self.create(); self.assertEqual(self.net.status('b',{'id':cid})['campaigns'],[]); self.assertRaises(Conflict,self.net.stop,'b',{'id':cid}); self.assertRaises(PermissionError,self.net.create,'w1',self.body())
    def test_requester_revoked(self):
        cid=self.create(); g=self.claim()['data']; self.net.revoke('a'); self.assertRaises(Conflict,self.submit,g); self.assertRaises(PermissionError,self.net.status,'a',{'id':cid})
    def test_signed_nonce_replay(self):
        p='/v1/create'; env=request(self.keys['a'],'a',p,self.body()); self.net.route(p,env); self.assertRaises(PermissionError,self.net.route,p,env)
    def test_signature_scope(self):
        p='/v1/create'; env=request(self.keys['b'],'a',p,self.body()); self.assertRaises(PermissionError,self.net.route,p,env)
    def test_clock_skew(self):
        p='/v1/create'; d=request(self.keys['a'],'a',p,self.body())['data']; d['ts']-=30; self.net.route(p,sign(self.keys['a'],d)); d['ts']-=200; d['nonce']=secrets.token_hex(16); self.assertRaises(PermissionError,self.net.route,p,sign(self.keys['a'],d))
    def test_create_idempotent(self):
        b=self.body(); a=self.net.create('a',b); self.assertEqual(a,self.net.create('a',b)); b['params']['limit']=2000; self.assertRaises(Conflict,self.net.create,'a',b)
    def test_queue_limit(self):
        for _ in range(3): self.create()
        self.assertRaises(Busy,self.create)
    def test_fair_owners(self):
        a=self.create(); b=self.create('b'); g=self.claim()['data']; h=self.claim('w2')['data']; self.assertNotEqual(g['job'].split(':')[0],h['job'].split(':')[0]); self.assertEqual({g['job'].split(':')[0],h['job'].split(':')[0]},{a,b})
    def test_no_priority_for_poll_only(self):
        self.net.heartbeat('w1',{'contract':CONTRACT}); self.t+=10; self.net.heartbeat('w1',{'contract':CONTRACT}); self.create(); self.assertIsNotNone(self.claim('w2'))
    def test_one_worker_cannot_exhaust_job(self):
        self.create(params={'limit':1000,'chunk':1000}); g=self.claim()['data']; self.net.nack('w1',self.scope(g)); g=self.claim()['data']; self.net.nack('w1',self.scope(g)); self.assertIsNone(self.claim()); self.assertIsNotNone(self.claim('w2'))
    def test_review_and_resume(self):
        self.net.revoke('w2'); self.net.revoke('w3'); cid=self.create(params={'limit':1000,'chunk':1000});
        for _ in range(2): self.net.nack('w1',self.scope(self.claim()['data']))
        self.assertEqual(self.status(cid)['state'],'review'); self.net.resume(cid); self.drain(); self.assertEqual(self.status(cid)['state'],'done')
    def test_restart_persistence(self):
        cid=self.create(); g=self.claim()['data']; self.net=Coordinator(self.path/'net.db',self.key,clock=lambda:self.t,lease=3,verify_ttl=3); self.submit(g); self.drain(); self.assertEqual(self.status(cid)['state'],'done')
    def test_checkpoint_detects_rollback(self):
        old=self.net.checkpoint(); self.create(); newer=self.net.checkpoint(); self.assertTrue(self.net.check_checkpoint(old)); self.assertTrue(self.net.check_checkpoint(newer));
        with self.net.tx() as c: c.execute('DELETE FROM events WHERE seq>?',(old['data']['seq'],))
        self.assertRaises(ValueError,self.net.check_checkpoint,newer)
    def test_verification_outside_write_lock(self):
        self.create(); g=self.claim()['data']; actual=compute(g['op'],g['payload']); entered=threading.Event(); release=threading.Event(); result=[]
        def fake(*_): entered.set(); release.wait(2); return actual
        def run(): result.append(self.submit(g,result=actual))
        with patch('coordinator.compute',fake):
            t=threading.Thread(target=run); t.start(); self.assertTrue(entered.wait(2)); st=time.monotonic(); self.assertIsNotNone(self.claim('w2')); self.assertLess(time.monotonic()-st,1); release.set(); t.join(3)
        self.assertEqual(result[0]['status'],'committed')
    def test_revocation_during_verification(self):
        self.create(); g=self.claim()['data']; actual=compute(g['op'],g['payload']); entered=threading.Event(); release=threading.Event(); errors=[]
        def fake(*_): entered.set(); release.wait(2); return actual
        def run():
            try: self.submit(g,result=actual)
            except Exception as e: errors.append(e)
        with patch('coordinator.compute',fake):
            t=threading.Thread(target=run); t.start(); self.assertTrue(entered.wait(2)); self.net.revoke('w1'); release.set(); t.join(3)
        self.assertTrue(isinstance(errors[0],PermissionError)); self.assertEqual(self.claim('w2')['data']['job'],g['job'])
    def test_cache_integrity(self):
        self.create(); self.drain();
        with self.net.tx() as c: c.execute("UPDATE cache SET result='{}'")
        self.assertRaises(ValueError,self.create)
    def test_wal_and_readonly_status(self):
        cid=self.create(); self.drain(); before=self.net.checkpoint(); self.status(cid); self.assertEqual(self.net.checkpoint(),before)
        with self.net.read() as c: self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0],'wal'); self.assertRaises(sqlite3.OperationalError,c.execute,'DELETE FROM jobs')
    def test_http_real(self):
        server=make_server(self.net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        try:
            cfg={'private':b64(self.keys['a'].private_bytes_raw()),'id':'a','url':'http://127.0.0.1:'+str(server.server_port),'coordinator_public':self.net.public,'allow_loopback_http':True}; c=Client(cfg); cid=c.call('/v1/create',self.body())['id']; self.assertEqual(c.call('/v1/status',{'id':cid})['campaigns'][0]['id'],cid); self.assertRaises(RemoteError,c.call,'/v1/claim',{'contract':CONTRACT})
        finally: server.shutdown(); server.server_close(); t.join(2)
    def test_http_body_bounds(self):
        server=make_server(self.net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        try:
            h=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=2); h.request('POST','/v1/create',body=b'',headers={'Content-Length':str(MAX_BODY+1),'Content-Type':'application/json'}); r=h.getresponse(); self.assertEqual(r.status,413); r.read(); h.close()
            h=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=2); h.request('POST','/v1/create',body=b'{}',headers={'Transfer-Encoding':'chunked','Content-Type':'application/json'},encode_chunked=True); r=h.getresponse(); self.assertEqual(r.status,400); r.read(); h.close()
        finally: server.shutdown(); server.server_close(); t.join(2)
    def test_http_external_forbidden(self):
        cfg={'private':new_key(),'id':'a','url':'http://example.org','coordinator_public':self.net.public,'allow_loopback_http':True}; self.assertRaises(ValueError,Client,cfg); self.assertRaises(ValueError,make_server,self.net,'0.0.0.0',0)
class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.path=Path(self.tmp.name); self.p=Personal.init(self.path)
    def test_private_note(self):
        marker='CANARY-PRIVATE-39485'; self.p.add(marker); self.assertEqual(self.p.search('CANARY')[0]['text'],marker); self.assertFalse(any(marker.encode() in p.read_bytes() for p in self.path.glob('personal.db*')))
    def test_key_encrypted(self):
        self.p.configure('openai','test-model','CANARY-KEY-994','1','2',512,4096); self.assertFalse(any(b'CANARY-KEY-994' in p.read_bytes() for p in self.path.glob('personal.db*'))); self.assertEqual(self.p.status()['models']['openai'],'test-model')
    def test_default_budget_denies(self):
        self.p.configure('openai','test','key','1','2',512,4096); self.assertRaises(ValueError,self.p.ask,'openai','hello',True,lambda *_:None)
    def test_reservation_and_empty_usage(self):
        self.p.configure('xai','test','key','1','2',512,4096); self.p.budget(4608,5120); x=self.p.ask('xai','hello',True,lambda *_:{'status':'empty_visible_response:length','text':'','usage':{'total_tokens':512}}); self.assertEqual(x['usage']['total_tokens'],512); self.assertEqual(self.p.status()['reserved_microusd'],5120); self.assertRaises(ValueError,self.p.ask,'xai','hello',True,lambda *_:None)
    def test_failed_call_keeps_reservation(self):
        self.p.configure('gemini','test','key','1','2',512,4096); self.p.budget(10000,10000)
        def bad(*_): raise OSError('secret')
        self.assertRaises(RuntimeError,self.p.ask,'gemini','hello',True,bad); self.assertEqual(self.p.status()['reserved_tokens'],4608)
    def test_parallel_budget_atomic(self):
        for p in ('openai','xai'): self.p.configure(p,'test','key','1','2',512,4096)
        self.p.budget(4608,5120)
        with patch('personal.provider_call',lambda *_:{'status':'ok','text':'hello','usage':{}}):
            r=self.p.compare(['openai','xai'],'hello',True)
        self.assertEqual(sum(v['status']=='ok' for v in r),1); self.assertEqual(self.p.status()['reserved_tokens'],4608)
    def test_explicit_consent(self):
        self.assertRaises(ValueError,self.p.ask,'openai','private',False,lambda *_:None)
if __name__=='__main__': unittest.main()
