#!/bin/bash
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[[ $(id -u) == 0 && $# == 2 ]] || { echo 'Usage: bash install.sh VPN_SERVER_IPV4 VPN_WORKER_IPV4'; exit 2; }
[[ ${FZOR_VPN_IF:-} == wg-fzor && $1 == 10.77.70.1 && $2 == 10.77.70.2 ]] || { echo 'Alpha2 requires the dedicated wg-fzor staging profile'; exit 1; }
nft list table inet fzor07_guard >/dev/null || { echo 'Dedicated firewall missing'; exit 1; }
wg show interfaces | tr " " "\n" | grep -Fxq -- "$FZOR_VPN_IF" || { echo "WireGuard not verified";exit 1; }
ip -4 -o addr show dev "$FZOR_VPN_IF" | awk '{print $4}' | cut -d/ -f1 | grep -Fxq -- "$1" || exit 1
ip -4 route get "$2" | awk '{for(i=1;i<NF;i++) if($i=="dev")print $(i+1)}' | grep -Fxq -- "$FZOR_VPN_IF" || exit 1
P=/opt/fzor-gate07
D=/etc/fzor-gate07
U=fzor-gate07
F=/etc/systemd/system/$U.service
[[ ! -e $P && ! -e $D && ! -e $F ]] || { echo 'Existing install, refuse overwrite'; exit 1; }
if id "$U" &>/dev/null; then echo 'User exists'; exit 1; fi
/usr/bin/python3 -I -B verify_bundle.py
systemctl is-active --quiet fzor06-coordinator
/usr/bin/python3 -I -B - "$1" "$2" <<'PY'
import ipaddress,socket,sys
a,b=map(ipaddress.IPv4Address,sys.argv[1:])
nets=list(map(ipaddress.ip_network,['10.0.0.0/8','192.168.0.0/16','172.16.0.0/12']))
if a==b or not all(any(ip in n for n in nets) for ip in (a,b)):sys.exit('Two distinct private IPv4 addresses required')
with socket.socket() as s:s.bind((str(a),18793))
PY
pin=$(runuser -u fzor06-requester -- /usr/bin/python3 -I -B -c "import json;print(json.load(open('/var/lib/fzor06-requester/node.json'))['coordinator_public'])")
umask 022
install -d -m755 "$P" "$P/app"
install -m644 enrollment.py gateway.py manage.py check_network.py check_admin.py requirements-linux.lock verify_environment.py "$P/"
install -m644 app/*.py "$P/app/"
/usr/bin/python3 -m venv "$P/venv"
"$P/venv/bin/python" -m pip --isolated install --only-binary=:all: --require-hashes -r requirements-linux.lock
"$P/venv/bin/python" -m pip check
"$P/venv/bin/python" -I -B "$P/verify_environment.py"
useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$U"
(cd "$P"; runuser -u "$U" -- "$P/venv/bin/python" -B check_admin.py; runuser -u "$U" -- "$P/venv/bin/python" -B check_network.py)
"$P/venv/bin/python" -B "$P/enrollment.py" "$D" init "$1" "$pin"
chgrp "$U" "$D" "$D/peers" "$D"/tls.* "$D/gateway.public.json"
chmod 0750 "$D"
chmod 2750 "$D/peers"
chmod 0640 "$D"/tls.* "$D/gateway.public.json"
sed -e "/^IPAddressAllow=/a IPAddressAllow=$2/32" -e "/^ExecStart=/s/$/ $2/" fzor-gate07.service > "$F"
systemd-analyze verify "$F"
systemctl daemon-reload
install -m600 "$D/gateway.public.json" /root/fzor07-gateway.public.json
echo 'Installed, still stopped. Approve an individual device after VPN/firewall checks.'
