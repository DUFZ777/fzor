# FZOR — Open Reasoning

**Network 0.7.0-alpha.2** · [Download the pilot](https://github.com/DUFZ777/fzor/releases/tag/v0.7.0-alpha.2) · [Source and validation](network/README.md) · [Инструкция для Ubuntu и Windows](network/START_RU.md).

One trusted Windows PC can be authorized through a dedicated WireGuard tunnel and a mutually authenticated TLS gateway. The coordinator stays on loopback. The operator reported successful staging on Ubuntu with the gateway stopped and no remote peer. A real Windows-to-server run remains pending. The source is public and the pilot is invite-only.

For an existing Alpha 2 installation, start with the pre-approval check. For a new host use the [Fix1 core](https://github.com/DUFZ777/fzor/releases/tag/v0.6.0-rc1-fix1) first. The gateway is an optional add-on with its own ZIP.

**0.6.0-rc1-fix1** · Linux installer maintenance release. Runtime and Windows client remain 0.6.0-rc1. [Original RC1 research archive on Zenodo](https://doi.org/10.5281/zenodo.25275360).

One operator-reported Ubuntu host completed 10 verified fragments with six slots. Windows 0.6 and multi-host acceptance remain pending. The compute pilot is closed.

**Existing RC1 nodes:** Do not rerun first-node.sh. Check the owner and mode of /var/lib/fzor06-coordinator/compute.db. Run the included fix-db-mode.sh as root for the standard isolated installation. It only restricts permissions on the existing coordinator database and present SQLite sidecars. No restart or database migration. For fresh installs use the attached Source ZIP and its matching checksum file. Replace RC1 with RC1_fix1 in the archive names in the original installation guide.

**Open Reasoning · Individual Memory. Collective Power.**

FZOR is an experimental open-source personal-memory and shared-compute platform. Each owner keeps private memory and provider credentials locally. Explicitly public, bounded numerical work can be split into independently verified fragments on a small network of trusted nodes. The project was previously named LiCore RS / OROS. FZOR is a brand name, not a new operating-system kernel or a proven new reasoning algorithm.

[Русский: цели проекта](docs/MISSION_RU.md)

## Why FZOR exists

Founded by **DU**. Read the [manifesto](MANIFESTO.md). Our mission is to make useful computation and AI-assisted research accessible and cheaper where measurement supports it, through free software, voluntary compute sharing, individual memory, and verifiable reuse. No hidden mining, no compulsory resource donation. Lower total cost is a research objective, not a demonstrated result. Electricity and infrastructure are not free.

We welcome contributors, researchers and testers: see [CONTRIBUTING.md](CONTRIBUTING.md). The source is intended for public reviewed pull requests; the compute network itself is still a private pilot. [Roadmap](docs/ROADMAP.md) covers future contribution accounting and a possible blockchain/token research layer — **no token or cryptocurrency is currently issued, promised or sold**. [Support and funding](SUPPORT.md) explains how voluntary donations may support development; the maintainer-designated [Bitcoin mainnet address](SUPPORT.md#bitcoin-btc) is available for voluntary donations.

## What's available
- **0.6 candidate**: opt-in 1–16 concurrent independent compute slots per worker identity, with separate server authorization, Linux cgroup CPU/RAM verification, Windows Job Object limits, local browser resource control, and signed aggregate CPU/RAM/slot/work statistics. One node is one worker credential, regardless of parallelism. Broader Linux and Windows validation remains required.
- [First isolated permanent Ubuntu server](docs/SINGLE_SERVER_06_RU.md) and [multicore control](docs/MULTICORE_RU.md). The first-server installer binds only to loopback, creates separate accounts, and enables only new services after exact acceptance. Never run on an old pilot directory.
- Ubuntu 24.04 coordinator and workers; durable SQLite queue, signed leases, fencing, exact verification, cache and local-first adaptive routing.
- Authenticated aggregate network statistics for each enrolled requester or worker. Local browser dashboard (loopback only) and JSON CLI. Capacity is a worker-reported CPU quota, not an independently measured benchmark or FLOPS. Accounts are credentials, not unique humans.
- Experimental Windows 10/11 x64 worker and personal CLI. Windows 11 local execution and Job Object limits passed a reported 0.5 operator smoke test; the 0.6 multicore Job Object is not yet natively verified; Windows 10 and mixed-OS WAN acceptance are not yet tested. Full native resource and failure validation remains a gate. No autostart, no public enrollment, no GPU compute.
- Existing RC3 keys, signed grants, cache addresses, service names, config paths and `licore-public-int-v1` wire contract remain compatible. 0.5 adds telemetry/contribution tables and event indexes on startup. RC3 workers can still execute; their capacity is unknown until updated. Existing RC3/RC4 benchmark routing profiles must be recalibrated for 0.5.

- New 0.5 modules: owner-approved typed local compute plans, signed contribution receipts for fresh exact cache addresses, bounded request-read deadlines, and an isolated toy transformer lab with signed Safetensors shards and replica fallback. See [architecture](docs/ARCHITECTURE_05_RU.md), [manifesto](MANIFESTO.md) and [economics](docs/ECONOMICS_RU.md). The neural lab is not a WAN LLM and never runs in coordinator/worker services.

## Quick checks (Ubuntu)
```
python3 -B verify_release.py
python3 -B -m unittest discover -s tests -v
python3 -B pilot_demo.py
python3 local_compute.py prime-count-v1 '{"limit":1000000,"chunk":100000}'
```
Requires Python 3.12+ and `cryptography` from Ubuntu; OpenSSL for HTTPS demo. Local demo uses five separate processes on one machine; the older RC3 five-VPS results are operator-reported, see `docs/FIELD_REPORT_RC3_EN.md`. No measured speedup yet. See the [0.5 RC1 operator acceptance summary](docs/FIELD_REPORT_05_EN.md) for what was and was not tested.

## Use
- New 0.6 isolated single server: `docs/SINGLE_SERVER_06_RU.md`.
- Legacy Ubuntu closed-pilot procedures: `docs/PILOT_RU.md` (0.5).
- Existing RC3/RC4/0.5 pilot: historical `docs/UPGRADE_05_RU.md`; 0.6 upgrade requires a separate maintenance window, reviewed backup and matching baseline. Do not mix with new first-node installer.
- First local Windows PC and optional separate VPS: `docs/FIRST_PC_RU.md`.
- Windows: `docs/WINDOWS_RU.md` (source distribution, not signed EXE/MSI).
- Network view and interpretation: `docs/NETWORK_RU.md`.
- Publication: `docs/GITHUB_RU.md`, `SECURITY.md`.

After a compatible coordinator update and trusted enrollment, on a machine with a requester configuration:
```
python3 network_view.py --config /path/to/requester.json
python3 network_view.py --config /path/to/requester.json --browser
```
On a headless server use JSON, or use the loopback dashboard on your own Windows PC. Credentials never enter the browser. Only use your own SSH loopback forwarding if necessary; never forward publicly or share its secret URL.

## Limits
Closed pilot only: five active requester credentials, five active workers, up to five trusted private IPv4 addresses. No public registration, Internet-facing coordinator, third-party API pooling, GPU jobs, arbitrary model-generated code, HA, or open P2P. The single coordinator fully recomputes cold fragments. No claim of faster computation, scientific novelty or production security. Source publication does not open the network. The optional aggregate Linux CPU cap is separate from the worker cap. Windows isolation is weaker (same OS account if used that way); do not store live API keys on a shared test PC. See SECURITY.md.

Apache-2.0. Confirm contributor/author rights and naming before public release. See [SUPPORT.md](SUPPORT.md) for voluntary support. Donations do not confer an entitlement to future rewards.

---

**P.S. from DU**

When humanity gazed into the abyss, the abyss gazed back.

That is no reason to turn away from the unknown. It is a reason to understand it, to take responsibility for what we create, and to keep advancing. We will develop technology and expand the possibilities of human and collective intelligence.

Forward. Forward. Forward.

— DU
