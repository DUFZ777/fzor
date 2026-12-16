"""Own-worker receipts only. Not a wallet, reward promise, token or blockchain."""
import argparse,json,time
from pathlib import Path
from protocol import CONTRACT, loads, verify, fields
from transport import Client

def fetch(client,after='',limit=100):
    if client.config['role']!='worker': raise ValueError('worker credential required')
    page=verify(client.public,client.call('/v1/contribution',{'contract':CONTRACT,'after':after,'limit':limit},timeout=8))
    fields(page,'domain worker at receipts next')
    if page['domain']!='fzor-contribution-page-v1' or page['worker']!=client.id or abs(time.time()-page['at'])>120: raise ValueError('receipt page scope')
    last=after
    for env in page['receipts']:
        data=verify(client.public,env)
        if data['worker']!=client.id or data['domain']!='fzor-contribution-v1' or data['address']<=last or data['verification']!='exact': raise ValueError('receipt scope')
        last=data['address']
    if page['next'] is not None and (not page['receipts'] or page['next']!=last): raise ValueError('cursor mismatch')
    return page

def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--after',default=''); a=p.parse_args(); c=Client(loads(Path(a.config).read_bytes())); print(json.dumps(fetch(c,a.after),indent=2))
if __name__=='__main__':main()
