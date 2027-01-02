import json, tempfile, time, unittest, subprocess, sys
from pathlib import Path
from probe import quota_string
from quota_guard import check_limit,cgroup_dir,verify_slice
from unittest.mock import patch
from route_compute import decide,shape,target
from protocol import VERSION,CONTRACT,OPS

class QuotaTests(unittest.TestCase):
    def test_integer_quota(self):
        self.assertEqual(quota_string(80.0),'80%')
        self.assertEqual(quota_string(40.999),'40%')
        self.assertEqual(quota_string(100),'100%')
    def test_subpercent_and_invalid(self):
        for v in (0,.99,101,float('nan'),float('inf')):
            with self.assertRaises(ValueError): quota_string(v)
    def test_actual_cap(self):
        self.assertEqual(check_limit('80000 100000',80),80)
        self.assertEqual(check_limit('40000 100000',80),40)
    def test_unlimited_and_overcap(self):
        for s in ('max 100000','80001 100000','0 100000','80000 0','invalid'):
            with self.subTest(s=s),self.assertRaises(ValueError): check_limit(s,80)
    def test_consent_cap_format(self):
        for v in ('80.000','0','101','80%','None'):
            with self.assertRaises(ValueError): check_limit('1 100000',v)
    def test_cgroup_path(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'proc/self'; p.mkdir(parents=True); b=Path(d)/'cgroup'; b.mkdir(); (b/'service').mkdir()
            (p/'cgroup').write_text('0::/service\n'); self.assertEqual(cgroup_dir(proc=p.parent,base=b),b/'service')
            for v in ('0::/\n','0::/../escape\n','1:cpu:/service\n'):
                (p/'cgroup').write_text(v)
                with self.assertRaises(ValueError): cgroup_dir(proc=p.parent,base=b)

    def test_slice_cap(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'oros.slice'/'oros-pilot.slice'; leaf=p/'worker.service'; leaf.mkdir(parents=True)
            (p/'cpu.max').write_text('80000 100000')
            with patch('quota_guard.cgroup_dir',return_value=leaf):
                self.assertEqual(verify_slice('80')['actual_slice_percent_of_one_cpu'],80)
                with self.assertRaises(ValueError): verify_slice('40')
                (p/'cpu.max').write_text('max 100000')
                with self.assertRaises(ValueError): verify_slice('80')
            with patch('quota_guard.cgroup_dir',return_value=Path(d)/'other.service'):
                with self.assertRaises(ValueError): verify_slice('80')

class RoutingTests(unittest.TestCase):
    op=OPS[1]; params={'count':16000,'chunk':1000,'seed':88,'offset':10**15,'spread':50}; ctx={'machine':'mock'}; now=100000
    def evidence(self,cold=4680,local=10):
        return {'version':VERSION,'contract':CONTRACT,'context':self.ctx,'target':'test','shape':shape(self.op,self.params),'measured_at':self.now,'pairs':[{'seed':i,'local_ms':local,'cold_ms':cold,'warm_ms':44,'shards':16,'cold_cached':0,'warm_cached':16} for i in range(30)]}
    def route(self,e=None,allowed=True,params=None,network_target='test'):
        return decide(self.op,params or self.params,e,self.ctx,self.now,allowed,network_target)[0]
    def test_report_shape_local(self): self.assertEqual(self.route(self.evidence()),'local')
    def test_no_consent_or_evidence(self):
        self.assertEqual(self.route(),'local'); self.assertEqual(self.route(self.evidence(cold=1),False),'local')
    def test_measured_advantage(self):
        self.assertEqual(self.route(self.evidence(cold=7.9)),'shared'); self.assertEqual(self.route(self.evidence(cold=8)),'local')
    def test_wrong_profile_target_or_shape(self):
        self.assertEqual(self.route(self.evidence(cold=1),network_target='different'),'local')
        self.assertEqual(self.route(self.evidence(cold=1),params={**self.params,'chunk':2000}),'local')
    def test_stale_bad_version_and_incomplete(self):
        for update in ({'measured_at':0},{'version':'old'},{'pairs':[]}):
            self.assertEqual(self.route({**self.evidence(cold=1),**update}),'local')
    def test_invalid_timings_and_cache(self):
        for k,v in [('cold_ms',float('nan')),('local_ms',0),('cold_cached',1),('warm_cached',0)]:
            e=self.evidence(cold=1); e['pairs'][0][k]=v; self.assertEqual(self.route(e),'local')
    def test_target_excludes_secret(self):
        cfg={'role':'requester','url':'https://example.test','id':'r','coordinator_public':'a','private':'x'}
        self.assertEqual(target(cfg),target({**cfg,'private':'y'})); self.assertNotEqual(target(cfg),target({**cfg,'coordinator_public':'b'}))
    def test_cli_local_exact(self):
        f=Path(__file__).resolve().parents[1]/'route_compute.py'
        r=subprocess.run([sys.executable,'-B',str(f),self.op,json.dumps(self.params)],check=True,capture_output=True,text=True)
        out=json.loads(r.stdout); self.assertEqual(out['route'],'local'); self.assertEqual(out['result']['population_variance']['numerator'],'13460581959')
    def test_cli_shared_requires_consent(self):
        f=Path(__file__).resolve().parents[1]/'route_compute.py'
        r=subprocess.run([sys.executable,'-B',str(f),self.op,json.dumps(self.params),'--mode','shared'],capture_output=True); self.assertNotEqual(r.returncode,0)
