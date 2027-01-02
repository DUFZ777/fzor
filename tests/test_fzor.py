import json,tempfile,time,threading,unittest,os,sys,subprocess
from pathlib import Path
from protocol import *
from coordinator import Coordinator
from transport import Client,make_server,RemoteError
from network_view import fetch,page
from windows_guard import cpu_rate
from windows_init import checked

class StatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.t=int(time.time()); self.key=key_from(new_key()); self.net=Coordinator(Path(self.tmp.name)/'db',self.key,clock=lambda:self.t); self.keys={}
        for i,r in [('private-a','requester'),('private-b','requester'),('private-w','worker'),('private-x','worker')]:
            self.keys[i]=key_from(new_key()); self.net.enroll({'id':i,'role':r,'public':pub(self.keys[i])})
    def stats(self,i='private-a',role='requester'):
        return verify(self.net.public,self.net.network_stats(i,{'contract':CONTRACT},role))
    def report(self,i='private-w',cpus=8,cap=800):
        return self.net.telemetry(i,{'contract':CONTRACT,'logical_cpus':cpus,'cpu_millicores':cap})
    def test_registered_not_online(self):
        s=self.stats(); self.assertEqual((s['requester_credentials'],s['workers_registered'],s['workers_online']),(2,2,0)); self.assertEqual(s['reported_cpu_millicores'],0)
    def test_report_and_expire(self):
        self.report(); self.net.heartbeat('private-x',{'contract':CONTRACT}); s=self.stats(); self.assertEqual((s['workers_online'],s['workers_capacity_unknown'],s['reported_cpu_millicores']),(2,1,800)); self.t+=36; self.assertEqual(self.stats()['workers_online'],0)
    def test_stale_capacity_live_worker(self):
        self.report(); self.t+=91; self.net.heartbeat('private-w',{'contract':CONTRACT}); s=self.stats(); self.assertEqual((s['workers_online'],s['reported_cpu_millicores'],s['workers_capacity_unknown']),(1,0,1))
    def test_revoke_reenable(self):
        self.report(); self.net.revoke('private-w'); self.net.enable('private-w'); self.assertEqual(self.stats()['workers_online'],0); self.net.heartbeat('private-w',{'contract':CONTRACT}); self.assertEqual(self.stats()['workers_capacity_unknown'],1)
    def test_bounds_and_role(self):
        for cpus,cap in [(8,801),(8,1001),(0,1),(8,True),(8,0)]:
            with self.assertRaises(ValueError): self.report(cpus=cpus,cap=cap)
        with self.assertRaises(PermissionError): self.report(i='private-a')
    def test_aggregate_privacy(self):
        self.report(); v=json.dumps(self.stats()); self.assertNotIn('private-',v); self.assertNotIn('public',self.stats()); self.assertNotIn('private-',page(self.stats()).decode())
    def test_busy_verified_cache(self):
        self.report(); b={'op':OPS[0],'params':{'limit':1000,'chunk':1000},'public_confirmed':True,'request_id':'a'*32}; self.net.create('private-a',b); g=self.net.claim('private-w',{'contract':CONTRACT})['data']; self.assertEqual(self.stats()['workers_busy'],1); self.net.submit('private-w',{**{k:g[k] for k in ('job','lease','generation')},'result':compute(g['op'],g['payload'])}); s=self.stats(); self.assertEqual((s['workers_busy'],s['verified_worker_fragments'],s['verified_fragments_last_60s']),(0,1,1)); self.net.create('private-a',{**b,'request_id':'b'*32}); self.assertEqual(self.stats()['cache_hits'],1); self.assertEqual(self.stats()['verified_units_last_60s_by_op'],{OPS[0]:999}); self.t+=61; self.assertEqual(self.stats()['verified_fragments_last_60s'],0)
    def test_http_signed_stats(self):
        self.report(); server=make_server(self.net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        try:
            def c(i,r): return Client({'id':i,'role':r,'private':b64(self.keys[i].private_bytes_raw()),'coordinator_public':self.net.public,'url':f'http://127.0.0.1:{server.server_port}','allow_loopback_http':True})
            self.assertEqual(fetch(c('private-a','requester'))['requesters_recent'],1); self.assertEqual(fetch(c('private-w','worker'))['reported_cpu_millicores'],800)
            with self.assertRaises(RemoteError): c('private-a','requester').call('/v1/telemetry',{'contract':CONTRACT,'logical_cpus':8,'cpu_millicores':800})
        finally: server.shutdown(); server.server_close(); t.join()
    def test_restart_preserves_cache_and_stats(self):
        self.report(); n=Coordinator(Path(self.tmp.name)/'db',self.key,clock=lambda:self.t); self.assertEqual(verify(n.public,n.network_stats('private-a',{'contract':CONTRACT},'requester'))['reported_cpu_millicores'],800)
class WindowsTests(unittest.TestCase):
    def test_cpu_rate(self):
        self.assertEqual(cpu_rate(10,8),1000); self.assertEqual(cpu_rate(10,12),833); self.assertEqual(cpu_rate(10,64),156)
        for v in [(11,8),(0,8),(10,65),(True,8)]:
            with self.assertRaises(ValueError): cpu_rate(*v)
    def test_fingerprint(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'public'; f.write_bytes(b'example'); self.assertEqual(checked(f,hashlib.sha256(b'example').hexdigest()),b'example')
            with self.assertRaises(ValueError): checked(f,'0'*64)
    def test_no_data_page(self):
        self.assertIn('lang="en"', page(None).decode())
        self.assertIn("workers is unknown", page(None).decode())
        self.assertIn('Не означает ноль участников', page(None,lang="ru").decode())
        with self.assertRaises(ValueError):
            page(None,lang='other')

class LocalLabTests(unittest.TestCase):
    @unittest.skipIf(os.name=='nt','Linux integration only; native Windows lab is an explicit manual check')
    def test_one_real_worker_local_lab(self):
        from local_pc import run_lab
        with tempfile.TemporaryDirectory() as d:
            s=run_lab(d,[],show=False,require_capacity=False)
            self.assertEqual((s['workers_online'],s['verified_worker_fragments']),(1,1))
            self.assertEqual(s['workers_capacity_unknown'],1)
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_local_dashboard_marked(self):
        self.assertIn('LOCAL LAB',page(None,local_lab=True).decode())
        self.assertNotIn('LOCAL LAB',page(None).decode())
    def test_release_manifest_rejects_extra_files(self):
        import shutil,hashlib
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); f=p/'verify_release.py'; shutil.copyfile(Path(__file__).resolve().parents[1]/f.name,f)
            (p/'SHA256SUMS').write_text(hashlib.sha256(f.read_bytes()).hexdigest()+'  verify_release.py\n',encoding='ascii')
            args=[sys.executable,'-B',str(f)]
            self.assertEqual(subprocess.run(args,capture_output=True).returncode,0)
            (p/'unexpected.txt').write_text('unexpected',encoding='utf-8')
            self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
