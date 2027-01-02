import tempfile,unittest,threading,urllib.error,shutil,subprocess
from gateway import *
from transport import Client,RemoteError,make_server
from coordinator import Coordinator
from protocol import CONTRACT,request,compute,OPS,reduce
import network_view,contribution_view,worker
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Pilot(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);d=self.root/'gateway';self.d=d
        net=Coordinator(self.root/'compute.db',key_from(new_key()));self.net=net
        init(d,'127.0.0.1',net.public)
        self.file=d/'gateway.public.json'
        self.clients=[]
        for i in range(2):
            state=self.root/str(i)
            join(state,self.file,digest(self.file))
            p=state/'device.public.json'
            j=validate(d,p,digest(p))
            net.enroll(dict(id=j['id'],public=j['public'],role='worker'))
            write(d/'peers'/(j['id']+'.json'),j)
            self.clients.append(Client(loads((state/'node.json').read_bytes())))
        self.c,self.other=self.clients
        net.enroll(dict(id='r',public=pub(key_from(new_key())),role='requester'))
        backend=make_server(net,'127.0.0.1',0)
        threading.Thread(target=backend.serve_forever,daemon=True).start()
        self.addCleanup(backend.server_close);self.addAsyncCleanup(asyncio.to_thread,backend.shutdown)
        peers=loadpeers(d,two_client_test=True)
        runner=web.AppRunner(app(d,peers,'http://127.0.0.1:'+str(backend.server_port)),access_log=None)
        await runner.setup();self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner,'127.0.0.1',18793,ssl_context=context(d,peers)).start()
    async def test_live_profile_refuses_two(self):
        with self.assertRaises(ValueError):
            loadpeers(self.d)

    async def test_real_children(self):
        for c in self.clients:
            await asyncio.to_thread(c.call,'/v1/telemetry',dict(contract=CONTRACT,logical_cpus=2,cpu_millicores=1000,slots=1,memory_mib=512))
        self.assertEqual((await asyncio.to_thread(network_view.fetch,self.c))['workers_online'],2)
        # Both mTLS clients must see the same server and aggregate totals via the installed command.
        for profile in ("0", "1"):
            cli = [sys.executable, "-I", "-B", str(Path(__file__).parent / "app" / "fzor.py"),
                   "status", "--json", "--app", str(Path(__file__).parent / "app"),
                   "--config", str(self.root / profile / "node.json")]
            raw = await asyncio.to_thread(subprocess.check_output, cli, timeout=20)
            stats = loads(raw)
            self.assertEqual(stats["network"],hashlib.sha256(unb(self.net.public)).hexdigest())
            self.assertEqual((stats["workers_online"],stats["reported_active_slots"]),(2,2))
        cid=self.net.create('r',dict(op=OPS[0],params=dict(limit=1000000,chunk=125000),public_confirmed=True,request_id=secrets.token_hex(16)))['id']
        for _ in range(4):
            self.assertEqual(await asyncio.gather(*(asyncio.to_thread(worker.step,c) for c in self.clients)),['committed']*2)
        with self.net.read() as db:
            m=verify(self.net.public,loads(db.execute('select manifest from campaigns where id=?',(cid,)).fetchone()[0]))
        self.assertEqual(m['result'],{'prime_count':78498})
        for c in self.clients:self.assertEqual(len((await asyncio.to_thread(contribution_view.fetch,c))['receipts']),4)
        print('2 client certificates, 8 exact receipts, 78498 primes')
    async def test_wrong_device(self):
        bad=Client({**self.other.config,'device_cert':self.c.config['device_cert'],'device_key':self.c.config['device_key']})
        with self.assertRaises(RemoteError) as e:await asyncio.to_thread(network_view.fetch,bad)
        self.assertEqual(e.exception.code,403)
    async def test_revoke(self):
        await asyncio.to_thread(network_view.fetch,self.c)
        (self.d/'peers'/(self.c.id+'.json')).unlink()
        with self.assertRaises(RemoteError) as e:await asyncio.to_thread(network_view.fetch,self.c)
        self.assertEqual(e.exception.code,403)
        await asyncio.to_thread(network_view.fetch,self.other)
    async def test_no_client_cert(self):
        bad=Client({k:v for k,v in self.c.config.items() if not k.startswith('device_')})
        with self.assertRaises((OSError,ConnectionError)):await asyncio.to_thread(network_view.fetch,bad)
    async def test_wrong_gateway(self):
        wrong=self.root/'wrong';init(wrong,'127.0.0.1',self.net.public)
        with self.assertRaises(urllib.error.URLError):await asyncio.to_thread(network_view.fetch,Client({**self.c.config,'ca':str(wrong/'tls.pem')}))
    async def test_requester_route(self):
        with self.assertRaises(RemoteError) as e:await asyncio.to_thread(self.c.call,'/v1/create',{})
        self.assertEqual(e.exception.code,403)
    async def test_wrong_pin(self):
        with self.assertRaises(ValueError):join(self.root/'bad',self.file,'0'*64)
        self.assertFalse((self.root/'bad').exists())
    async def test_public_bind_refused(self):
        for v in ['0.0.0.0','::','8.8.8.8']:
            with self.assertRaises(ValueError):ip(v)
    async def test_limiter(self):
        for i in range(45):await asyncio.to_thread(network_view.fetch,self.c)
        with self.assertRaises(RemoteError) as e:await asyncio.to_thread(network_view.fetch,self.c)
        self.assertEqual(e.exception.code,429)
        await asyncio.to_thread(network_view.fetch,self.other)
    async def test_policy_tamper(self):
        path=self.d/'peers'/(self.c.id+'.json')
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(RemoteError) as e:await asyncio.to_thread(network_view.fetch,self.c)
        self.assertEqual(e.exception.code,403)
    async def test_device_fingerprint(self):
        p=self.root/'0/device.public.json'
        with self.assertRaises(ValueError):validate(self.d,p,'0'*64)
        data=loads(p.read_bytes());data['data']['id']='pc-0123456789ab';p.write_bytes(canonical(data))
        from cryptography.exceptions import InvalidSignature
        with self.assertRaises(InvalidSignature):validate(self.d,p,digest(p))
    async def test_replay(self):
        import urllib.request
        raw=canonical(request(self.c.key,self.c.id,'/v1/heartbeat',{'contract':CONTRACT}))
        req=urllib.request.Request(self.c.url+'/v1/heartbeat',data=raw,headers={'Content-Type':'application/json'})
        def send():
            with self.c.opener.open(req,timeout=5) as r:return r.status
        self.assertEqual(await asyncio.to_thread(send),200)
        with self.assertRaises(urllib.error.HTTPError) as e:await asyncio.to_thread(send)
        self.assertEqual(e.exception.code,403)
    async def test_header_rejection(self):
        import urllib.request
        raw=canonical(request(self.c.key,self.c.id,'/v1/heartbeat',{'contract':CONTRACT}))
        req=urllib.request.Request(self.c.url+'/v1/heartbeat',data=raw,headers={'Content-Type':'application/json','Content-Encoding':'gzip'})
        def send():
            with self.c.opener.open(req,timeout=5) as r:return r.status
        with self.assertRaises(urllib.error.HTTPError) as e:await asyncio.to_thread(send)
        self.assertEqual(e.exception.code,400)
    async def test_bounded_backend(self):
        from unittest.mock import patch
        with patch('gateway.MAX_RESPONSE',32):
            with self.assertRaises(RemoteError) as e:await asyncio.to_thread(network_view.fetch,self.c)
            self.assertEqual(e.exception.code,502)
        await asyncio.to_thread(network_view.fetch,self.c)
    async def test_bounded_pairing_file(self):
        bad=self.root/'oversize.json';bad.write_bytes(b'x'*8192)
        with self.assertRaises(ValueError):read(bad,digest(bad))
        link=self.root/'link.json';link.symlink_to(self.file)
        with self.assertRaises(ValueError):read(link,digest(self.file))
    async def test_no_overwrite(self):
        state=self.root/'0';old=(state/'node.json').read_bytes()
        with self.assertRaises(FileExistsError):join(state,self.file,digest(self.file))
        self.assertEqual((state/'node.json').read_bytes(),old)
if __name__=='__main__':
    logging.getLogger('asyncio').setLevel(logging.CRITICAL)
    unittest.main(verbosity=2)
