#!/usr/bin/env bash
# Existing worker: explicit consent, no auto-start, no edits to vendor unit or firewall.
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]] || exit 1
P=/opt/licore-rs-pilot
U=licore-pilot-worker.service
Q=${1:?integer percent of ONE CPU (e.g. 80)}
[[ "$Q" =~ ^([1-9][0-9]?|100)$ ]] || exit 1
[[ -f /etc/systemd/system/$U && -f /var/lib/licore-pilot-worker/node.json ]] || { echo 'No configured worker'; exit 1; }
state=$(systemctl show "$U" -p ActiveState --value)
[[ "$state" == inactive || "$state" == failed ]] || { echo 'Stop worker first'; exit 1; }
MAX=$(/usr/bin/python3 "$P/probe.py" --percent 10 --quota); MAX=${MAX%?}
(( Q<=MAX )) || { echo "Requested cap exceeds current 10% ceiling ($MAX%)"; exit 1; }
read -rp "Confirm voluntary cap $Q% of ONE CPU (never increase a previously agreed cap without consent). Type yes: " CONFIRM
[[ "$CONFIRM" == yes ]] || exit 1
D=/etc/systemd/system/$U.d; F=$D/90-oros-quota.conf
[[ ! -e "$F" && ! -L "$F" ]] || { echo 'Existing quota override; inspect manually, no overwrite'; exit 1; }
install -d -m 755 "$D"
( set -o noclobber; printf '[Service]\nCPUQuota=%s%%\nEnvironment=OROS_CPU_QUOTA_PERCENT=%s\n' "$Q" "$Q" > "$F" )
if ! systemctl daemon-reload || ! systemd-analyze verify "$U"; then
  rm -f -- "$F"; systemctl daemon-reload || true; echo 'Quota override verification failed; removed new override'; exit 1
fi
echo 'Quota override installed. Start separately, then run host-check.sh. No service started.'
