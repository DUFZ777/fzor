#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]] || exit 1
D=/var/lib/licore-pilot-coordinator; P=/opt/licore-rs-pilot; C=/etc/licore-pilot; HOST=${1:?private IPv4}; PORT=${2:?port}; shift 2; PEERS=("$HOST" "$@")
python3 - "$HOST" "$PORT" "${PEERS[@]}" <<'PY'
import ipaddress,sys
x=ipaddress.IPv4Address(sys.argv[1]); p=int(sys.argv[2]); assert any(x in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8')) and 1024<=p<=65535 and str(p)==sys.argv[2] and str(x)==sys.argv[1]
peers=sys.argv[3:]; assert 1<=len(peers)<=5 and len(peers)==len(set(peers)) and all(str(ipaddress.IPv4Address(y))==y and any(ipaddress.IPv4Address(y) in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')) for y in peers)
PY
[[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] || { echo 'NTP is not synchronized'; exit 1; }
[[ ! -e "$D/signing.key" && ! -e /etc/systemd/system/licore-pilot-coordinator.service ]] || { echo 'Already configured; do not overwrite'; exit 1; }
ip -4 addr show | grep -F "inet $HOST/" >/dev/null || { echo 'Private IP not assigned'; exit 1; }
if ss -ltnH "sport = :$PORT" | grep -q .; then echo 'Port busy'; exit 1; fi
# Independent pilot CA, private CA key root-only, leaf key coordinator-only.
install -d -m 700 "$C/ca-private"
openssl req -x509 -newkey rsa:3072 -nodes -days 365 -subj '/CN=FZOR Pilot CA' -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' -addext 'keyUsage=critical,keyCertSign,cRLSign' -keyout "$C/ca-private/ca.key" -out "$C/ca.crt"
openssl req -new -newkey rsa:3072 -nodes -subj "/CN=$HOST" -keyout "$D/tls.key" -out "$C/ca-private/leaf.csr"
printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:%s\n' "$HOST" > "$C/ca-private/ext.cnf"
openssl x509 -req -in "$C/ca-private/leaf.csr" -CA "$C/ca.crt" -CAkey "$C/ca-private/ca.key" -CAcreateserial -days 90 -extfile "$C/ca-private/ext.cnf" -out "$D/tls.crt"
chmod 644 "$C/ca.crt"; chown licore-pilot-coordinator:licore-pilot-coordinator "$D/tls.key" "$D/tls.crt"; chmod 600 "$D/tls.key" "$D/tls.crt"
runuser -u licore-pilot-coordinator -- /usr/bin/python3 "$P/coordinator.py" --data "$D" init > "$C/coordinator-public.json"
chmod 644 "$C/coordinator-public.json"
runuser -u licore-pilot-coordinator -- /usr/bin/python3 "$P/coordinator.py" --data "$D" checkpoint > "$C/checkpoint.json"
chmod 644 "$C/checkpoint.json"
printf '%s\n' "${PEERS[@]}" > "$C/peers.txt"
chmod 644 "$C/peers.txt"
cat > /etc/systemd/system/licore-pilot-coordinator.service <<EOF
[Unit]
Description=FZOR closed pilot coordinator
After=network-online.target
Wants=network-online.target
[Service]
User=licore-pilot-coordinator
Group=licore-pilot-coordinator
WorkingDirectory=$P
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStartPre=/bin/bash $P/preflight.sh coordinator
ExecStart=/usr/bin/python3 $P/transport.py --data $D --host $HOST --port $PORT --cert $D/tls.crt --key $D/tls.key --anchor $C/checkpoint.json --peers ${PEERS[*]}
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadWritePaths=$D
MemoryMax=512M
TasksMax=48
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
cat "$C/coordinator-public.json"; sha256sum "$C/ca.crt" "$C/coordinator-public.json" "$C/checkpoint.json"
echo "Restrict TCP $PORT to the five trusted hosts on your existing private network before starting."
echo 'After checking: systemctl enable --now licore-pilot-coordinator'
