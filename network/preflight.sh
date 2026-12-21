#!/bin/bash
set -eu
echo 'FZOR 0.7 alpha - diagnostic only'
for unit in fzor06-coordinator fzor06-worker; do
  printf '%s ' "$unit"; systemctl is-active "$unit" || true
done
if ss -H -ltn 'sport = :18793' | grep -q .; then echo '18793 IN USE';else echo '18793 free';fi
if command -v wg >/dev/null;then
 echo "WireGuard interfaces: $(wg show interfaces | wc -w)"
else echo 'WireGuard tools not installed'; fi
if dpkg-query -W -f='${Status}' python3-venv 2>/dev/null |grep -q 'install ok installed';then echo 'python3-venv OK';else echo 'python3-venv not confirmed'; fi
for f in /etc/fzor-gate07 /opt/fzor-gate07 /etc/systemd/system/fzor-gate07.service;do if [[ -e "$f" ]];then echo "Existing $f";fi;done
runuser -u fzor06-requester -- /usr/bin/python3 -B /opt/fzor-06/network_view.py --config /var/lib/fzor06-requester/node.json | /usr/bin/python3 -I -B -c "import json,sys;d=json.load(sys.stdin);print({k:d[k] for k in ('version','workers_online','failed_attempts','live_leases','ready_fragments')})"
