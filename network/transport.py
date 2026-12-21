"""Bounded HTTP transport for closed pilot. TLS required off loopback."""
import argparse, http.server, ipaddress, json, os, socket, ssl, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from protocol import *
from coordinator import load, Busy, Conflict

HANDSHAKE_TIMEOUT=10
REQUEST_READ_TIMEOUT=15
def abort_socket(sock):
    try: sock.shutdown(socket.SHUT_RDWR)
    except OSError: pass

class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=32
    def __init__(self,address,net,tls=None,peers=None):
        self.peers=peers; self.net=net; self.tls=tls; self.slots=threading.BoundedSemaphore(16)
        super().__init__(address,Handler)
    def get_request(self):
        sock,addr=super().get_request(); sock.settimeout(8); return sock,addr
    def verify_request(self,request,address):
        return self.peers is None or address[0] in self.peers
    def process_request(self,request,address):
        if not self.slots.acquire(False): self.shutdown_request(request); return
        try: super().process_request(request,address)
        except BaseException: self.slots.release(); raise
    def process_request_thread(self,request,address):
        try:
            if self.tls:
                request=self.tls.wrap_socket(request,server_side=True,do_handshake_on_connect=False)
                deadline=threading.Timer(HANDSHAKE_TIMEOUT,abort_socket,args=(request,)); deadline.daemon=True; deadline.start()
                try: request.do_handshake()
                finally: deadline.cancel()
            super().process_request_thread(request,address)
        except (OSError,ssl.SSLError): self.shutdown_request(request)
        finally: self.slots.release()
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    server_version='FZOR'; sys_version=''
    def log_message(self,*args): pass # never log request bodies, IPs or secrets
    def handle_one_request(self):
        # Socket timeout alone can be evaded by drip-feeding bytes. Bound the total read.
        self.read_deadline=threading.Timer(REQUEST_READ_TIMEOUT,abort_socket,args=(self.connection,)); self.read_deadline.daemon=True; self.read_deadline.start()
        try: super().handle_one_request()
        except (BrokenPipeError,ConnectionResetError): self.close_connection=True
        finally: self.read_deadline.cancel()
    def read_finished(self): self.read_deadline.cancel()
    def respond(self,status,data):
        raw=canonical(data); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        self.read_finished()
        if self.path=='/health': self.respond(200,{'status':'ok','version':VERSION,'contract':CONTRACT})
        else: self.respond(404,{'error':'not found'})
    def do_POST(self):
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1: self.respond(400,{'error':'one Content-Length required; chunking unsupported'}); return
        try: n=int(self.headers['Content-Length'])
        except (ValueError,TypeError): self.respond(400,{'error':'body size'}); return
        if not 0<n<=MAX_BODY: self.respond(413,{'error':'body too large'}); return
        if self.headers.get_content_type()!='application/json': self.respond(415,{'error':'JSON required'}); return
        # Read exactly the bounded declared body; close after one request, never interpret surplus as another request.
        try:
            raw=self.rfile.read(n)
            if len(raw)!=n: raise ValueError('incomplete body')
            self.read_finished(); env=loads(raw); result=self.server.net.route(self.path,env); self.respond(200,result)
        except PermissionError: self.respond(403,{'error':'authorization or replay'})
        except Conflict: self.respond(409,{'error':'state conflict'})
        except Busy: self.respond(429,{'error':'busy or quota'})
        except (ValueError,TypeError,KeyError,OverflowError,RecursionError): self.respond(400,{'error':'invalid request'})
        except (BrokenPipeError,ConnectionResetError,socket.timeout): self.close_connection=True
        except Exception: self.respond(503,{'error':'internal error; retry later'})

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None
class RemoteError(RuntimeError):
    def __init__(self,code): self.code=code; super().__init__('HTTP '+str(code))
