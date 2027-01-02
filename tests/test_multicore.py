import os,tempfile,threading,time,unittest,sys,subprocess
from pathlib import Path
from unittest.mock import patch
from protocol import *
from coordinator import Coordinator,Conflict
from transport import Client,make_server
from worker import run_parallel
from quota_guard import verify_worker_cap,worker_limits
from windows_guard import modern_cpu_rate
from control_panel import settings,atomic_json,metric_rows

class MultiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.net=Coordinator(self.d/'db',key_from(new_key()))
        self.keys={}
        for i,r in [('w','worker'),('w2','worker'),('r','requester')]:
            k=key_from(new_key());self.keys[i]=k
            self.net.enroll({'id':i,'role':r,'public':pub(k)})
    def campaign(self,seed=10,n=4000,chunk=1000):
        return self.net.create('r',{'op':OPS[2],'params':{'count':n,'chunk':chunk,'seed':seed},'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
    def grant(self,w='w'): 
        g=self.net.claim(w,{'contract':CONTRACT})
        return g['data'] if g else None
    def stats(self): return verify(self.net.public,self.net.network_stats('r',{'contract':CONTRACT},'requester'))
    def test_default_one_and_admin_cap(self):
        self.campaign();self.assertIsNotNone(self.grant());self.assertIsNone(self.grant())
        self.net.set_slots('w',3);self.assertIsNotNone(self.grant());self.assertIsNotNone(self.grant());self.assertIsNone(self.grant())
        self.assertEqual(self.stats()['live_leases'],3)
        self.assertEqual(self.stats()['workers_online'],1)
        with self.assertRaises(Conflict): self.net.set_slots('w',1)
        with self.assertRaises(ValueError): self.net.set_slots('w',17)
        with self.assertRaises(PermissionError): self.net.set_slots('r',2)
    def test_multislot_telemetry_bounds(self):
        b={'contract':CONTRACT,'logical_cpus':12,'cpu_millicores':6000,'memory_mib':4096,'slots':6}
        with self.assertRaises(ValueError):self.net.telemetry('w',b)
        self.net.set_slots('w',6); self.net.telemetry('w',b); s=self.stats()
        self.assertEqual((s['workers_online'],s['reported_cpu_millicores'],s['reported_memory_mib'],s['online_slots_authorized']),(1,6000,4096,6))
        for bad in [{'cpu_millicores':6001},{'slots':7},{'memory_mib':999999},{'logical_cpus':5}]:
            with self.assertRaises(ValueError): self.net.telemetry('w',{**b,**bad})
        self.net.set_slots('w',2);s=self.stats();self.assertEqual((s['reported_cpu_millicores'],s['reported_memory_mib']),(0,0))
    def test_quarantine_releases_all(self):
        self.campaign();self.net.set_slots('w',3)
        grants=[self.grant() for _ in range(3)]
        g=grants[0];bad=compute(g['op'],g['payload']);bad['hits']=0 if bad['hits'] else 1
        self.assertEqual(self.net.submit('w',{**{k:g[k] for k in ('job','lease','generation')},'result':bad})['status'],'rejected')
        with self.net.read() as c:self.assertEqual(c.execute("SELECT count(*) FROM jobs WHERE worker='w' AND state IN ('leased','verifying')").fetchone()[0],0)
        self.assertIsNotNone(self.grant('w2'))
    def test_concurrent_claim_atomic(self):
        self.campaign();self.net.set_slots('w',2)
        out=[]; ts=[threading.Thread(target=lambda:out.append(self.grant())) for _ in range(8)]
        for t in ts:t.start()
        for t in ts:t.join()
        self.assertEqual(sum(x is not None for x in out),2)
    def test_real_parallel_compute(self):
        # Linux/container runner cannot exercise OS cgroups; inject a *test-only* guard.
        # The real CLI never accepts this injection.
        self.net.set_slots('w',3)
        server=make_server(self.net,'127.0.0.1',0);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        stop=threading.Event(); errors=[]
        cfg={'id':'w','role':'worker','private':b64(self.keys['w'].private_bytes_raw()),'coordinator_public':self.net.public,'url':f'http://127.0.0.1:{server.server_port}','allow_loopback_http':True}
        params={'count':3000000,'chunk':1000000,'seed':117}
        cid=self.net.create('r',{'op':OPS[2],'params':params,'public_confirmed':True,'request_id':secrets.token_hex(16)})['id']
        real=compute
        def guarded():
            try: run_parallel(cfg,3,lambda:{'logical_cpus':4,'cpu_millicores':3000,'slots':3,'memory_mib':1024},stop)
            except BaseException as e: errors.append(e)
        w=threading.Thread(target=guarded);w.start()
        peak=0;until=time.monotonic()+80
        try:
            while time.monotonic()<until:
                with self.net.read() as c:
                    row=c.execute('SELECT state,manifest FROM campaigns WHERE id=?',(cid,)).fetchone()
                    peak=max(peak,c.execute("SELECT count(*) FROM jobs WHERE state IN ('leased','verifying')").fetchone()[0])
                if row['state']=='done':break
                if errors:raise errors[0]
                time.sleep(.04)
            self.assertEqual(row['state'],'done')
            self.assertGreaterEqual(peak,2); self.assertLessEqual(peak,3)
            s=self.stats();self.assertEqual((s['workers_online'],s['verified_worker_fragments']),(1,3))
            self.assertEqual(verify(self.net.public,loads(row['manifest']))['result'],reduce(OPS[2],[real(OPS[2],p) for p in split(OPS[2],params)]))
            print('Observed parallel leases:',peak,flush=True)
        finally:
            stop.set();w.join(100);server.shutdown();server.server_close();t.join()
        self.assertFalse(errors)

class ResourceTests(unittest.TestCase):
    @unittest.skipIf(os.name=='nt','Linux cgroup files')
    def test_actual_cgroup_caps(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'cpu.max').write_text('600000 100000');(p/'memory.max').write_text(str(4096*1024**2))
            with patch('quota_guard.cgroup_dir',return_value=p),patch('os.sched_getaffinity',return_value=set(range(12))):
                self.assertEqual(verify_worker_cap(600,6,4096)['cpu_millicores'],6000)
                for cpu,mem in [('max 100000',str(4096*1024**2)),('600001 100000',str(4096*1024**2)),('600000 100000','max'),('600000 100000',str(4096*1024**2+1))]:
                    (p/'cpu.max').write_text(cpu);(p/'memory.max').write_text(mem)
                    with self.assertRaises(ValueError): verify_worker_cap(600,6,4096)
    def test_resource_validation(self):
        self.assertEqual(settings(50,4096,12),{'cpu_percent':50,'memory_mib':4096,'slots':6,'cpu_quota':600})
        for v in [(101,4096,12),(50,256,12),(100,4096,32),(0,1000,12)]:
            with self.assertRaises(ValueError):settings(*v)
        for v in [(601,6,4096),(600,7,4096),(0,1,128),(100,1,0)]:
            with self.assertRaises(ValueError):worker_limits(*v)
        self.assertEqual(modern_cpu_rate(50,12,6),5000)
        with self.assertRaises(ValueError):modern_cpu_rate(50,12,7)
    def test_atomic_settings_and_unknown_stats(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'settings.json';atomic_json(p,{'cpu_percent':25,'memory_mib':1024});self.assertEqual(loads(p.read_bytes())['cpu_percent'],25);self.assertEqual(len(list(Path(d).iterdir())),1)
        self.assertIn('not zero nodes',metric_rows(None))
        self.assertIn('—',metric_rows({'at':time.time(),'version':'old','workers_online':1}))

class ControlHTTPTests(unittest.TestCase):
    def test_local_panel_csrf_and_save(self):
        import http.client
        from control_panel import make_control_server
        class Fake:
            saved=None; logical=12; message=''
            def status(self):return 'stopped'
            def snapshot(self):return None
            def save(self,p,m,c): self.saved=settings(p,m,self.logical)
        f=Fake();s,token=make_control_server(f,0)
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
        origin=f'http://127.0.0.1:{s.server_port}'
        try:
            def call(method,path,body=None,headers=None):
                c=http.client.HTTPConnection('127.0.0.1',s.server_port,timeout=5);c.request(method,path,body,headers or {});r=c.getresponse(); data=r.read();status=r.status;c.close();return status,data
            self.assertEqual(call('GET','/wrong')[0],404)
            st,raw=call('GET','/'+token)
            self.assertEqual(st,200);self.assertIn(b'My compute contribution',raw);self.assertIn(b'No signed snapshot',raw)
            body='action=save&percent=50&memory=4096&consent=yes'
            h={'Content-Type':'application/x-www-form-urlencoded'}
            # Repeated rejected form posts must return 403 on Windows as well.
            for _ in range(8):
                for denied in (h, {**h,'Origin':'https://evil.example'},
                               {**h,'Origin':origin,'Host':'evil.example'}):
                    self.assertEqual(call('POST','/'+token,body,denied), (403, b'Forbidden'))
                    self.assertIsNone(f.saved)
            self.assertEqual(call('POST','/'+token,body,{**h,'Origin':origin})[0],303)
            self.assertEqual(f.saved['slots'],6)
        finally:s.shutdown();s.server_close();t.join()
