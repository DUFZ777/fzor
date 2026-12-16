"""Authenticated aggregate network view. No credentials or identities exposed to browser."""
import argparse, html, http.server, json, secrets, time, urllib.parse, webbrowser
from pathlib import Path
from protocol import CONTRACT, loads, verify
from transport import Client

def fetch(client):
    role=client.config['role']; path={'requester':'/v1/network','worker':'/v1/worker-network'}[role]
    data=verify(client.public,client.call(path,{'contract':CONTRACT},timeout=8))
    if data['domain']!='fzor-network-stats-v1' or abs(time.time()-data['at'])>120: raise ValueError('stale or invalid network snapshot')
    return data

LABELS=[('requester_credentials','Зарегистрированные учётные записи'),('requesters_recent','Заказчики активны за 35 с'),('workers_registered','Зарегистрированные исполнители'),('workers_online','Исполнители онлайн'),('workers_busy','Занятые исполнители'),('workers_capacity_unknown','Онлайн без данных мощности'),('online_slots_authorized','Разрешённые онлайн слоты'),('reported_active_slots','Заявленные настроенные слоты'),('live_leases','Активные аренды'),('reported_memory_mib','Заявленный лимит RAM, МиБ'),('workers_memory_reported','Узлы с данными RAM'),('reported_logical_cpus','Логические CPU узлов с телеметрией'),('reported_cpu_millicores','Выделено CPU (экв. логических ядер)'),('ready_fragments','Фрагменты в очереди'),('leased_fragments','Фрагменты в аренде'),('verifying_fragments','Проверяются'),('verified_worker_fragments','Подтверждённые вычисления'),('verified_fragments_last_60s','Подтверждено за последние 60 с'),('failed_attempts','Неудачные попытки'),('cache_hits','Переиспользованные фрагменты'),('cache_entries','Уникальные записи кэша')]

def page(data,local_lab=False):
    if data is None: body='<p>Нет подтверждённых данных. Проверьте подключение и регистрацию. Не означает ноль участников.</p>'
    else:
        rows=[]
        for k,label in LABELS:
            if k not in data: continue
            v=data[k]; v=f'{v/1000:.3f}' if k=='reported_cpu_millicores' else str(v)
            rows.append(f'<section><small>{html.escape(label)}</small><b>{html.escape(v)}</b></section>')
        share=(100*data['reported_cpu_millicores']/1000/data['reported_logical_cpus'] if data['reported_logical_cpus'] else None)
        if share is not None: rows.append(f'<section><small>Доля CPU среди узлов с телеметрией</small><b>{share:.2f}%</b></section>')
        body='<p>Снимок: '+html.escape(time.strftime('%Y-%m-%d %H:%M:%S UTC',time.gmtime(data['at'])))+'</p><main>'+''.join(rows)+'</main><p>Подтверждённые единицы работы за 60 с (по типу операции): '+html.escape(json.dumps(data['verified_units_last_60s_by_op'],ensure_ascii=False))+'</p><p>Мой вклад: '+html.escape(json.dumps(data['own'],ensure_ascii=False))+'</p>'
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="10"><title>FZOR Network</title><style>body{background:#101820;color:#eaf1f7;font:16px system-ui;margin:32px auto;max-width:980px;padding:0 18px}h1{color:#69d6c6}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}section{border:1px solid #39515b;padding:18px;border-radius:12px}small{display:block;color:#a8bec8}b{font-size:30px;display:block;margin-top:8px}p{line-height:1.6}</style></head><body><h1>FZOR Network</h1><p>Open Reasoning · Individual Memory. Collective Power.</p>'+('<p><strong>LOCAL LAB — только этот компьютер, не общая сеть.</strong></p>' if local_lab else '')+body+'<p>CPU — заявленный потолок, не FLOPS и не свободная мощность. GPU-вычисления выключены. Учётные записи не равны числу уникальных людей. Обновление каждые 10 с.</p></body></html>').encode('utf-8')

def serve(client,open_browser=True,local_lab=False):
    token=secrets.token_urlsafe(24); last=[0,None]
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_GET(self):
            if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}' or self.path!='/'+token:
                self.send_error(404); return
            if time.monotonic()-last[0]>8 or last[0]==0:
                try: last[1]=fetch(client)
                except Exception: last[1]=None
                last[0]=time.monotonic()
            raw=page(last[1],local_lab=local_lab); self.send_response(200)
            for k,v in [('Content-Type','text/html; charset=utf-8'),('Content-Length',str(len(raw))),('Cache-Control','no-store'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")]: self.send_header(k,v)
            self.end_headers(); self.wfile.write(raw)
    with http.server.HTTPServer(('127.0.0.1',0),Handler) as server:
        url=f'http://127.0.0.1:{server.server_port}/{token}'; print(url,flush=True)
        if open_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--browser',action='store_true'); a=p.parse_args(); c=Client(loads(Path(a.config).read_bytes()))
    if a.browser: serve(c)
    else: print(json.dumps(fetch(c),indent=2,ensure_ascii=False))
if __name__=='__main__': main()
