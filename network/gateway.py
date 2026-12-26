"""FZOR 0.7 development. One private IPv4 interface. No public admission."""
import asyncio,collections,ssl,logging,time
from enrollment import *
from aiohttp import web,ClientSession,ClientTimeout,TCPConnector,DummyCookieJar,ClientError
MAX_RESPONSE=8_000_000
ROUTES={'/v1/'+s for s in ('claim','submit','nack','heartbeat','telemetry','worker-network','contribution')}
def context(d,peers):
    c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.minimum_version=ssl.TLSVersion.TLSv1_3
    c.verify_mode=ssl.CERT_REQUIRED
    c.verify_flags |= ssl.VERIFY_X509_STRICT
    c.num_tickets=0
    c.load_cert_chain(d/'tls.pem',d/'tls.key')
    for j in peers.values():c.load_verify_locations(cadata=j['cert'])
    return c
def loadpeers(d, *, two_client_test=False):
    peers={}
    for p in (d/'peers').glob('pc-*.json'):
        require(p.is_file() and not p.is_symlink() and p.stat().st_nlink==1, 'Regular device policy required')
        j=loads(p.read_bytes())
        require(re.fullmatch('pc-[0-9a-f]{12}',j['id']) and p.stem==j['id'],'Device policy')
        f=certcheck(j['cert'],j['id'])
        require(f not in peers and len(peers)<(2 if two_client_test else 1),'Duplicate or too many devices')
        peers[f]=j
    return peers
def app(d,peers,backend='http://127.0.0.1:18790',allowed_ip='127.0.0.1'):
    buckets=collections.defaultdict(collections.deque);active=collections.Counter()
    async def session(a):
        async with ClientSession(timeout=ClientTimeout(total=52,connect=3),connector=TCPConnector(limit=8,force_close=True),trust_env=False,cookie_jar=DummyCookieJar(),auto_decompress=False) as client:
            nonlocal http
            http=client
            yield
    http=None
    async def handle(r):
        if r.remote!=allowed_ip or r.raw_path not in ROUTES:raise web.HTTPForbidden()
        if ('Transfer-Encoding' in r.headers or 'Content-Encoding' in r.headers or
            len(r.headers.getall('Content-Length',[]))!=1 or
            len(r.headers.getall('Content-Type',[]))!=1 or
            r.content_type!='application/json' or not 0<(r.content_length or 0)<=65536):
            raise web.HTTPBadRequest()
        tlsobj=r.transport.get_extra_info('ssl_object')
        f=hashlib.sha256(tlsobj.getpeercert(binary_form=True)).hexdigest()
        j=peers.get(f)
        if not j:raise web.HTTPForbidden()
        node=j['id'];policy=d/'peers'/(node+'.json')
        def allowed():return policy.is_file() and policy.read_bytes()==canonical(j)
        if not allowed():raise web.HTTPForbidden()
        q=buckets[f];now=time.monotonic()
        while q and q[0]<=now-10:q.popleft()
        if len(q)>=45 or active[f]>=3:raise web.HTTPTooManyRequests()
        q.append(now);active[f]+=1
        try:
            raw=await asyncio.wait_for(r.read(),5)
            try:
                env=loads(raw);data=verify(j['public'],env)
                require(data['id']==node and data['path']==r.raw_path,'Identity or route')
            except Exception:raise web.HTTPForbidden()
            if not allowed():raise web.HTTPForbidden()
            async with http.post(backend+r.raw_path,data=raw,headers={'Content-Type':'application/json'},allow_redirects=False) as resp:
                if resp.status!=200:return web.json_response({'error':'request declined'},status=resp.status if resp.status in (400,403,409,413,429,503) else 502)
                if ('Content-Encoding' in resp.headers or
                    (resp.content_length is not None and resp.content_length>MAX_RESPONSE)):
                    raise web.HTTPBadGateway()
                body=bytearray()
                async for chunk in resp.content.iter_chunked(65536):
                    if len(body)+len(chunk)>MAX_RESPONSE:raise web.HTTPBadGateway()
                    body.extend(chunk)
                body=bytes(body)
                if not allowed():raise web.HTTPForbidden()
                return web.Response(body=body,content_type='application/json',headers={'Cache-Control':'no-store'})
        except (TimeoutError,OSError,ClientError):raise web.HTTPServiceUnavailable()
        finally:active[f]-=1
    a=web.Application(client_max_size=65537,handler_args={'auto_decompress':False,'max_field_size':4096,'max_line_size':4096,'keepalive_timeout':5})
    a.cleanup_ctx.append(session);a.router.add_post('/{tail:.*}',handle)
    return a
if __name__=='__main__':
    d=Path(sys.argv[1]).resolve();host=str(ip(loads((d/'gateway.public.json').read_bytes())['host']))
    peers=loadpeers(d)
    require(len(peers)==1, 'Approve one external worker before starting the gateway')
    peer=str(ip(sys.argv[2]))
    require(peer!=host and not ip(peer).is_loopback,"Distinct private VPN peer required")
    web.run_app(app(d,peers,allowed_ip=peer),host=host,port=18793,ssl_context=context(d,peers),access_log=None,backlog=16,print=None)
