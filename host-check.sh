#!/usr/bin/env bash
# Read-only host acceptance checks; no network/API calls and no keys printed.
set -Eeuo pipefail
[[ $(id -u) == 0 ]] || exit 1
P=/opt/licore-rs-pilot; U=/var/lib/licore-pilot-personal; W=/var/lib/licore-pilot-worker; D=/var/lib/licore-pilot-coordinator
[[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] || { echo 'NTP FAIL'; exit 1; }
/usr/bin/python3 - <<'PY'
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
assert len(Ed25519PrivateKey.generate().public_key().public_bytes_raw())==32
print('crypto imports OK')
PY
for pair in "licore-pilot-worker:$U/master.key" "licore-pilot-coordinator:$U/master.key" "licore-pilot-worker:$U/requester.json" "licore-pilot-coordinator:$U/requester.json" "licore-pilot-worker:$U/personal.db" "licore-pilot-coordinator:$U/personal.db" "licore-pilot-personal:$W/node.json" "licore-pilot-worker:$D/signing.key" "licore-pilot-personal:$D/signing.key"; do
 user=${pair%%:*}; file=${pair#*:}
 if [[ -e "$file" ]] && runuser -u "$user" -- test -r "$file"; then echo "Isolation FAIL: $user can read $file"; exit 1; fi
done
if [[ -e "$U/master.key" ]]; then
 runuser -u licore-pilot-personal -- /usr/bin/python3 "$P/personal.py" --data "$U" status | /usr/bin/python3 -c 'import json,sys; x=json.load(sys.stdin); assert x["daily_tokens"]==x["daily_microusd"]==0 and not x["models"], "Paid API must remain disabled and unconfigured"; print("API budget zero, no configured models")'
fi
for unit in licore-pilot-coordinator licore-pilot-worker; do
 if systemctl is-active --quiet "$unit"; then
   systemctl show "$unit" -p User -p CPUQuotaPerSecUSec -p CPUUsageNSec -p MemoryMax -p MainPID -p Slice
   pid=$(systemctl show "$unit" -p MainPID --value)
   if [[ "$pid" -gt 0 ]]; then
    /usr/bin/python3 - "$pid" <<'PY'
import sys
from pathlib import Path
keys={x.split(b'=',1)[0].upper() for x in Path('/proc/'+sys.argv[1]+'/environ').read_bytes().split(b'\0')}
assert not any(k in keys for k in (b'OPENAI_API_KEY',b'XAI_API_KEY',b'GEMINI_API_KEY',b'GOOGLE_API_KEY')), 'provider key in compute service environment'
PY
    if [[ "$unit" == licore-pilot-worker ]]; then
      /usr/bin/python3 - "$P" "$pid" <<'PY2'
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from quota_guard import verify_cap
entries=Path('/proc/'+sys.argv[2]+'/environ').read_bytes().split(b'\0')
expected=[x.split(b'=',1)[1].decode('ascii') for x in entries if x.startswith(b'OROS_CPU_QUOTA_PERCENT=')]
if len(expected)!=1: raise SystemExit('Missing worker CPU consent cap')
print('CPU cgroup verified:',verify_cap(expected[0],sys.argv[2]))
PY2
    fi
    if [[ -f /etc/licore-pilot/oros-slice-cap ]]; then
      /usr/bin/python3 - "$P" "$pid" <<'PY3'
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from quota_guard import verify_slice
print('Aggregate cgroup verified:',verify_slice(Path('/etc/licore-pilot/oros-slice-cap').read_text().strip(),sys.argv[2]))
PY3
    elif [[ "$unit" == licore-pilot-coordinator ]]; then
      echo 'NOTE: combined coordinator+worker cap is not configured.'
    fi
   fi
 fi
done
cat /etc/licore-pilot/installed-packages.txt
/usr/bin/python3 "$P/probe.py" --percent 10
echo 'Host checks OK; firewall and remote network tests still required.'
