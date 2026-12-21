#!/bin/bash
# Explicit operator staging: new interface and its own firewall table only.
set -Eeuo pipefail
umask 077
cd "$(dirname "$(readlink -f "$0")")"
[[ $(id -u) == 0 ]] || { echo 'Root required'; exit 2; }
for c in wg wg-quick ip ss nft flock systemctl; do command -v "$c" >/dev/null || { echo "Missing $c"; exit 1; }; done
exec 9>/run/fzor07-vpn-stage.lock
flock -n 9
conf=/etc/wireguard/wg-fzor.conf
case ${1:-} in
  prepare)
    [[ $# == 2 && $2 == --confirm-new-isolated-vpn ]] || exit 2
    /usr/bin/python3 -I -B verify_bundle.py
    systemctl is-active --quiet fzor06-coordinator
    systemctl is-active --quiet fzor06-worker
    if ip link show wg-fzor >/dev/null 2>&1 || [[ -e $conf || -L $conf ]] || nft list table inet fzor07_guard >/dev/null 2>&1; then echo 'Existing FZOR VPN state; refusing to overwrite'; exit 1; fi
    [[ -d /etc/wireguard && ! -L /etc/wireguard && $(stat -c %u /etc/wireguard) == 0 ]] || { echo 'Review /etc/wireguard'; exit 1; }
    [[ ! -e /etc/systemd/system/wg-quick@wg-fzor.service.d ]] || { echo 'Existing service override'; exit 1; }
    [[ -z $(ss -H -lun 'sport = :51840') && -z $(ss -H -ltn 'sport = :18793') ]] || { echo 'Port already in use'; exit 1; }
    tmp=$(mktemp -d /root/fzor07-vpn.XXXXXX)
    madeconf=0; madetable=0; triedup=0; success=0
    cleanup(){
      rc=$?
      trap - EXIT
      if [[ $success == 0 ]]; then
        if [[ $triedup == 1 ]] && ip link show wg-fzor >/dev/null 2>&1; then
          if ! wg-quick down wg-fzor >/dev/null 2>&1; then echo 'Rollback incomplete; retain isolated firewall and config'; exit 1; fi
        fi
        if [[ $madetable == 1 ]]; then nft delete table inet fzor07_guard || echo 'Review isolated firewall table'; fi
        if [[ $madeconf == 1 ]]; then rm -f -- "$conf"; fi
      fi
      rm -rf -- "$tmp"
      exit "$rc"
    }
    trap cleanup EXIT
    ip -j -4 route show table all > "$tmp/routes.json"
    ip -j -4 addr show > "$tmp/addr.json"
    wg show all allowed-ips > "$tmp/allowed.txt"
    /usr/bin/python3 -I -B vpn_plan.py check "$tmp/routes.json" "$tmp/addr.json" "$tmp/allowed.txt"
    /usr/bin/python3 -I -B vpn_plan.py rules > "$tmp/rules.nft"
    nft --check -f "$tmp/rules.nft"
    wg genkey > "$tmp/key"
    { printf '[Interface]\nAddress = 10.77.70.1/30\nListenPort = 51840\nTable = off\nPrivateKey = '; cat "$tmp/key"; } > "$tmp/config"
    (set -o noclobber; cat "$tmp/config" > "$conf")
    madeconf=1
    chmod 600 "$conf"
    nft -f "$tmp/rules.nft"
    madetable=1
    triedup=1
    wg-quick up wg-fzor >/dev/null
    ip -4 -o addr show dev wg-fzor | grep -q '10.77.70.1/30'
    [[ -z $(wg show wg-fzor peers) ]] || exit 1
    success=1
    echo 'Staged; no peers, no gateway listener, no automatic start after reboot.'
    printf 'SERVER_WG_PUBLIC_KEY='; wg show wg-fzor public-key
    ;;
  add-peer)
    [[ $# == 1 ]] || exit 2
    nft list table inet fzor07_guard >/dev/null
    ip -4 -o addr show dev wg-fzor | grep -q '10.77.70.1/30'
    [[ -f $conf && ! -L $conf && $(stat -c '%u:%a:%h' "$conf") == 0:600:1 ]] || exit 1
    [[ -z $(wg show wg-fzor peers) ]] || { echo 'Only one peer in this pilot'; exit 1; }
    ! grep -q '^\[Peer\]' "$conf" || exit 1
    read -r -p 'Windows WireGuard PUBLIC key: ' key
    /usr/bin/python3 -I -B - "$key" <<'PY'
import base64,sys
s=sys.argv[1]; b=base64.b64decode(s,validate=True)
assert len(b)==32 and base64.b64encode(b).decode()==s and any(b), 'Invalid public key'
PY
    [[ $key != "$(wg show wg-fzor public-key)" ]] || exit 1
    tmp=$(mktemp /etc/wireguard/.wg-fzor.XXXXXX)
    trap 'rm -f -- "$tmp"' EXIT
    { cat "$conf"; printf '\n[Peer]\nPublicKey = %s\nAllowedIPs = 10.77.70.2/32\n' "$key"; } > "$tmp"
    wg set wg-fzor peer "$key" allowed-ips 10.77.70.2/32
    if ! mv -fT -- "$tmp" "$conf"; then wg set wg-fzor peer "$key" remove; exit 1; fi
    echo 'One peer added; no administrative access granted.'
    ;;
  status)
    ip -4 -o addr show dev wg-fzor
    printf 'Peer count: '; wg show wg-fzor peers | wc -l
    printf 'Latest handshake(s) (epoch seconds): '; wg show wg-fzor latest-handshakes | awk '{print $2}'
    nft list table inet fzor07_guard
    systemctl is-active fzor06-coordinator fzor06-worker
    ;;
  stop)
    [[ $# == 2 && $2 == --confirm-stop-fzor-vpn ]] || exit 2
    if systemctl is-active --quiet fzor-gate07; then systemctl stop fzor-gate07; fi
    if ip link show wg-fzor >/dev/null 2>&1; then wg-quick down wg-fzor >/dev/null; fi
    if nft list table inet fzor07_guard >/dev/null 2>&1; then nft delete table inet fzor07_guard; fi
    echo 'Dedicated tunnel stopped; config retained. Other interfaces unchanged.'
    ;;
  *) echo 'Usage: vpn-stage.sh prepare --confirm-new-isolated-vpn | add-peer | status | stop --confirm-stop-fzor-vpn'; exit 2;;
esac
