"""FZOR Network Alpha 2. Read-only check of the pre-approval state on Ubuntu."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

IFACE, HOST, PC = 'wg-fzor', '10.77.70.1', '10.77.70.2'
GATE = 'fzor-gate07'
D = Path('/etc') / GATE
P = Path('/opt') / GATE
ENV = dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin', LC_ALL='C', PYTHONDONTWRITEBYTECODE='1')


def run(*cmd):
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, timeout=15, env=ENV).stdout.strip()


def regular(p, mode=None):
    s = p.lstat()
    return (stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == 0
            and (stat.S_IMODE(s.st_mode) == mode if mode is not None else not s.st_mode & 0o022))


def tcp(port):
    rows = run('ss', '-H', '-ltn', 'sport = :' + str(port)).splitlines()
    return [row.split()[3] for row in rows]


def check_rules(text):
    # Compare complete lines, chain order and verdicts. Unexpected formats need review.
    text = re.sub(r'counter packets \d+ bytes \d+', 'counter', text)
    text = text.replace('priority filter - 5;', 'priority -5;')
    text = text.replace('{ established, new }', '{ new, established }')
    expected = """table inet fzor07_guard {
chain input {
type filter hook input priority -5; policy accept;
iifname "wg-fzor" ip saddr 10.77.70.2 ip daddr 10.77.70.1 tcp dport 18793 ct state { new, established } counter accept
iifname "wg-fzor" counter drop
iifname != "lo" tcp dport 18793 counter drop
}
chain forward {
type filter hook forward priority -5; policy accept;
iifname "wg-fzor" counter drop
oifname "wg-fzor" counter drop
}
chain output {
type filter hook output priority -5; policy accept;
oifname "wg-fzor" ip saddr 10.77.70.1 ip daddr 10.77.70.2 tcp sport 18793 ct state established counter accept
oifname "wg-fzor" counter drop
}
}"""
    def rows(s):
        return [' '.join(x.split()) for x in s.splitlines() if x.strip()]
    return rows(text) == rows(expected)


def peer_ok(paired):
    peers = run('wg', 'show', IFACE, 'allowed-ips').splitlines()
    if not paired:
        return not peers
    if len(peers) != 1 or peers[0].split()[1:] != [PC + '/32']:
        return False
    hand = run('wg', 'show', IFACE, 'latest-handshakes').split()
    return (len(hand) == 2 and hand[0] == peers[0].split()[0] and
            int(hand[1]) > 0 and 0 <= time.time() - int(hand[1]) <= 180)


def public_ok(expected):
    source, copy = D / 'gateway.public.json', Path('/root/fzor07-gateway.public.json')
    if not (regular(source, 0o640) and regular(copy, 0o600)):
        return False
    raw = source.read_bytes()
    if len(raw) >= 8192 or raw != copy.read_bytes():
        return False
    g = json.loads(raw)
    return (set(g) == {'cert', 'host', 'pin'} and g['host'] == HOST
            and g['cert'].encode() == (D / 'tls.pem').read_bytes()
            and (expected is None or hashlib.sha256(raw).hexdigest() == expected.lower()))


def vpn_address():
    data = json.loads(run('ip', '-j', '-4', 'addr', 'show', 'dev', IFACE))
    return (len(data) == 1 and 'UP' in data[0]['flags']
            and [(a['local'], a['prefixlen']) for a in data[0]['addr_info']] == [(HOST, 30)]
            and json.loads(run('ip', '-j', '-4', 'route', 'get', PC))[0]['dev'] == IFACE
            and run('wg', 'show', IFACE, 'listen-port') == '51840')


def property_is(name, field, value):
    return run('systemctl', 'show', name, '-p', field, '--value') == value


def checks(paired, expected):
    for unit in ('fzor06-coordinator', 'fzor06-worker'):
        yield unit, lambda unit=unit: property_is(unit, 'ActiveState', 'active')
    yield 'Coordinator loopback', lambda: tcp(18790) == ['127.0.0.1:18790']
    yield 'Gateway installed', lambda: property_is(GATE, 'LoadState', 'loaded') and regular(P / 'gateway.py')
    yield 'Gateway stopped', lambda: property_is(GATE, 'ActiveState', 'inactive') and not tcp(18793)
    yield 'No boot activation', lambda: all(property_is(s, 'UnitFileState', 'disabled')
                                            for s in (GATE, 'wg-quick@wg-fzor.service'))
    yield 'No approved worker policy', lambda: (D / 'peers').is_dir() and not list((D / 'peers').iterdir())
    yield 'Gateway public files', lambda: public_ok(expected)
    yield 'TLS key and VPN config modes', lambda: regular(D / 'tls.key', 0o640) and regular(Path('/etc/wireguard/wg-fzor.conf'), 0o600)
    yield 'Certificate valid for 24h', lambda: run('openssl', 'x509', '-in', str(D / 'tls.pem'), '-noout', '-checkend', '86400') is not None
    yield 'Dedicated VPN and route', vpn_address
    yield 'Dedicated nftables table', lambda: check_rules(run('nft', 'list', 'table', 'inet', 'fzor07_guard'))
    yield 'One recent handshake' if paired else 'No VPN peers yet', lambda: peer_ok(paired)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--paired', action='store_true', help='expect one recent VPN peer, before FZOR approval')
    parser.add_argument('--sha256', help='trusted gateway public JSON fingerprint')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('run on the Ubuntu server as root')
    failures = 0
    for name, check in checks(args.paired, args.sha256):
        try:
            ok = check()
        except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.SubprocessError):
            ok = False
        print('OK    ' if ok else 'REVIEW', name)
        failures += not ok
    if failures:
        print('STOP. Review staging before approval. Do not rerun the installer.')
        return 1
    print('VPN PAIRED' if args.paired else 'STAGED', '| local checks only. WAN computation unverified.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
