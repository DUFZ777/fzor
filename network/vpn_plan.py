"""Validate overlap and render a narrowly scoped, separate nftables table."""
import ipaddress as ip
import json,sys
NET=ip.IPv4Network('10.77.70.0/30')
HOST='10.77.70.1'
PEER='10.77.70.2'
IFACE='wg-fzor'
TABLE='fzor07_guard'

def check_overlap(routes,addresses,allowed_ips):
    candidates=[]
    for r in routes:
        dst=r.get('dst','default')
        if dst not in ('default','0.0.0.0/0'):candidates.append(dst)
    for interface in addresses:
        for a in interface.get('addr_info',[]):
            if a.get('family')=='inet':candidates.append(f"{a['local']}/{a['prefixlen']}")
    for line in allowed_ips.splitlines():
        candidates.extend(x for x in line.replace(',',' ').split()[2:] if x not in ('(none)','none'))
    for s in candidates:
        n=ip.ip_network(s,strict=False)
        if n.version==4 and n.overlaps(NET):raise ValueError('Overlap with existing IPv4 network: '+str(n))

def rules():
    return '''table inet fzor07_guard {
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
}
'''
if __name__=='__main__':
    if sys.argv[1:] == ['rules']:print(rules(),end='')
    elif len(sys.argv)==5 and sys.argv[1]=='check':
        from pathlib import Path
        check_overlap(json.loads(Path(sys.argv[2]).read_text()),json.loads(Path(sys.argv[3]).read_text()),Path(sys.argv[4]).read_text())
        print('No overlap with configured IPv4 routes, addresses or WireGuard AllowedIPs')
    else:sys.exit('Usage: vpn_plan.py rules | check ROUTES ADDRESSES ALLOWED_IPS')
