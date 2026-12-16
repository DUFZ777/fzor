import json, tempfile, time, socket, threading, unittest
from pathlib import Path
from unittest.mock import patch
from protocol import *
from neural_registry import *
from compute_plan import execute
from coordinator import Coordinator
from transport import make_server, Client, RemoteError
from contribution_view import fetch

class PlanTests(unittest.TestCase):
    def raw(self,**params): return canonical({'schema':'fzor-compute-plan-v1','op':OPS[0],'params':{'limit':10000,'chunk':10000,**params}})
    def test_preview_and_confirm(self):
        p=execute(self.raw()); self.assertFalse(p['executed']); self.assertEqual(execute(self.raw(),p['digest'])['result'],{'prime_count':1229})
    def test_changed_approval(self):
        with self.assertRaises(ValueError): execute(self.raw(limit=10001),execute(self.raw())['digest'])
    def test_invalid_plans(self):
        for p in (b'{"schema":"fzor-compute-plan-v1","op":"shell","params":{}}',b'{"schema":"fzor-compute-plan-v1","op":"prime-count-v1","params":{"limit":1000,"chunk":1000},"code":"x"}', self.raw(limit=True), self.raw(limit=1e300), b'x'*4097):
            with self.assertRaises(ValueError): execute(p)
    def test_budget(self):
        p=self.raw(limit=2_000_000); v=execute(p); self.assertRaises(ValueError,execute,p,v['digest'])
    def test_nonfinite_float(self):
        for v in (b'1e999',b'-1e999',b'NaN',b'Infinity'):
            with self.assertRaises(ValueError): loads(v)

class RegistryTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d=Path(t.name); self.k=key_from(new_key())
        for stage in STAGES: (self.d/(stage+'.safetensors')).write_bytes(stage.encode())
        self.env=create_manifest(self.d,self.k); self.raw=canonical(self.env); (self.d/'manifest.json').write_bytes(self.raw)
    def test_pinned_manifest_and_shard(self):
        m=load_manifest(self.d,pub(self.k),digest(self.raw)); self.assertEqual(load_shard(self.d,m,'block0'),b'block0')
    def test_tampering(self):
        m=load_manifest(self.d,pub(self.k),digest(self.raw)); (self.d/'block0.safetensors').write_bytes(b'block1'); self.assertRaises(ValueError,load_shard,self.d,m,'block0')
    def test_manifest_wrong_pin(self): self.assertRaises(ValueError,load_manifest,self.d,pub(self.k),'0'*64)
    def test_manifest_wrong_signer(self):
        from cryptography.exceptions import InvalidSignature
        self.assertRaises(InvalidSignature,load_manifest,self.d,pub(key_from(new_key())),digest(self.raw))
    def test_path_escape(self):
        m=loads(canonical(self.env['data'])); m['files'][0]['file']='../private.key'; self.assertRaises(ValueError,validate_manifest,m)
    def test_oversized_and_wrong_order(self):
        m=loads(canonical(self.env['data'])); m['files'][0]['bytes']=MAX_SHARD+1; self.assertRaises(ValueError,validate_manifest,m)
        m=loads(canonical(self.env['data'])); m['files'].reverse(); self.assertRaises(ValueError,validate_manifest,m)

class ReceiptsTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.net=Coordinator(Path(t.name)/'db',key_from(new_key())); self.keys={}
        for i,role in [('r','requester'),('a','worker'),('b','worker')]:
            k=key_from(new_key()); self.keys[i]=k; self.net.enroll({'id':i,'role':role,'public':pub(k)})
    def create(self,i): return self.net.create('r',{'op':OPS[0],'params':{'limit':1000,'chunk':1000},'public_confirmed':True,'request_id':format(i,'032x')})
    def grant(self,w): return self.net.claim(w,{'contract':CONTRACT})['data']
    def submit(self,w,g,bad=False):
        r=compute(g['op'],g['payload']); r['count']+=int(bad); return self.net.submit(w,{**{k:g[k] for k in ('job','lease','generation')},'result':r})
    def receipts(self,w): return verify(self.net.public,self.net.contribution(w,{'contract':CONTRACT,'after':'','limit':100}))['receipts']
    def test_dedup_concurrent_campaigns_and_duplicate(self):
        self.create(1); self.create(2); a,b=self.grant('a'),self.grant('b'); self.submit('a',a); self.submit('b',b); self.submit('a',a); self.create(3)
        self.assertEqual(len(self.receipts('a')),1); self.assertEqual(self.receipts('b'),[])
        self.assertEqual(verify(self.net.public,self.receipts('a')[0])['units'],999)
    def test_wrong_result_no_receipt(self):
        self.create(1); g=self.grant('a'); self.submit('a',g,True); self.assertEqual(self.receipts('b'),[])
        with self.net.read() as c: self.assertEqual(c.execute('SELECT count(*) FROM contributions').fetchone()[0],0)
    def test_worker_scope(self):
        with self.assertRaises(PermissionError): self.receipts('r')
    def test_http_own_receipt(self):
        self.create(1); self.submit('a',self.grant('a')); server=make_server(self.net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        try:
            def cli(id,role): return Client({'id':id,'role':role,'private':b64(self.keys[id].private_bytes_raw()),'coordinator_public':self.net.public,'url':f'http://127.0.0.1:{server.server_port}','allow_loopback_http':True})
            self.assertEqual(len(fetch(cli('a','worker'))['receipts']),1); self.assertEqual(fetch(cli('b','worker'))['receipts'],[])
            with self.assertRaises(RemoteError): cli('r','requester').call('/v1/contribution',{'contract':CONTRACT,'after':'','limit':100})
        finally: server.shutdown(); server.server_close(); t.join()

class DeadlineTests(unittest.TestCase):
    def test_partial_header_absolute_deadline(self):
        with tempfile.TemporaryDirectory() as d, patch('transport.REQUEST_READ_TIMEOUT',.35):
            net=Coordinator(Path(d)/'db',key_from(new_key())); server=make_server(net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            try:
                with socket.create_connection(('127.0.0.1',server.server_port),timeout=2) as s:
                    s.sendall(b'GET /health HTTP/1.0\r\nX-Partial: '); time.sleep(.15); s.sendall(b'a'); time.sleep(.35)
                    try: out=s.recv(1024)
                    except ConnectionResetError: out=b''
                    self.assertEqual(out,b'')
            finally: server.shutdown(); server.server_close(); t.join()

class MoreBoundaryTests(unittest.TestCase):
    def test_partial_body_absolute_deadline(self):
        with tempfile.TemporaryDirectory() as d, patch('transport.REQUEST_READ_TIMEOUT',.35):
            net=Coordinator(Path(d)/'db',key_from(new_key())); server=make_server(net,'127.0.0.1',0); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            try:
                with socket.create_connection(('127.0.0.1',server.server_port),timeout=2) as s:
                    s.sendall(b'POST /v1/create HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{'); time.sleep(.5)
                    try: out=s.recv(1024)
                    except ConnectionResetError: out=b''
                    # Server may close or send 400; never accept an incomplete body.
                    self.assertTrue(not out or out.startswith(b'HTTP/1.0 400'))
            finally: server.shutdown(); server.server_close(); t.join()
    def test_plan_reject_duplicate_and_unapproved(self):
        with self.assertRaises(ValueError): execute(b'{"schema":"fzor-compute-plan-v1","schema":"fzor-compute-plan-v1","op":"prime-count-v1","params":{"limit":1000,"chunk":1000}}')
        self.assertFalse(execute(canonical({'schema':'fzor-compute-plan-v1','op':OPS[0],'params':{'limit':10000,'chunk':1000}}))['executed'])
    def test_registry_reject_symlink(self):
        import os
        if os.name=='nt': self.skipTest('requires POSIX symlink')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x'; p.write_bytes(b'abc'); (Path(d)/'link').symlink_to(p)
            with self.assertRaises(ValueError): read_bounded(Path(d)/'link',3)

class TLSDeadlineTests(unittest.TestCase):
    def test_incomplete_tls_handshake_releases_slot(self):
        import shutil,subprocess
        if shutil.which('openssl') is None: self.skipTest('OpenSSL CLI not installed')
        with tempfile.TemporaryDirectory() as d, patch('transport.HANDSHAKE_TIMEOUT',.35):
            root=Path(d); cert=root/'cert.pem'; key=root/'key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',str(key),'-out',str(cert)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=10)
            net=Coordinator(root/'db',key_from(new_key())); server=make_server(net,'127.0.0.1',0,str(cert),str(key)); t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            try:
                with socket.create_connection(('127.0.0.1',server.server_port),timeout=2) as s:
                    s.sendall(b'\x16\x03\x01\x00'); time.sleep(.65)
                    try: out=s.recv(1024)
                    except (ConnectionResetError,ConnectionAbortedError): out=b''
                    self.assertEqual(out,b'')
                # The server still accepts a valid connection after the aborted handshake.
                import ssl
                ctx=ssl.create_default_context(cafile=str(cert))
                with socket.create_connection(('127.0.0.1',server.server_port),timeout=2) as raw:
                    with ctx.wrap_socket(raw,server_hostname='localhost') as s:
                        s.sendall(b'GET /health HTTP/1.0\r\n\r\n')
                        self.assertTrue(s.recv(4096).startswith(b'HTTP/1.0 200'))
            finally: server.shutdown(); server.server_close(); t.join()
