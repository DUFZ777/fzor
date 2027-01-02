# FZOR release notes

## 0.8.0-preview.3 · 2 January 2027

[GitHub release](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.3) · [Zenodo](https://doi.org/10.5281/zenodo.25896575) · [English](CONSOLE_EN.md) · [Русский](CONSOLE_RU.md) · [Test record](../TEST_RESULTS.txt)

The terminal now opens in English. Use `fzor --lang ru` for Russian. The signed network, authorization checks and machine-readable output keep their existing formats. A local status line explains when the private gateway is stopped.

An existing Ubuntu operator can update just the verified preview.2 command. The new installer locks check wheel hashes for fresh Ubuntu x86-64 and Windows x64 environments. Installing the command leaves existing virtual environments, the operating system, gateway, keys and database untouched. Apply OS patches separately. No public admission or automatic upgrade is enabled.

## Terminal console 0.8.0-preview.2 · 2 January 2027

[GitHub release](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.2) · [Zenodo · 10.5281/zenodo.25896029](https://doi.org/10.5281/zenodo.25896029) · [Russian setup](CONSOLE_RU.md) · [Tests](../TEST_RESULTS.txt)

Use the standalone console with a working core or paired agent. It checks signatures through the existing client, discards stale snapshots and displays a short coordinator fingerprint. Participants can compare online workers and verified work without a public website. Read access does not enroll a new worker. The operator can check a fresh numerical result or control the local worker. The preview client can recover a lost submission reply without earning a second receipt.

The console installs separately. The installed coordinator and gateway retain their versions. Transport and startup changes apply to the new source, not to an unchanged server. The first server installer remains for new hosts only.

## Ubuntu 0.8.0-preview.1 · 26 December 2026

[GitHub release](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.1) · [Zenodo · 10.5281/zenodo.25667575](https://doi.org/10.5281/zenodo.25667575) · [Russian operator guide](PREVIEW_08_RU.md) · [Test record](../TEST_RESULTS.txt)

Volunteers can join a temporary round with its URL and a shared public verification key. They choose an execution backend, allowed operations and a limit on the number of fragments. A coordinator checks each returned result against a CPU reference, issues signed receipts and reports aggregate activity. A short challenge tests compatibility. The device class is self-reported.

The [source archive](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.1/FZOR_0.8.0_preview1_Source.zip) and [SHA-256 file](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.1/FZOR_0.8.0_preview1_SHA256SUMS.txt) contain everything needed from this repository for the CPU demo. Python 3.12, venv and access to the pinned packages on PyPI are required. OpenCL is optional. Verify the archive before extraction. In the extracted `fzor` directory, run `python3 -I -B verify_release.py` followed by `bash ubuntu-demo.sh --run`.

Two local clients processed 116 fragments and returned 78,498 primes up to one million, an exact population variance of 13460581959/64000000 and a Monte Carlo estimate of 101/32. The OpenCL test used a CPU. Physical GPUs, public enrollment over the Internet and performance across separate hosts remain unverified. Keep the 0.6 core, 0.7 private gateway and all trial listeners isolated. This preview does not install or upgrade services.

## Network 0.7.0-alpha.2 · 21 December 2026

[GitHub release](https://github.com/DUFZ777/fzor/releases/tag/v0.7.0-alpha.2) · [Zenodo archive](https://doi.org/10.5281/zenodo.25501109) · [Ubuntu and Windows guide in Russian](../network/START_RU.md)

This optional gateway lets an operator invite one trusted Windows worker to an isolated Ubuntu host. A dedicated WireGuard tunnel carries mutually authenticated TLS 1.3 traffic. The operator checks the device fingerprint and approves the worker manually. The coordinator stays on loopback and continues to report `0.6.0-rc1`.

- **New installation.** Set up the [Fix1 core](SINGLE_SERVER_06_RU.md) first. Use the Network ZIP and its matching checksum for the gateway and Windows client.
- **Existing Alpha 2 installation.** Skip the installers. Follow section 3 of the pairing guide before enrolling a device.
- **Validation.** The [72 Linux checks](../network/README.md#test-without-installing-services) include two local clients with independent certificates and eight verified receipts for 78,498 primes up to one million. The operator reported a staged gateway with no VPN peers. A physical Windows-to-server test and an external firewall check remain pending.

## Core 0.6.0-rc1-fix1 · 16 December 2026

[GitHub release](https://github.com/DUFZ777/fzor/releases/tag/v0.6.0-rc1-fix1) · [Zenodo archive](https://doi.org/10.5281/zenodo.25275619)

The Ubuntu installer creates the coordinator database with mode `0600` and checks ownership. Existing isolated nodes can use `fix-db-mode.sh` to restrict database permissions without reinstalling. The compute protocol and Windows client are unchanged.

## Earlier releases

### FZOR 0.6.0 RC1 — experimental multicore/control preview

Founder: DU. Adds bounded multiprocessing (up to 16 explicitly consented and administrator-authorized slots per worker), independently enforced CPU/memory settings, loopback-only browser control, aggregate signed CPU/RAM/slot/work statistics, and a separate one-host lab plus a persistent loopback-only first-node installer. Exact result verification is unchanged. Existing closed-pilot numerical wire contract remains compatible; legacy coordinators permit only one lease and may not recognize modern telemetry. Local test runner cannot verify real systemd cgroups or native Windows Job Objects; see TEST_RESULTS.txt and docs/MULTICORE_RU.md for scope. No production, WAN speedup, open registration, GPU, cryptocurrency, distributed large LLM, unattended updates or fault-free service claims. Source-only research preview under Apache-2.0. Voluntary support: SUPPORT.md.

### FZOR 0.5.0 RC1 doc2 — experimental research pre-release

CI syntax and documentation/package revision; runtime 0.5.0-rc1 is unchanged.
Founder: DU. Free open-source personal memory and shared compute. This release adds signed first-exact-address contribution receipts (not credits or money), total HTTP read and handshake deadlines, strict finite JSON, owner-approved bounded local numerical plans, and an isolated CPU-only toy transformer research lab with signed Safetensors shards and replica fallback. The tiny model is trained locally on synthetic tokens and is not a language model of practical quality, a WAN neural network or distributed training. RC3/RC4 numerical wire contract and service paths remain unchanged; upgrade accepts exact known RC3 or RC4 Final installed code. Existing external checkpoints, keys and database preserved; additive schema. Current closed pilot remains limited to five trusted workers/requesters and private addresses. No public registration, live GPU, public RPC, token, blockchain, speedup or cost reduction claim. Windows 11 local smoke test passed per operator summary; Windows 10 and Windows-to-VPS WAN enrollment remain untested. Source client only, no signed EXE/MSI. See SECURITY.md, actual tests, manifesto, architecture and economics. Support: see [SUPPORT.md](../SUPPORT.md) for the maintainer-designated Bitcoin mainnet receiving address. Sponsors not yet enabled. Historical RC3 field report is operator-reported, not a current release WAN result.
