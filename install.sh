#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
cd "$(dirname "$(readlink -f "$0")")"
[[ $(id -u) == 0 ]] || { echo 'Run as root'; exit 1; }
source /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || { echo 'Ubuntu 24.04 required'; exit 1; }
DEST=/opt/licore-rs-pilot
[[ ! -e "$DEST" ]] || { echo 'Pilot already installed. No overwrite.'; exit 1; }
/usr/bin/python3 -B verify_release.py
[[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] || { echo 'NTP is not synchronized'; exit 1; }
apt-get update
apt-get install -y --no-install-recommends python3 python3-cryptography openssl ca-certificates curl
/usr/bin/python3 -c 'from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; k=Ed25519PrivateKey.generate(); assert len(k.public_key().public_bytes_raw())==32; from cryptography.hazmat.primitives.ciphers.aead import AESGCM; from cryptography.hazmat.primitives.kdf.hkdf import HKDF'
for f in *.sh; do bash -n "$f"; done
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tests -v
for role in coordinator worker personal; do
  name=licore-pilot-$role
  id "$name" >/dev/null 2>&1 || useradd --system --home-dir "/var/lib/$name" --shell /usr/sbin/nologin "$name"
  install -d -m 700 -o "$name" -g "$name" "/var/lib/$name"
done
install -d -m 755 "$DEST" /etc/licore-pilot
install -m 644 *.py "$DEST/"
install -m 755 configure-coordinator.sh configure-node.sh preflight.sh update-anchor.sh host-check.sh configure-quota.sh configure-total-cap.sh "$DEST/"
install -m 644 README.md LICENSE SECURITY.md "$DEST/"
install -d -m 755 "$DEST/docs"
install -m 644 docs/*.md "$DEST/docs/"
dpkg-query -W python3 python3-cryptography openssl ca-certificates curl > /etc/licore-pilot/installed-packages.txt
chmod 644 /etc/licore-pilot/installed-packages.txt
cat <<'EOF'
Code installed; no services enabled, no proxy/firewall changes.
S1: bash /opt/licore-rs-pilot/configure-coordinator.sh S1_IP 8790 S2_IP S3_IP S4_IP S5_IP
S1–S5: bash /opt/licore-rs-pilot/configure-node.sh ... (see README)
EOF
