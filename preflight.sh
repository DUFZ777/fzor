#!/usr/bin/env bash
set -Eeuo pipefail
[[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] || { echo 'NTP is not synchronized'; exit 1; }
if [[ -f /etc/licore-pilot/oros-slice-cap ]]; then
  /usr/bin/python3 - "$(dirname "$(readlink -f "$0")")" <<'PY3'
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from quota_guard import verify_slice
print('Aggregate cgroup verified:',verify_slice(Path('/etc/licore-pilot/oros-slice-cap').read_text().strip()))
PY3
fi
case "${1:-}" in
 coordinator)
  [[ -r /etc/licore-pilot/checkpoint.json && -r /etc/licore-pilot/peers.txt && -r /etc/licore-pilot/firewall-reviewed ]] || { echo 'Missing anchor/peer list/firewall review'; exit 1; }
  ;;
 worker)
  [[ -r /var/lib/licore-pilot-worker/node.json ]] || exit 1
  /usr/bin/python3 "$(dirname "$(readlink -f "$0")")/quota_guard.py" --expected "${OROS_CPU_QUOTA_PERCENT:?configure worker CPU consent first}"
  ;;
 *) exit 2;;
esac
