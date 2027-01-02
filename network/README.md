# FZOR Network · private gateway

The published version is **0.7.0-alpha.2**. The main branch has additional checks and builds **FZOR_Network_development.zip**. Use the original tag for byte-for-byte reproduction. The [0.8 preview](https://github.com/DUFZ777/fzor/blob/main/docs/PREVIEW_08_RU.md) is a separate experiment outside the gateway bundle.

An optional gateway for one trusted Windows worker and an existing [FZOR 0.6.0-rc1 Fix1 server](https://github.com/DUFZ777/fzor/releases/tag/v0.6.0-rc1-fix1). The coordinator continues to report 0.6.0-rc1. Founding maintainer **DU**. Apache-2.0.

[Пошаговое руководство для Ubuntu и Windows](START_RU.md) · [Download the standalone Network ZIP](https://github.com/DUFZ777/fzor/releases/tag/v0.7.0-alpha.2)

## What the pilot does

Participants choose local CPU and memory ceilings. A dedicated WireGuard link carries mutually authenticated TLS 1.3 traffic between the remote worker and a private gateway. The gateway checks the client certificate, the worker signature, the path and the request size. Seven worker operations can reach the loopback coordinator. It issues leases, verifies results by recomputation and signs receipts. Anyone can inspect the code. Joining this pilot requires operator approval.

Use only supported public numerical inputs. There is no public enrollment, GPU execution, distributed LLM, token issuance or payout service. Reported capacity represents limits selected by workers. It cannot establish throughput or count unique people.

## Choose a starting point

- **Installed Alpha 2** — skip setup. Run the pre-approval checks in the Russian guide. No change to the installed gateway or coordinator is required. The published package uses synthetic routing fixtures, includes separate operator tools and omits unrelated historical files. Its checksum differs from the internal test build.
- **New operator** — first validate the isolated Fix1 core on a dedicated host. Follow the Ubuntu steps in the guide. The setup changes a dedicated network interface and firewall table. It leaves the gateway stopped. Avoid public port forwarding. A restart loses temporary network state. Review the guard before restoring connectivity.
- **Contributor** — the Git tree contains shared core modules at its root. The optional gateway sources and mTLS transport live in the network directory. Build the standalone ZIP before running the commands below. The release asset is ready to extract. The two automatic GitHub source archives are repository snapshots.

## Reproduce the release

Use the [Alpha 2 tag archive](https://github.com/DUFZ777/fzor/archive/refs/tags/v0.7.0-alpha.2.zip) for the released ZIP. When working from **main**, replace the unzip filename below with `FZOR_Network_development.zip`. The development build restricts the gateway to one external policy, refuses an empty policy at startup and stops the gateway on revocation. Removing the VPN peer is still a separate step.

From a clean source archive, use Python 3.12 and a fresh output directory outside the checkout. The builder reads a fixed file list and writes a deterministic ZIP without installed dependencies, local configurations or secrets. The root manifest check expects an extracted source archive without Git metadata.

```bash
python3 -I -B verify_release.py
OUT=$(mktemp -d)
python3 -I -B network/build_network.py "$OUT"
unzip -q "$OUT/FZOR_0.7.0_alpha2_Network.zip" -d "$OUT"
cd "$OUT/network"
```

## Test without installing services

In the extracted network directory on Linux run the following as a regular user. The tests use loopback TCP 18793. Stop on any nonzero exit. The development bundle pins package versions and wheel hashes for CPython 3.12 on Ubuntu x86-64 and standard CPython 3.14 on Windows x64. The archived Alpha 2 lock only pins versions. Existing environments do not change automatically.

```bash
(
set -eu
export PYTHONDONTWRITEBYTECODE=1
python3 -I -B verify_bundle.py
V=$(mktemp -d)
python3 -m venv "$V/lab"
PY="$V/lab/bin/python"
"$PY" -m pip --isolated install --only-binary=:all: --require-hashes -r requirements-linux.lock
"$PY" -m pip check
"$PY" -I -B verify_environment.py
"$PY" -B check_admin.py
"$PY" -B check_network.py
"$PY" -B check_vpn_plan.py
"$PY" -B check_operator.py
(cd app && "$PY" -B verify_release.py && "$PY" -B -m unittest discover -s tests)
python3 -I -B verify_bundle.py
)
```

The Alpha 2 suite contains 44 application checks, 16 network checks, three administration checks with simulated service management, five VPN plan checks and four operator checks. The development build adds one network check and two administration checks for a total of 75. Its two-certificate test also runs the terminal console on each profile. The development bundle includes app/fzor.py and supports the Windows console action. See the [console instructions](../docs/CONSOLE_RU.md). A local integration case uses two certificates and checks eight receipts for 78,498 primes through one million. The operator reported successful service installation on Ubuntu 24.04 with the gateway stopped and zero VPN peers. No Windows-to-server computation or Internet perimeter test has been confirmed for this version.
