"""Submit one public numeric campaign and verify both workers contributed, on the coordinator."""
import argparse
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

CORE = Path('/opt/fzor-06')
CU, RU = 'fzor06-coordinator', 'fzor06-requester'
DATA = Path('/var/lib') / CU
CONFIG = Path('/var/lib') / RU / 'node.json'
FOUNDER = 'founder-worker'
OP = 'prime-count-v1'


def execute(user, *args):
    cmd = ['runuser', '-u', user, '--', '/usr/bin/python3', '-B', *map(str, args)]
    return json.loads(subprocess.check_output(cmd, timeout=260))


def request(*args):
    return execute(RU, CORE / 'client.py', '--config', CONFIG, *args)


def ready(stats, node):
    if not re.fullmatch(r'pc-[0-9a-f]{12}', node):
        raise ValueError('Expected pc- followed by 12 lowercase hex digits')
    live = {n['id'] for n in stats['nodes'] if n['role'] == 'worker' and n['active'] and n['online']}
    if live != {FOUNDER, node}:
        raise ValueError('Expected just the founder worker and the selected PC online')
    if any(c['state'] in ('active', 'review') for c in stats['campaigns']):
        raise ValueError('Wait for a quiet coordinator')


def rows(cid):
    sql = """import json, sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro', uri=True, timeout=5) as db:
    db.execute('PRAGMA query_only=ON')
    res=db.execute("SELECT worker,count(*) FROM jobs WHERE campaign=? AND state='committed' AND source='exact' GROUP BY worker",(sys.argv[2],))
    print(json.dumps(dict(res)))"""
    return execute(CU, '-I', '-c', sql, DATA / 'compute.db', cid)


def accepted(node, cid, params, result, work):
    # The installed requester CLI has already verified the coordinator signature.
    m = (result.get('manifest') or {}).get('data') or {}
    size = (params['limit'] - 1 + params['chunk'] - 1) // params['chunk']
    return (result['id'] == cid == m.get('campaign') and result['state'] == 'done'
            and result['cached'] == 0 and result['op'] == m['op'] == OP and m['params'] == params
            and m['result'] == {'prime_count': 78498} and len(m['shards']) == size
            and all(s['source'] == 'exact' for s in m['shards'])
            and set(work) == {FOUNDER, node} and min(work.values()) > 0 and sum(work.values()) == size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node')
    parser.add_argument('--submit-public-test', required=True, action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('run on the Ubuntu coordinator as root')
    stats = execute(CU, CORE / 'coordinator.py', '--data', DATA, 'status')
    ready(stats, args.node)
    params = dict(limit=1000000, chunk=10001 + secrets.randbelow(4000))
    cid = request('create', OP, json.dumps(params), '--public-confirmed')['id']
    print('Campaign', cid, flush=True)
    result = request('wait', cid, '--timeout', '180')['campaigns'][0]
    work = rows(cid)
    ok = accepted(args.node, cid, params, result, work)
    print(json.dumps({'pass': ok, 'state': result['state'], 'cached': result['cached'],
                      'founder_commits': work.get(FOUNDER, 0), 'pc_commits': work.get(args.node, 0),
                      'result': ((result.get('manifest') or {}).get('data') or {}).get('result')}))
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
