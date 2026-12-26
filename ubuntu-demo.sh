#!/usr/bin/env bash
# One CPU-only, disposable test. Does not install into the working node.
set -Eeuo pipefail
umask 077
if [[ $# != 1 || $1 != --run ]]; then
    echo "Usage: bash ubuntu-demo.sh --run" >&2
    exit 2
fi
cd -- "$(dirname -- "$0")"
if (( EUID == 0 )); then
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin
    [[ -d /run/systemd/system ]] || { echo "A systemd host or a regular user is required." >&2; exit 1; }
    # The transient account cannot read /root. Stage only public program files.
    stage=$(mktemp -d /run/fzor-demo.XXXXXXXX)
    trap 'rm -rf -- "$stage"' EXIT
    for f in ubuntu-demo.sh volunteer.py trial_service.py trial.py trial-linux.lock \
             protocol.py coordinator.py device_lab.py; do
        [[ -f $f && ! -L $f ]]
        install -m 0644 -- "$f" "$stage/$f"
    done
    chmod 0755 "$stage"
    systemd-run --quiet --wait --pipe --collect --service-type=exec \
        -p DynamicUser=yes -p PrivateTmp=yes -p PrivateDevices=yes \
        -p ProtectSystem=strict -p ProtectHome=yes -p NoNewPrivileges=yes \
        -p CPUQuota=100% -p MemoryMax=512M -p TasksMax=32 -p RuntimeMaxSec=180 \
        -p UMask=0077 -p RestrictSUIDSGID=yes -p LockPersonality=yes \
        --setenv=PATH=/usr/bin:/bin /bin/bash "$stage/ubuntu-demo.sh" --run
    exit 0
fi
python3 -I -B -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 'Use CPython 3.12 with venv')"
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
python3 -I -B -m venv "$temp/env"
PY="$temp/env/bin/python"
"$PY" -I -B -m pip --isolated install --disable-pip-version-check --no-cache-dir \
    --only-binary=:all: --require-hashes -r trial-linux.lock
"$PY" -I -B -m pip check
"$PY" -E -s -B volunteer.py demo --run
