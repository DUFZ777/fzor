#!/usr/bin/env bash
# New, private, loopback-only single-host FZOR 0.6 pilot. No existing pilot touched.
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[[ $(id -u) == 0 && ${1:-} == --confirm-new-isolated-node ]] || { echo 'Root: bash first-node.sh --confirm-new-isolated-node [slots] [RAM_MiB]'; exit 2; }
slots=${2:-6}; memory=${3:-4096}
[[ $slots =~ ^[0-9]+$ && $memory =~ ^[0-9]+$ ]] || exit 2
[[ $slots -ge 1 && $slots -le 16 && $memory -ge $((slots*256)) && $memory -le 65536 ]] || exit 2
P=/opt/fzor-06; C=/var/lib/fzor06-coordinator; W=/var/lib/fzor06-worker; R=/var/lib/fzor06-requester
CU=fzor06-coordinator; WU=fzor06-worker; RU=fzor06-requester
systemctl --version | head -1
# A new VM can boot before the time service reports its first sync.
# Keep the time requirement and do not touch any service until it is met.
deadline=$((SECONDS+120))
while :; do
  synced=$(timeout 5s timedatectl show -p NTPSynchronized --value) || { echo 'Clock status unavailable'; exit 1; }
  case "$synced" in
    yes) break ;;
    no) if (( SECONDS >= deadline )); then echo 'Clock not synchronized after 120 s. Check timedatectl status.'; exit 1; fi ;;
    *) echo 'Unknown clock state'; exit 1 ;;
  esac
  if [[ -z ${waiting_for_time:-} ]]; then echo 'Waiting up to 120 s for clock synchronization'; waiting_for_time=1; fi
  sleep 2
done
/usr/bin/python3 -B verify_release.py
/usr/bin/python3 -B - "$slots" "$memory" <<'PY'
import os,sys,socket
from quota_guard import worker_limits
from protocol import key_from,new_key
n=int(sys.argv[1]); m=int(sys.argv[2]); worker_limits(n*100,n,m)
assert n<=len(os.sched_getaffinity(0)), 'CPU count insufficient'
assert int(open('/proc/meminfo').readline().split()[1])//1024 >= m+1024, 'RAM insufficient'
key_from(new_key())
with socket.socket() as s:s.bind(('127.0.0.1',18790))
PY
for path in "$P" "$C" "$W" "$R" /etc/systemd/system/fzor06-coordinator.service /etc/systemd/system/fzor06-worker.service; do
  [[ ! -e $path ]] || { echo "Existing dedicated node: $path; do not overwrite"; exit 1; }
done
for unit in fzor06-coordinator.service fzor06-worker.service; do
  [[ "$(systemctl show "$unit" -p LoadState --value)" == not-found ]] || { echo "Existing unit $unit"; exit 1; }
done
for name in "$CU" "$WU" "$RU"; do
  if getent passwd "$name" >/dev/null; then echo "Existing account $name; refuse"; exit 1; fi
