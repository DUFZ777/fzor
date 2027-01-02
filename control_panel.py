"""Private, local browser manager for one explicitly enrolled worker. Never run as root."""
import argparse, hashlib, html, http.server, json, math, os, secrets, subprocess, sys, tempfile, time, urllib.parse, webbrowser
from pathlib import Path
from network_view import fetch
from protocol import VERSION,loads
from quota_guard import verify_worker_cap
from transport import Client

ROOT=Path(__file__).resolve().parent

def host_cpus():
    return min(64,os.cpu_count() or 1) if os.name=='nt' else len(os.sched_getaffinity(0))

def settings(percent,memory,logical):
    if type(percent) is not int or not 1<=percent<=100 or type(memory) is not int or not 256<=memory<=65536: raise ValueError('CPU: 1–100%; RAM: 256–65536 MiB')
    quota=logical*percent
    slots=math.ceil(quota/100)
    if not 1<=slots<=16: raise ValueError('This pilot supports at most 16 concurrent slots; reduce CPU share')
    if memory<256*slots: raise ValueError('Allocate at least 256 MiB per slot')
    return {'cpu_percent':percent,'memory_mib':memory,'slots':slots,'cpu_quota':quota}

def atomic_json(path,data):
    fd,name=tempfile.mkstemp(prefix='.settings-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)

class Manager:
    def __init__(self,config,state):
        self.config=Path(config).resolve(); self.cfg=loads(self.config.read_bytes())
        if self.cfg.get('consent') is not True or self.cfg.get('role')!='worker': raise ValueError('enrolled, opted-in worker config required')
        self.client=Client(self.cfg); self.state=Path(state).resolve()
        if self.state.is_symlink() or not self.state.is_dir(): raise ValueError('existing private settings directory required')
        if os.name!='nt' and (os.geteuid()==0 or self.state.stat().st_uid!=os.geteuid() or self.state.stat().st_mode&0o077): raise ValueError('use a non-root account and chmod 700 on settings directory')
        self.file=self.state/'worker-settings.json'; self.logical=host_cpus()
        self.process=None; self.running_settings=None; self.message=''
        self.unit='fz-control-'+hashlib.sha256(str(self.config).encode()).hexdigest()[:16]+'.service'
        if self.file.exists():
            d=loads(self.file.read_bytes()); self.saved=settings(d['cpu_percent'],d['memory_mib'],self.logical)
        else:
            # No default consent and no automatic start.
            self.saved=None

    def _cmd(self,*args,ok=True):
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=20,check=False)
        if ok and p.returncode: raise RuntimeError('systemd user manager refused operation; check user journal/cgroup delegation')
        return p

    def status(self):
        if os.name=='nt':
            return 'running' if self.process is not None and self.process.poll() is None else 'stopped'
        p=self._cmd('systemctl','--user','show',self.unit,'-p','ActiveState','-p','MainPID','-p','LoadState',ok=False)
        prop=dict(x.split('=',1) for x in p.stdout.splitlines() if '=' in x)
        if prop.get('ActiveState') in ('active','activating','deactivating'): return prop['ActiveState']
        if prop.get('LoadState')=='not-found' or prop.get('ActiveState') in ('inactive','failed'): return 'stopped'
        if p.returncode: return 'unavailable'
        return 'stopped'

    def stop(self):
        if os.name=='nt':
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                try: self.process.wait(10)
                except subprocess.TimeoutExpired: self.process.kill(); self.process.wait(5)
            self.process=None
        elif self.status()!='stopped':
            self._cmd('systemctl','--user','stop',self.unit)
            if self.status()!='stopped': raise RuntimeError('worker did not stop')
        self.running_settings=None

    def start(self):
        if self.saved is None: raise ValueError('Save and confirm resource consent first')
        if self.status() not in ('stopped',): raise RuntimeError('worker already running or manager unavailable; stop first')
        v=self.saved
        cmd=[sys.executable,'-B',str(ROOT/'worker.py'),'--config',str(self.config),'--parallel',str(v['slots']),'--memory-mib',str(v['memory_mib'])]
        if os.name=='nt':
            env={k:x for k,x in os.environ.items() if not k.upper().endswith('_API_KEY')}
            self.process=subprocess.Popen(cmd+['--windows-percent',str(v['cpu_percent'])],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            time.sleep(2)
            if self.process.poll() is not None: raise RuntimeError('worker refused startup; check AC power, Job Object and enrollment')
        else:
            quota=v['cpu_quota']; slots=v['slots']; mem=v['memory_mib']
            self._cmd('systemd-run','--user','--collect','--unit='+self.unit,
                '-p',f'CPUQuota={quota}%','-p',f'MemoryMax={mem}M','-p','MemorySwapMax=0','-p',f'TasksMax={32+slots*4}',
                '-p','UnsetEnvironment=OPENAI_API_KEY XAI_API_KEY GROK_API_KEY GEMINI_API_KEY GOOGLE_API_KEY','-p','KillMode=control-group','-p','TimeoutStopSec=15s','-p','Restart=on-failure','-p','RestartSec=5s','-p','RestartPreventExitStatus=77',
                '--setenv=OROS_CPU_QUOTA_PERCENT='+str(quota),'--setenv=FZOR_WORKER_SLOTS='+str(slots),'--setenv=FZOR_WORKER_MEMORY_MIB='+str(mem),*cmd)
            try:
                time.sleep(1)
                pid=self._cmd('systemctl','--user','show',self.unit,'-p','MainPID','--value').stdout.strip()
                if not pid.isdecimal() or int(pid)<=0: raise ValueError('worker PID unavailable')
                verify_worker_cap(quota,slots,mem,pid)
            except Exception:
                self.stop(); raise RuntimeError('actual cgroup limit verification failed; worker stopped')
        self.running_settings=v.copy()

    def save(self,percent,memory,consent):
        if consent!='yes': raise ValueError('Explicit consent required')
        new=settings(percent,memory,self.logical)
        # Save while stopped; never change limits while compute children are alive.
        was_running=self.status() in ('running','active','activating','deactivating')
        if was_running: self.stop()
        atomic_json(self.file,{'cpu_percent':new['cpu_percent'],'memory_mib':new['memory_mib']})
        self.saved=new
        if was_running: self.start()
        self.message='Settings saved'+('; worker restarted' if was_running else '; worker remains stopped')

    def snapshot(self):
        try: return fetch(self.client)
        except Exception: return None

def metric_rows(s):
    if not s: return '<p class="notice">No signed snapshot. Network unreachable, older coordinator, or enrollment missing. This is not zero nodes.</p>'
    def fmt(k,scale=1):
        try: return f'{s[k]/scale:,.2f}'.rstrip('0').rstrip('.') if scale!=1 else f'{int(s[k]):,}'
        except (KeyError,ValueError,TypeError): return '—'
    labels=[('workers_online','Online compute nodes',1),('workers_registered','Enrolled workers',1),('requesters_recent','Active requester accounts',1),('requester_credentials','Enrolled requesters',1),('reported_cpu_millicores','Reported CPU · core equivalents',1000),('reported_memory_mib','Reported RAM cap · GiB',1024),('online_slots_authorized','Authorized online slots',1),('reported_active_slots','Reported configured slots',1),('live_leases','Active leases / verification',1),('workers_capacity_unknown','Online · capacity unknown',1),('workers_memory_reported','Nodes reporting RAM',1),('verified_fragments_last_60s','Verified fragments · last 60 s',1),('verified_worker_fragments','Total verified fragments',1)]
    return '<div class="metrics">'+''.join(f'<div class="metric"><label>{label}</label><strong>{fmt(key,scale)}</strong></div>' for key,label,scale in labels)+'</div><p class="sub">Signed coordinator snapshot · '+html.escape(str(s.get('version','unknown')))+' · '+time.strftime('%H:%M:%S UTC',time.gmtime(s['at']))+'<br>Credentials are not unique people. CPU and RAM are self-reported caps, not free power or benchmark FLOPS. GPU is not supported. Online: last 35 s.</p>'

CSS="""
:root{color-scheme:dark;--bg:#0b141f;--panel:#132131;--line:#25394b;--muted:#a6b8c9;--green:#73e0c3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#e8f4ff;font:15px system-ui}main{max-width:1120px;margin:0 auto;padding:32px 22px 60px}header{display:flex;align-items:center;justify-content:space-between;margin-bottom:32px}h1{font-size:26px;margin:0;letter-spacing:.08em}h2{font-size:18px;margin:0 0 16px}p{line-height:1.55}.sub{color:var(--muted);font-size:13px}.brand{color:var(--green)}.layout{display:grid;grid-template-columns: minmax(270px,340px) 1fr;gap:18px}article{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:22px}label{display:block;color:var(--muted);font-size:13px;margin:12px 0 6px}input[type=number]{display:block;width:100%;border:1px solid #39536a;border-radius:8px;padding:11px;background:#0b1825;color:inherit;font:inherit}input[type=checkbox]{accent-color:var(--green)}button{border:1px solid #426072;border-radius:8px;padding:10px 14px;background:#20384a;color:#ecf8ff;font:inherit;cursor:pointer}button.primary{color:#09221e;background:var(--green);font-weight:650;border:0;width:100%}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}.metric{border:1px solid var(--line);background:#101c29;border-radius:10px;padding:15px}.metric label{margin:0;line-height:1.35}.metric strong{display:block;font-size:27px;margin-top:8px;font-variant-numeric:tabular-nums}.notice{background:#263849;padding:12px;border-radius:8px;color:#d9e6f4}.pill{font-size:13px;color:var(--green)}a{color:var(--green)}@media(max-width:750px){.layout{grid-template-columns:1fr}header{align-items:flex-start}}
"""
def page(manager,s,token,nonce):
    v=manager.saved or {'cpu_percent':max(1,min(10,1600//manager.logical)),'memory_mib':max(512,256*math.ceil(manager.logical*max(1,min(10,1600//manager.logical))/100))}
    esc=html.escape
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FZOR Control</title><style>{CSS}</style></head><body><main><header><div><h1><span class="brand">FZOR</span> Control</h1><p class="sub">Open Reasoning · {VERSION}</p></div><div class="pill">LOCAL CONTROL · {esc(manager.status())}</div></header>
    <div class="layout"><article><h2>My compute contribution</h2><p class="sub">{manager.logical} available logical CPUs. Worker only. No automatic start.</p>
    <form method="post" action="/{token}"><label for="cpu">CPU share of this host (%)</label><input id="cpu" name="percent" type="number" min="1" max="100" required value="{v['cpu_percent']}"><label for="ram">Maximum RAM (MiB)</label><input id="ram" name="memory" type="number" min="256" max="65536" step="1" required value="{v['memory_mib']}"><p class="sub" id="preview"></p><label><input name="consent" value="yes" type="checkbox" required> I consent to this resource ceiling. Saving restarts a running worker.</label><button name="action" value="save" class="primary">Save settings</button></form>
    <form method="post" action="/{token}" class="actions"><button name="action" value="start">Start</button><button name="action" value="stop">Stop</button><button name="action" value="restart">Restart</button></form><p class="sub">Linux uses a dedicated systemd user unit. Windows uses a native Job Object. Coordinator authorization may restrict actual parallelism.</p>{'<p class="notice">'+esc(manager.message)+'</p>' if manager.message else ''}</article>
    <article><h2>Network overview</h2><div id="metrics">{metric_rows(s)}</div><p><a href="/{token}">Refresh page</a></p></article></div></main>
    <script nonce="{nonce}">const cpu=document.getElementById('cpu'),ram=document.getElementById('ram'), preview=document.getElementById('preview');function calc(){{const n={manager.logical}*Number(cpu.value)/100, slots=Math.ceil(n);preview.textContent=n.toFixed(2)+' logical CPU equivalents · '+slots+' slots'+(slots>16||Number(ram.value)<slots*256?' · reduce slots or raise RAM':'');}}cpu.addEventListener('input',calc);ram.addEventListener('input',calc);calc();async function refresh(){{try{{const r=await fetch('/{token}/stats',{{cache:'no-store'}});if(r.ok)document.getElementById('metrics').innerHTML=await r.text();}}catch(e){{}}}}setInterval(refresh,10000);</script></body></html>'''.encode('utf-8')

def make_control_server(manager,port=8791):
    token=secrets.token_urlsafe(32); nonce=secrets.token_urlsafe(24)
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def respond(self,status,raw):
            self.send_response(status)
            for k,v in [('Content-Type','text/html; charset=utf-8'),('Content-Length',str(len(raw))),('Cache-Control','no-store'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),('X-Content-Type-Options','nosniff'),('Content-Security-Policy',f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")]: self.send_header(k,v)
            self.end_headers(); self.wfile.write(raw)
        def allowed(self): return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
        def do_GET(self):
            if not self.allowed(): return self.respond(404,b'Not found')
            if self.path=='/'+token: return self.respond(200,page(manager,manager.snapshot(),token,nonce))
            if self.path=='/'+token+'/stats': return self.respond(200,metric_rows(manager.snapshot()).encode('utf-8'))
            self.respond(404,b'Not found')
        def refuse_form(self):
            # Winsock can reset a connection closed with unread form bytes.
            # Discard only a small, unambiguous length. Never parse refused data.
            self.close_connection = True
            sizes = self.headers.get_all('Content-Length', [])
            if (len(sizes) == 1 and 'Transfer-Encoding' not in self.headers
                    and 'Expect' not in self.headers and len(sizes[0]) <= 4
                    and sizes[0].isascii() and sizes[0].isdigit()):
                size = int(sizes[0])
                if 0 < size <= 1024:
                    previous = self.connection.gettimeout()
                    try:
                        self.connection.settimeout(0.25)
                        self.rfile.read1(size)
                    except OSError:
                        pass
                    finally:
                        self.connection.settimeout(previous)
            return self.respond(403, b'Forbidden')

        def do_POST(self):
            origin=f'http://127.0.0.1:{self.server.server_port}'
            if not self.allowed() or self.path!='/'+token or self.headers.get('Origin')!=origin: return self.refuse_form()
            try:
                if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1 or self.headers.get_content_type()!='application/x-www-form-urlencoded': raise ValueError('invalid form')
                n=int(self.headers['Content-Length'])
                if not 0<n<=1024: raise ValueError('invalid form size')
                raw = self.rfile.read(n)
                if len(raw) != n: raise ValueError('incomplete form')
                d=urllib.parse.parse_qs(raw.decode('ascii'),strict_parsing=True,max_num_fields=4)
                if any(len(x)!=1 for x in d.values()): raise ValueError('invalid fields')
                action=d['action'][0]
                if action=='save' and set(d)=={'action','percent','memory','consent'}:
                    manager.save(int(d['percent'][0]),int(d['memory'][0]),d['consent'][0])
                elif action in ('start','stop','restart') and set(d)=={'action'}:
                    if action=='restart': manager.stop(); manager.start()
                    else: getattr(manager,action)()
                    manager.message='Worker '+('stopped' if action=='stop' else 'started; check signed network statistics')
                else: raise ValueError('invalid action')
            except (ValueError,KeyError,RuntimeError,OSError,subprocess.TimeoutExpired): manager.message='Operation refused or failed. Check consent, RAM, cgroup/Job Object, and enrollment. No unsafe fallback.'
            self.send_response(303); self.send_header('Location','/'+token); self.send_header('Content-Length','0'); self.end_headers()
    class HTTP(http.server.HTTPServer):
        def get_request(self):
            sock,addr=super().get_request(); sock.settimeout(8); return sock,addr
    return HTTP(('127.0.0.1',port),Handler),token

def serve(manager,port=8791,open_browser=True):
    server,token=make_control_server(manager,port)
    with server:
        url=f'http://127.0.0.1:{server.server_port}/{token}'
        print('Private local URL (do not share): '+url,flush=True)
        if open_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally:
            # Windows worker is owned by this manager; Linux service persists on deliberate exit.
            if os.name=='nt': manager.stop()

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--state',required=True); p.add_argument('--port',type=int,default=8791); p.add_argument('--no-browser',action='store_true'); a=p.parse_args()
    serve(Manager(a.config,a.state),a.port,not a.no_browser)
if __name__=='__main__': main()