class Client:
    def __init__(self,config):
        self.config=config; self.key=key_from(config['private']); self.id=config['id']; self.public=config['coordinator_public']; self.url=config['url'].rstrip('/')
        p=urllib.parse.urlsplit(self.url)
        if p.username or p.password or p.query or p.fragment or p.path or not p.hostname: raise ValueError('base URL required')
        if p.scheme=='http':
            if p.hostname not in ('127.0.0.1','localhost','::1') or config.get('allow_loopback_http') is not True: raise ValueError('HTTPS required')
            ctx=None
        elif p.scheme=='https':
            if not config.get('ca'): raise ValueError('pinned CA file required')
            ctx=ssl.create_default_context(cafile=config['ca']); ctx.minimum_version=ssl.TLSVersion.TLSv1_2
            if 'device_cert' in config:
                ctx.minimum_version=ssl.TLSVersion.TLSv1_3
                ctx.verify_flags |= ssl.VERIFY_X509_STRICT
                ctx.load_cert_chain(config['device_cert'],config['device_key'])
        else: raise ValueError('HTTPS required')
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    def call(self,path,body,timeout=60):
        env=request(self.key,self.id,path,body); raw=canonical(env)
        if len(raw)>MAX_BODY: raise ValueError('request too large')
        req=urllib.request.Request(self.url+path,data=raw,headers={'Content-Type':'application/json'},method='POST')
        try:
            with self.opener.open(req,timeout=timeout) as r:
                x=r.read(8_000_001)
                if len(x)>8_000_000: raise ValueError('response too large')
                return loads(x)
        except urllib.error.HTTPError as e:
            e.close(); raise RemoteError(e.code) from None
    def check_grant(self,env):
        g=verify(self.public,env); fields(g,'domain worker job lease generation address op payload issued_at expires_at lease_seconds')
        if g['domain']!=CONTRACT or g['worker']!=self.id or g['address']!=address(g['op'],g['payload']): raise ValueError('grant scope')
        integer(g['lease_seconds'],1,LEASE); integer(g['generation'],1,2**63-1)
        if type(g['issued_at']) is not int or type(g['expires_at']) is not int or g['expires_at']-g['issued_at']!=g['lease_seconds'] or abs(int(time.time())-g['issued_at'])>120: raise ValueError('grant clock/scope')
        if g['expires_at']<=int(time.time()): raise ValueError('grant expired')
        validate_part(g['op'],g['payload']); return g

def make_server(net,host,port,cert=None,key=None,peers=None):
    # Closed pilot: no wildcard or public bind, including when TLS is enabled.
    ip=ipaddress.IPv4Address(host)
    if not any(ip in ipaddress.IPv4Network(n) for n in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')): raise ValueError('private IPv4 bind required')
    if peers is not None:
        peers=frozenset(peers)
        if not 1<=len(peers)<=5 or any(not any(ipaddress.IPv4Address(x) in ipaddress.IPv4Network(n) for n in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')) for x in peers): raise ValueError('one to five private peer IPv4 addresses required')
    if not ip.is_loopback and (not peers or host not in peers): raise ValueError('closed peer allowlist must include bind IP')
    ctx=None
    if cert and key:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version=ssl.TLSVersion.TLSv1_2; ctx.load_cert_chain(cert,key)
    elif host!='127.0.0.1': raise ValueError('TLS required outside IPv4 loopback')
    return Server((host,port),net,ctx,peers)
def main():
    p=argparse.ArgumentParser(); p.add_argument('--data',required=True); p.add_argument('--host',default='127.0.0.1'); p.add_argument('--port',type=int,default=8790); p.add_argument('--cert'); p.add_argument('--key'); p.add_argument('--anchor'); p.add_argument('--peers',nargs='+'); a=p.parse_args(); net=load(a.data)
    if a.anchor: net.check_checkpoint(loads(Path(a.anchor).read_bytes()))
    server=make_server(net,a.host,a.port,a.cert,a.key,a.peers); stop=threading.Event()
    def reaper():
        while not stop.wait(2):
            try: net.reap()
            except Exception: print('reaper error',flush=True)
    threading.Thread(target=reaper,daemon=True).start()
    print('FZOR '+VERSION+' ready; closed pilot only',flush=True)
    try: server.serve_forever()
    finally: stop.set(); server.server_close()
if __name__=='__main__': main()