done
# No package install, no VPN/firewall modifications, no unrelated service stops.
cleanup() { systemctl stop fzor06-worker.service fzor06-coordinator.service 2>/dev/null || true; echo 'New units stopped after failure. Existing pilot untouched. New files retained for diagnosis.' >&2; }
trap cleanup ERR
for pair in "$CU:$C" "$WU:$W" "$RU:$R"; do
  name=${pair%%:*}; dir=${pair#*:}
  useradd --system --user-group --home-dir "$dir" --shell /usr/sbin/nologin "$name"
  install -d -m 700 -o "$name" -g "$name" "$dir"
done
install -d -m 755 "$P"
install -m 644 *.py "$P/"
install -m 755 first-node.sh "$P/"
# Initialize under the service identity with private permissions before systemd starts.
runuser -u "$CU" -- /usr/bin/python3 -I -B - "$C/compute.db" <<'PYDB'
import os, sys
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
try:
    os.fchmod(fd, 0o600)
finally:
    os.close(fd)
PYDB
pub=$(runuser -u "$CU" -- /usr/bin/python3 -B "$P/coordinator.py" --data "$C" init | /usr/bin/python3 -c 'import json,sys; print(json.load(sys.stdin)["public"])')
[[ $(stat -c '%a:%U' "$C/compute.db") == "600:$CU" ]] || { echo 'Unexpected database permissions'; exit 1; }
for role in worker requester; do
  if [[ $role == worker ]]; then dir=$W; account=$WU; id=founder-worker; extra=(--consent); else dir=$R; account=$RU; id=founder-requester; extra=(); fi
  runuser -u "$account" -- /usr/bin/python3 -B "$P/client.py" --config "$dir/node.json" init --id "$id" --role "$role" --url http://127.0.0.1:18790 --public "$pub" --allow-loopback-http "${extra[@]}" > "$C/$role.public.json"
  chown "$CU:$CU" "$C/$role.public.json"; chmod 600 "$C/$role.public.json"
  hash=$(sha256sum "$C/$role.public.json" | cut -d' ' -f1)
  runuser -u "$CU" -- /usr/bin/python3 -B "$P/coordinator.py" --data "$C" enroll "$C/$role.public.json" --sha256 "$hash"
done
runuser -u "$CU" -- /usr/bin/python3 -B "$P/coordinator.py" --data "$C" set-slots founder-worker "$slots"
cat > /etc/systemd/system/fzor06-coordinator.service <<EOF
[Unit]
Description=FZOR 0.6 isolated coordinator (loopback only)
After=network.target
[Service]
User=$CU
Group=$CU
ExecStart=/usr/bin/python3 -B $P/transport.py --data $C --host 127.0.0.1 --port 18790
Restart=on-failure
RestartSec=5
CPUQuota=200%
MemoryMax=768M
MemorySwapMax=0
TasksMax=80
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=$C
CapabilityBoundingSet=
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
IPAddressDeny=any
IPAddressAllow=localhost
UMask=0077
[Install]
WantedBy=multi-user.target
EOF
cat > /etc/systemd/system/fzor06-worker.service <<EOF
[Unit]
Description=FZOR 0.6 isolated multicore worker
After=fzor06-coordinator.service
Wants=fzor06-coordinator.service
[Service]
User=$WU
Group=$WU
ExecStart=/usr/bin/python3 -B $P/worker.py --config $W/node.json --parallel $slots --memory-mib $memory
Environment=OROS_CPU_QUOTA_PERCENT=$((slots*100))
Environment=FZOR_WORKER_SLOTS=$slots
Environment=FZOR_WORKER_MEMORY_MIB=$memory
CPUQuota=$((slots*100))%
MemoryMax=${memory}M
MemorySwapMax=0
TasksMax=$((32+slots*4))
Restart=on-failure
RestartSec=5
RestartPreventExitStatus=77
KillMode=control-group
TimeoutStopSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=$W
CapabilityBoundingSet=
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
IPAddressDeny=any
IPAddressAllow=localhost
UMask=0077
[Install]
WantedBy=multi-user.target
EOF
systemd-analyze verify /etc/systemd/system/fzor06-coordinator.service /etc/systemd/system/fzor06-worker.service
systemctl daemon-reload
systemctl start fzor06-coordinator.service
ready=0
for i in {1..15}; do
  if curl --noproxy "*" -fs --max-time 2 http://127.0.0.1:18790/health | \
     /usr/bin/python3 -I -B -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("version")=="0.6.0-rc1" and d.get("status")=="ok" else 1)' 2>/dev/null; then
    ready=1
    break
  fi
  sleep 1
done
[[ $ready == 1 ]] || { echo 'Coordinator did not become ready' >&2; false; }
systemctl start fzor06-worker.service
# The first heartbeat can arrive before capacity. Only report failure after the wait.
ready=0
for i in {1..20}; do
  if snapshot=$(runuser -u "$RU" -- /usr/bin/python3 -B "$P/network_view.py" --config "$R/node.json" 2>/dev/null) &&
     /usr/bin/python3 -I -B -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["workers_online"]==1 and d["reported_cpu_millicores"]>0 else 1)' <<<"$snapshot" 2>/dev/null; then
    ready=1
    break
  fi
  sleep 1
done
[[ $ready == 1 ]] || { echo 'No signed worker capacity after startup' >&2; false; }
echo 'Verified coordinator and worker capacity'
pid=$(systemctl show fzor06-worker.service -p MainPID --value)
/usr/bin/python3 -B - "$P" "$pid" "$slots" "$memory" <<'PY'
import sys
sys.path.insert(0,sys.argv[1])
from quota_guard import verify_worker_cap
n=int(sys.argv[3]);print(verify_worker_cap(n*100,n,int(sys.argv[4]),sys.argv[2]))
PY
# A cold, multi-fragment, exact acceptance campaign on the new network.
campaign=$(runuser -u "$RU" -- /usr/bin/python3 -B "$P/client.py" --config "$R/node.json" create prime-count-v1 '{"limit":1000000,"chunk":100000}' --public-confirmed | /usr/bin/python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
runuser -u "$RU" -- /usr/bin/python3 -B "$P/client.py" --config "$R/node.json" wait "$campaign" --timeout 120 | /usr/bin/python3 -c 'import sys,json; d=json.load(sys.stdin)["campaigns"][0]; assert d["state"]=="done" and d["manifest"]["data"]["result"]=={"prime_count":78498}; print("Verified: primes <= 1,000,000 = 78,498")'
# Enable persistent boot only after verified health/capacity and exact result.
systemctl enable fzor06-coordinator.service fzor06-worker.service
trap - ERR
echo 'New isolated FZOR services active and enabled; old pilot untouched. No public enrollment or external listener.'
