#!/usr/bin/env bash
# RC3/RC4/0.5 doc2 -> FZOR 0.6 RC1 code-only upgrade. Deliberately preserves systemd units, state, keys and networking.
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]] || { echo 'Run as root'; exit 1; }
cd "$(dirname "$(readlink -f "$0")")"
SRC=$PWD; P=/opt/licore-rs-pilot
MODE=${1:---check}
[[ "$MODE" == --check || "$MODE" == --apply ]] || exit 1
[[ -d "$P" && ! -L "$P" && ! -L "$P/docs" && $(stat -c %u "$P") == 0 ]] || { echo 'Missing or unsafe existing installation'; exit 1; }
/usr/bin/python3 -B verify_release.py
BASE=''
for manifest in RC05_DOC2_INSTALLED_SHA256SUMS RC4_FINAL_INSTALLED_SHA256SUMS RC3_INSTALLED_SHA256SUMS; do
  if ( cd "$P"; sha256sum --status -c "$SRC/$manifest" ); then BASE=$manifest; break; fi
done
[[ -n "$BASE" ]] || { echo 'Installed code differs from known RC3, RC4 Final or RC05 doc2. Stop; review local modifications.'; exit 1; }
while read -r hash file; do
  [[ -f "$P/$file" && ! -L "$P/$file" && $(stat -c %u "$P/$file") == 0 ]] || { echo "Unsafe/missing baseline file: $file"; exit 1; }
done < "$BASE"
# Do not overwrite any destination absent from the matched baseline.
for f in *.py README.md LICENSE SECURITY.md configure-coordinator.sh configure-node.sh preflight.sh update-anchor.sh host-check.sh configure-quota.sh configure-total-cap.sh docs/*.md; do
  if [[ -e "$P/$f" || -L "$P/$f" ]]; then
    awk -v path="$f" 'substr($0,67)==path {found=1} END {exit !found}' "$BASE" && [[ -f "$P/$f" && ! -L "$P/$f" ]] || { echo "Unreviewed destination: $f"; exit 1; }
  fi
done
if [[ "$MODE" == --check ]]; then echo "Matched $BASE. No changes made."; exit 0; fi
source /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || { echo 'Ubuntu 24.04 required'; exit 1; }
[[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] || { echo 'NTP not synchronized'; exit 1; }
for u in licore-pilot-coordinator.service licore-pilot-worker.service; do
  load=$(systemctl show "$u" -p LoadState --value || true)
  [[ "$load" == not-found ]] && continue
  [[ "$load" == loaded ]] || { echo "Cannot verify unit $u"; exit 1; }
  state=$(systemctl show "$u" -p ActiveState --value)
  [[ "$state" == inactive || "$state" == failed ]] || { echo "Stop $u first"; exit 1; }
done
D=/var/lib/licore-pilot-coordinator
# Read-only check: no unfinished campaigns on S1. No database or key modified.
if [[ -d "$D" ]]; then
  /usr/bin/python3 - "$D" <<'PY'
import sqlite3,sys
from pathlib import Path
for p in Path(sys.argv[1]).glob('*.db'):
    with sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='campaigns'").fetchone():
            if db.execute("SELECT count(*) FROM campaigns WHERE state='active'").fetchone()[0]: raise SystemExit('Active campaigns: finish or cancel before upgrading S1')
PY
fi
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tests -v
read -rp 'Confirm code-only upgrade, services remain stopped. Type yes: ' CONFIRM
[[ "$CONFIRM" == yes ]] || exit 1
STAGE=$(mktemp -d /opt/.fzor-06.XXXXXX); BACKUP=$(mktemp -d /opt/licore-rs-pilot.pre06-backup.XXXXXX)
trap 'rm -rf -- "$STAGE"' EXIT
cp -a "$P/." "$STAGE/"
install -m 644 *.py "$STAGE/"
install -m 755 configure-coordinator.sh configure-node.sh preflight.sh update-anchor.sh host-check.sh configure-quota.sh configure-total-cap.sh "$STAGE/"
install -m 644 README.md LICENSE SECURITY.md "$STAGE/"
install -d -m 755 "$STAGE/docs"; install -m 644 docs/*.md "$STAGE/docs/"
chmod 755 "$STAGE"
mv -- "$P" "$BACKUP/installed"
if ! mv -- "$STAGE" "$P"; then mv -- "$BACKUP/installed" "$P"; exit 1; fi
trap - EXIT
printf 'Code upgraded. Backup: %s/installed\n' "$BACKUP"
echo 'No units, secrets, database, firewall or VPN changed. Existing quota drop-ins must remain valid; additive telemetry, slot, resource and contribution tables/indexes are created at coordinator startup. Recheck host before restart.'
