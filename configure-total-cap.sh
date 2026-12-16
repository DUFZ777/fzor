#!/usr/bin/env bash
# Optional S1 aggregate cap for coordinator + worker only. Does not limit requester CLI or other applications.
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]] || exit 1
P=/opt/licore-rs-pilot; C=/etc/licore-pilot; S=oros-pilot.slice
Q=${1:?integer aggregate percent of ONE CPU}
[[ "$Q" =~ ^([1-9][0-9]?|100)$ ]] || exit 1
MAX=$(/usr/bin/python3 "$P/probe.py" --percent 10 --quota); MAX=${MAX%?}
(( Q<=MAX )) || { echo "Aggregate cap exceeds current 10% ceiling ($MAX%)"; exit 1; }
units=(licore-pilot-coordinator.service licore-pilot-worker.service)
files=("/etc/systemd/system/$S" "$C/oros-slice-cap")
for u in "${units[@]}"; do
  [[ -f /etc/systemd/system/$u ]] || { echo "Missing unit $u"; exit 1; }
  state=$(systemctl show "$u" -p ActiveState --value)
  [[ "$state" == inactive || "$state" == failed ]] || { echo "Stop $u first"; exit 1; }
  files+=("/etc/systemd/system/$u.d/91-oros-slice.conf")
done
for f in "${files[@]}"; do [[ ! -e "$f" && ! -L "$f" ]] || { echo "Refusing overwrite: $f"; exit 1; }; done
read -rp "Confirm combined coordinator+worker cap $Q% of ONE CPU; re-calibration required. Type yes: " CONFIRM
[[ "$CONFIRM" == yes ]] || exit 1
created=()
rollback(){ local rc=$?; if (( rc!=0 )); then for f in "${created[@]}"; do rm -f -- "$f"; done; systemctl daemon-reload || true; fi; }
trap rollback EXIT
( set -o noclobber; printf '[Unit]\nDescription=FZOR collective service aggregate cap\n[Slice]\nCPUQuota=%s%%\n' "$Q" > "${files[0]}" ); created+=("${files[0]}")
( set -o noclobber; printf '%s\n' "$Q" > "${files[1]}" ); created+=("${files[1]}"); chmod 644 "${files[1]}"
for f in "${files[@]:2}"; do
  install -d -m 755 "$(dirname "$f")"
  ( set -o noclobber; printf '[Service]\nSlice=%s\n' "$S" > "$f" ); created+=("$f")
done
systemctl daemon-reload
systemd-analyze verify "$S" "${units[@]}"
echo 'Configured aggregate limit; no services started. Start separately and verify host-check.sh; repeat calibration.'
