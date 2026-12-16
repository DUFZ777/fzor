#!/usr/bin/env bash
# Install only a checkpoint retrieved from independently retained trusted copy.
set -Eeuo pipefail
[[ $(id -u) == 0 ]] || exit 1
C=/etc/licore-pilot; D=/var/lib/licore-pilot-coordinator; P=/opt/licore-rs-pilot
SOURCE=${1:?checkpoint file from external trusted copy}; EXPECTED=${2:?expected SHA256}
T=$(mktemp "$C/.anchor.XXXXXX"); trap 'rm -f "$T"' EXIT
install -m 644 "$SOURCE" "$T"
[[ "$EXPECTED" =~ ^[a-fA-F0-9]{64}$ && "${EXPECTED,,}" == "$(sha256sum "$T" | cut -d' ' -f1)" ]] || { echo 'Fingerprint mismatch'; exit 1; }
runuser -u licore-pilot-coordinator -- /usr/bin/python3 "$P/coordinator.py" --data "$D" check "$T"
/usr/bin/python3 - "$C/checkpoint.json" "$T" <<'PY'
import json,sys
old,new=[json.load(open(p))['data'] for p in sys.argv[1:]]
if new['seq']<old['seq'] or (new['seq']==old['seq'] and new['hash']!=old['hash']): raise SystemExit('checkpoint downgrade')
PY
mv -f "$T" "$C/checkpoint.json"
echo 'Anchor installed. External copy must remain separate.'
