#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]] || exit 1
P=/opt/licore-rs-pilot; C=/etc/licore-pilot; W=/var/lib/licore-pilot-worker; U=/var/lib/licore-pilot-personal
ID=${1:?node ID}; URL=${2:?https URL}; CA=${3:?CA path}; PUBLIC_JSON=${4:?coordinator public JSON}; PERCENT=${5:-10}
[[ "$ID" =~ ^[a-zA-Z0-9_-]{1,32}$ && "$PERCENT" =~ ^([1-9]|10)$ ]] || exit 1
[[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] || { echo 'NTP is not synchronized'; exit 1; }
[[ ! -e "$W/node.json" && ! -e "$U/requester.json" && ! -e "$U/master.key" ]] || { echo 'Already configured; stop to protect identities'; exit 1; }
for f in "$CA" "$PUBLIC_JSON"; do
  sha256sum "$f"
  read -rp 'Enter expected SHA256 from independent trusted channel: ' EXPECTED
  [[ "$EXPECTED" =~ ^[a-fA-F0-9]{64}$ && "${EXPECTED,,}" == "$(sha256sum "$f" | cut -d' ' -f1)" ]] || { echo 'Fingerprint mismatch'; exit 1; }
done
PUBLIC=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["public"])' "$PUBLIC_JSON")
if [[ $(readlink -f "$CA") != "$C/ca.crt" ]]; then install -m 644 "$CA" "$C/ca.crt"; fi
runuser -u licore-pilot-personal -- /usr/bin/python3 "$P/personal.py" --data "$U" init
runuser -u licore-pilot-personal -- /usr/bin/python3 "$P/client.py" --config "$U/requester.json" init --id "$ID-requester" --role requester --url "$URL" --public "$PUBLIC" --ca "$C/ca.crt" > "$C/$ID-requester.public.json"
chmod 644 "$C/$ID-requester.public.json"
/usr/bin/python3 "$P/probe.py" --percent "$PERCENT"
read -rp "Voluntarily allow public computations, maximum $PERCENT% of effective CPU (no GPU)? Type yes: " CONSENT
if [[ "$CONSENT" != yes ]]; then echo 'Personal requester configured. No worker created.'; exit 0; fi
QUOTA=$(/usr/bin/python3 "$P/probe.py" --percent "$PERCENT" --quota)
runuser -u licore-pilot-worker -- /usr/bin/python3 "$P/client.py" --config "$W/node.json" init --id "$ID-worker" --role worker --url "$URL" --public "$PUBLIC" --ca "$C/ca.crt" --consent > "$C/$ID-worker.public.json"
chmod 644 "$C/$ID-worker.public.json"
cat > /etc/systemd/system/licore-pilot-worker.service <<EOF
[Unit]
Description=FZOR voluntary closed pilot worker
After=network-online.target
Wants=network-online.target
[Service]
User=licore-pilot-worker
Group=licore-pilot-worker
WorkingDirectory=$P
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=OROS_CPU_QUOTA_PERCENT=${QUOTA%?}
ExecStartPre=/bin/bash $P/preflight.sh worker
ExecStart=/usr/bin/python3 $P/worker.py --config $W/node.json
Restart=on-failure
RestartPreventExitStatus=77
RestartSec=10
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadWritePaths=$W
CPUQuota=$QUOTA
CPUWeight=10
Nice=19
MemoryMax=256M
TasksMax=16
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
printf 'Enroll these public files on S1:\n%s\n%s\n' "$C/$ID-requester.public.json" "$C/$ID-worker.public.json"
sha256sum "$C/$ID-requester.public.json" "$C/$ID-worker.public.json"
echo 'After enrollment and explicit consent: systemctl enable --now licore-pilot-worker'
