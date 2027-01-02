import hashlib, http.client, json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch
from protocol import *
from coordinator import Coordinator
from transport import Client, make_server
from worker import finish_step

ROOT=Path(__file__).resolve().parents[1]
class RC2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.d=Path(self.tmp.name)
        self.key=key_from(new_key()); self.net=Coordinator(self.d/'db',self.key)
        self.client=Client({'private':new_key(),'id':'w','url':'http://127.0.0.1:1','coordinator_public':self.net.public,'allow_loopback_http':True})
    def grant(self,issued,lease=45):
        p={'lo':2,'hi':1000}; return {'domain':CONTRACT,'worker':'w','job':'j','lease':'l','generation':1,'address':address(OPS[0],p),'op':OPS[0],'payload':p,'issued_at':issued,'expires_at':issued+lease,'lease_seconds':lease}
    def test_expired_signed_grant(self):
        now=int(time.time()); g=self.grant(now-45)
        with self.assertRaisesRegex(ValueError,'expired'): self.client.check_grant(sign(self.key,g))
    def test_valid_signed_grant(self):
        g=self.grant(int(time.time())); self.assertEqual(self.client.check_grant(sign(self.key,g)),g)
    def test_worker_respects_remaining_deadline(self):
        g=self.grant(int(time.time())-43)
        with patch('worker.run_part',side_effect=TimeoutError) as compute_mock, patch.object(self.client,'call',return_value={'ok':True}) as rpc:
            self.assertEqual(finish_step(self.client,g,{'job':'j','lease':'l','generation':1},time.monotonic()),'nack')
            compute_mock.assert_not_called(); rpc.assert_called_once()
    def test_peer_allowlist_before_handler(self):
        server=make_server(self.net,'127.0.0.1',0,peers=['127.0.0.1']); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        try:
            self.assertFalse(server.verify_request(None,('127.0.0.2',10000)))
            self.assertTrue(server.verify_request(None,('127.0.0.1',10000)))
            c=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=2); c.request('GET','/health'); self.assertEqual(c.getresponse().status,200); c.close()
            with socket.create_connection(('127.0.0.1',server.server_port),timeout=2,source_address=('127.0.0.2',0)) as s:
                s.sendall(b'GET /health HTTP/1.0\r\n\r\n')
                try: self.assertEqual(s.recv(1024),b'')
                except ConnectionResetError: pass
        finally: server.shutdown(); server.server_close(); t.join(3)
    def test_invalid_peers(self):
        for peers in ([],['8.8.8.8'],['127.0.0.'+str(i) for i in range(1,7)]):
            with self.assertRaises(ValueError): make_server(self.net,'127.0.0.1',0,peers=peers)
        with self.assertRaisesRegex(ValueError,'allowlist'): make_server(self.net,'10.0.0.1',0)
    def test_enrollment_digest(self):
        d=self.d/'cli'; cmd=[sys.executable,'-B',str(ROOT/'coordinator.py'),'--data',str(d)]; subprocess.run(cmd+['init'],check=True,capture_output=True)
        p=self.d/'r.public.json'; raw=canonical({'id':'r','role':'requester','public':pub(self.key)})+b'\n'; p.write_bytes(raw)
        for args in ([],['--sha256','0'*64]):
            r=subprocess.run(cmd+['enroll',str(p)]+args,capture_output=True); self.assertNotEqual(r.returncode,0)
        r=subprocess.run(cmd+['enroll',str(p),'--sha256',hashlib.sha256(raw).hexdigest()],capture_output=True); self.assertEqual(r.returncode,0,r.stderr)
    def test_cli_rejects_bad_anchor(self):
        d=self.d/'anchor'; cmd=[sys.executable,'-B',str(ROOT/'coordinator.py'),'--data',str(d)]; subprocess.run(cmd+['init'],check=True,capture_output=True)
        anchor=self.d/'wrong.json'; anchor.write_bytes(canonical(self.net.checkpoint()))
        r=subprocess.run([sys.executable,'-B',str(ROOT/'transport.py'),'--data',str(d),'--anchor',str(anchor),'--port','0'],capture_output=True,timeout=5); self.assertNotEqual(r.returncode,0)
    def test_benchmark_cold_warm_http(self):
        from benchmark_pilot import campaign, summary
        rk=key_from(new_key()); wk=key_from(new_key())
        self.net.enroll({'id':'r','role':'requester','public':pub(rk)}); self.net.enroll({'id':'w','role':'worker','public':pub(wk)})
        server=make_server(self.net,'127.0.0.1',0,peers=['127.0.0.1']); t=threading.Thread(target=server.serve_forever,daemon=True); t.start(); url='http://127.0.0.1:'+str(server.server_port)
        def cli(k,id): return Client({'private':b64(k.private_bytes_raw()),'id':id,'url':url,'coordinator_public':self.net.public,'allow_loopback_http':True})
        r,w=cli(rk,'r'),cli(wk,'w'); stop=threading.Event(); errors=[]
        def work():
            try:
                while not stop.is_set():
                    e=w.call('/v1/claim',{'contract':CONTRACT})
                    if e is None: stop.wait(.03); continue
                    g=w.check_grant(e); w.call('/v1/submit',{**{k:g[k] for k in ('job','lease','generation')},'result':compute(g['op'],g['payload'])})
            except Exception as exc: errors.append(exc)
        tw=threading.Thread(target=work,daemon=True); tw.start()
        try:
            p={'count':2000,'chunk':1000,'seed':88,'offset':10**15,'spread':50}; cold=campaign(r,OPS[1],p,10); warm=campaign(r,OPS[1],p,10)
            self.assertEqual((cold['cached'],warm['cached']),(0,2)); self.assertEqual(cold['result'],warm['result']); self.assertEqual(summary([1,2,3])['p95_ms'],3); self.assertFalse(errors)
        finally: stop.set(); tw.join(3); server.shutdown(); server.server_close(); t.join(3)
    def test_ntp_preflight_fails_closed(self):
        import shutil
        if not shutil.which('bash') or os.name!='posix': self.skipTest('POSIX bash only')
        mock=self.d/'timedatectl'; mock.write_text('#!/bin/sh\necho no\n'); mock.chmod(0o755)
        env={**os.environ,'PATH':str(self.d)+os.pathsep+os.environ.get('PATH','')}
        p=subprocess.run(['bash',str(ROOT/'preflight.sh'),'worker'],env=env,capture_output=True)
        self.assertNotEqual(p.returncode,0); self.assertIn(b'NTP is not synchronized',p.stdout)
