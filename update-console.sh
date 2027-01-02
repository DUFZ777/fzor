#!/bin/bash
# Upgrade only the known system console on an existing Ubuntu first node.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
unset CDPATH
cd "$(dirname "$(readlink -f "$0")")"
old=978bf6ad81ac11b853c4103d9ef082ec58abedfabbc99991b5da0aff31ea2d07
new=791f5f16aadb6333eb114d842227e38a03c52ed8d72e41af0c2a9247d86a6526
bin=/usr/local/bin/fzor
die(){ printf 'STOP. %s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 && $# == 1 && $1 == --apply ]] || die 'Run as root with --apply on the existing first node.'
exec 9>/run/fzor-console-update.lock
flock -n 9 || die 'Console update already in progress.'
for dir in /usr/local /usr/local/bin; do
  [[ -d $dir && ! -L $dir && $(stat -c %u "$dir") == 0 ]] || die "Review $dir"
  (( (8#$(stat -c %a "$dir") & 0022) == 0 )) || die "Review permissions on $dir"
done
[[ -f $bin && ! -L $bin && $(stat -c %u:%h "$bin") == 0:1 ]] || die 'Expected a regular installed console.'
(( (8#$(stat -c %a "$bin") & 0022) == 0 )) || die 'Review console permissions.'
[[ -f fzor.py && ! -L fzor.py ]] || die 'Missing new console.'
digest(){ sha256sum -- "$1" | cut -d' ' -f1; }
[[ $(digest fzor.py) == "$new" ]] || die 'New console checksum mismatch.'
actual=$(digest "$bin")
if [[ $actual == "$new" ]]; then
  echo 'Already up to date.'
  exec /usr/bin/python3 -I -B "$bin" status
fi
[[ $actual == "$old" ]] || die 'Unknown console. Only preview.2 can be replaced.'
network(){
  /usr/bin/python3 -I -B "$1" status --json | /usr/bin/python3 -I -B -c '
import json, re, sys
s = json.load(sys.stdin)
if s["scope"] != "core" or not re.fullmatch("[0-9a-f]{64}", s["network"]):
    sys.exit("Unexpected network")
print(s["network"])'
}
before=$(network "$bin")
tmp=$(mktemp -d /usr/local/bin/.fzor-change.XXXXXXXX)
cleanup(){
  rm -f -- "$tmp/fzor" "$tmp/old"
  rmdir -- "$tmp"
}
trap cleanup EXIT
install -m 755 -o root -g root fzor.py "$tmp/fzor"
[[ $(digest "$tmp/fzor") == "$new" ]] || die 'Staged copy mismatch.'
after=$(network "$tmp/fzor")
[[ $before == "$after" ]] || die 'Coordinator changed. No files replaced.'
bak=$(mktemp -d /root/fzor-console-backup.XXXXXXXX)
install -m 700 -o root -g root "$bin" "$bak/fzor"
install -m 755 -o root -g root "$bak/fzor" "$tmp/old"
[[ $(digest "$tmp/old") == "$old" && $(digest "$bin") == "$old" ]] || die 'Console changed during update.'
echo "Backup: $bak/fzor"
mv -fT -- "$tmp/fzor" "$bin"
if ! final=$(network "$bin") || [[ $final != "$before" ]] || ! "$bin" status; then
  mv -fT -- "$tmp/old" "$bin"
  die 'Status check failed. Previous console restored.'
fi
echo 'Console updated. No service restart or gateway changes.'
