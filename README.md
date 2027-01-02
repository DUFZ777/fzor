# FZOR — Open Reasoning

**Individual Memory. Collective Power.**

FZOR tests whether volunteers can pool spare computing time to make research less expensive while keeping personal memory and keys on their own machines.

Try a concrete example. A requester asks how many primes are at most one million. The coordinator splits the range into fragments. Workers request fragments within limits set by their owners. A worker that goes offline can be replaced when its lease expires. The coordinator recomputes each fresh result, caches verified work and returns **78,498**. A repeat can reuse the cache. Full verification costs CPU time, so sharing does not guarantee savings.

## See your network from a terminal

**[Console 0.8.0-preview.3](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.3)** · [English guide](docs/CONSOLE_EN.md) · [Инструкция на русском](docs/CONSOLE_RU.md) · [Standalone command](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.3/fzor.py) · [Test record](TEST_RESULTS.txt)

After [installing the command](docs/CONSOLE_EN.md), run **`fzor`** on an enrolled Ubuntu machine or **`sudo fzor`** on the standard first server. Use `fzor status` for one snapshot and `fzor status --json` for monitoring. No domain, dashboard service or additional port is required. English is the default in all system locales. Use `fzor --lang ru` for Russian. [Upgrade an existing console](docs/CONSOLE_EN.md#existing-ubuntu-server).

The first line identifies the coordinator by a short fingerprint. Compare it with a peer to check which network you are watching. A fresh signed reply reports online and busy worker identities, queue length and verified work. The core also reports CPU and memory limits when available. A missing reply displays an unknown state. The coordinator can run a worker on the same machine and is never added as an extra worker.

**Help build FZOR.** We need reproducible two-machine tests, Windows 10/11 reports and measurements on physical OpenCL devices. [Pick a task](CONTRIBUTING.md) or [open an issue](https://github.com/DUFZ777/fzor/issues/new/choose). Keep infrastructure and personal details private.

## Try a volunteer round on Ubuntu

**[Ubuntu 0.8.0-preview.3](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.3)** · [Zenodo · 10.5281/zenodo.25896575](https://doi.org/10.5281/zenodo.25896575) · [Инструкция для Ubuntu](docs/PREVIEW_08_RU.md) · [Check an installed server](docs/PREVIEW_08_RU.md#действующий-сервер) · [Download ZIP](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.3/FZOR_0.8.0_preview3_Source.zip) · [SHA-256](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.3/FZOR_0.8.0_preview3_SHA256SUMS.txt)

On Ubuntu 24.04 x86-64 with Python 3.12 and `python3-venv`, save the two release files in an empty directory. Run `sha256sum -c FZOR_0.8.0_preview3_SHA256SUMS.txt` there, then extract `FZOR_0.8.0_preview3_Source.zip` and enter `fzor/` as an ordinary user. The test fetches hash-pinned dependencies, uses a temporary directory, and runs two clients against an isolated loopback coordinator.

```bash
python3 -I -B verify_release.py
bash ubuntu-demo.sh --run
```

Look for **116 verified fragments, 58 receipts per client and zero sessions after exit**. The two clients take turns on one host. This tests correctness. It does not measure a speedup.

To host a temporary round, follow the [operator and volunteer guide](docs/PREVIEW_08_RU.md#участие). Participants use a shared **public** round key, choose their operations and cap the number of fragments. Up to five simultaneous sessions can self-register for the built-in tasks. The server starts only on loopback. A remote test requires a separately reviewed HTTPS endpoint. There is no permanent public server address in this repository.

The preview supports Python and optional OpenCL on explicitly selected devices. OpenCL was exercised on CPU. Physical GPUs and other accelerators still need validation. Statistics count sessions and verified work. Declared device classes do not prove ownership, available speed or the number of people.

## Existing private pilot

**Network 0.7.0-alpha.2** · [GitHub release](https://github.com/DUFZ777/fzor/releases/tag/v0.7.0-alpha.2) · [Zenodo DOI 10.5281/zenodo.25501109](https://doi.org/10.5281/zenodo.25501109) · [Как устроена сеть и как участвовать с Ubuntu](docs/UBUNTU_RU.md) · [Миссия проекта](docs/MISSION_RU.md)

**[Volunteer for an Ubuntu test · Подать заявку](https://github.com/DUFZ777/fzor/issues/new?template=ubuntu-pilot.yml)** · [View public requests](https://github.com/DUFZ777/fzor/issues?q=is%3Aissue%20is%3Aopen%20in%3Atitle%20%22Ubuntu%20pilot%22)

Anyone can run a local experiment or submit a public expression of interest. Your GitHub name and answers are visible. Keep server details, keys and contact information out of issues. Each self-hosted coordinator runs its own network. Installing FZOR does not connect you to the founder's node.

The Alpha 2 gateway accepts **one external worker** over a dedicated WireGuard tunnel after manual device approval. The private pilot has no join code or automatic admission. External workers contribute CPU time and can read aggregate statistics and their receipts. They cannot submit tasks through the gateway. Physical two-host acceptance and external firewall validation are pending.

## Start here

| Your goal | What to use |
| --- | --- |
| Try a calculation on one machine | Run the [local example](#local-example) below. No account, VPN or API key is required. |
| Check an existing Ubuntu server or volunteer a second Ubuntu host | Use the [Ubuntu guide](docs/UBUNTU_RU.md). Check the existing services first. The additional Linux worker procedure is experimental. |
| Try a different processor | Run the [local device lab](docs/UBUNTU_RU.md#opencl) with an explicitly chosen OpenCL device. The 0.7 gateway uses CPU only. |
| Set up a new Ubuntu 24.04 host | Install the [0.6.0-rc1-fix1 core](https://github.com/DUFZ777/fzor/releases/tag/v0.6.0-rc1-fix1) using the [server guide](docs/SINGLE_SERVER_06_RU.md). The coordinator listens on loopback and reports `0.6.0-rc1`. |
| Connect a trusted Windows 10 or 11 x64 PC | Download the [Network ZIP](https://github.com/DUFZ777/fzor/releases/download/v0.7.0-alpha.2/FZOR_0.7.0_alpha2_Network.zip) and its [SHA-256 file](https://github.com/DUFZ777/fzor/releases/download/v0.7.0-alpha.2/FZOR_0.7.0_alpha2_Network_SHA256SUMS.txt). Follow the [pairing guide](network/START_RU.md). The ZIP contains the gateway and PowerShell client. |
| Check an existing Alpha 2 gateway before pairing | Start at section 3 of the [pairing guide](network/START_RU.md). Keep your existing keys and skip installation. |
| Reproduce the private 0.7 release | Use the [tagged source](https://github.com/DUFZ777/fzor/tree/v0.7.0-alpha.2) and the [build and test instructions](network/README.md). The main branch builds a separately named development ZIP. The standalone 0.7 gateway requires a build step. The 0.8 demo runs directly from its extracted source. |

**Existing RC1 operators** should keep their current node. Do not rerun `first-node.sh`. See the [Fix1 database permissions check](docs/SINGLE_SERVER_06_RU.md#fix1) for the standard isolated installation.

## Local example

Extract the [source archive for this tag](https://github.com/DUFZ777/fzor/archive/refs/tags/v0.7.0-alpha.2.zip) into a clean directory. On Ubuntu, use Python 3.12 with `python3-cryptography`. From the directory containing `verify_release.py` run these commands as a regular user.

```bash
python3 -B verify_release.py
python3 -B local_compute.py prime-count-v1 '{"limit":1000000,"chunk":100000}'
```

The result should contain `"prime_count": 78498`. The integrity check rejects unlisted files, including `.git` and `__pycache__`. Use an extracted archive for that check. The `-B` flag prevents Python from adding bytecode files.

For the core tests and the five-process demo, extract the [0.8 preview](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.3/FZOR_0.8.0_preview3_Source.zip) into a separate clean directory. It includes a fix for a timing issue in the demo's recovery check. The Alpha 2 tag predates this fix. Install OpenSSL and run the following commands in the new directory. The [Network suite](network/README.md#test-without-installing-services) runs separately.

```bash
python3 -B verify_release.py
python3 -B -m unittest discover -s tests -v
python3 -B test_db_mode.py
python3 -B pilot_demo.py
```

## What the pilot measures

- **Work.** The coordinator stores the queue in SQLite, reassigns expired leases and caches verified results. An operator reported 10 verified fragments on one Ubuntu host with six slots. Two local test clients using distinct certificates received eight verified receipts for the prime count above. Neither test establishes a speed or cost advantage.
- **Resources.** A worker's owner sets CPU and memory limits. The core permits 1–16 concurrent slots per worker, subject to operator approval and local limits. Start the remote Alpha 2 pilot with one slot. See [resource controls](docs/MULTICORE_RU.md).
- **Participation.** The [signed network view](docs/NETWORK_RU.md) counts worker identities, active slots, reported limits and verified work. One worker can have several slots. These figures cannot tell you how many distinct people are participating or how fast the network is.
- **Research.** The [neural lab](docs/NEURAL_LAB_RU.md) tests small signed model shards and replicas locally. The 0.6/0.7 network runs on CPU only. The optional [device lab](device_lab.py) tests the same integer operations on a local OpenCL device alongside Python. It does not advertise GPU capacity to a coordinator. FZOR does not serve a distributed LLM or execute arbitrary client code.

For technical context, see the [release notes](docs/RELEASE_NOTES_EN.md), [current data flow](docs/UBUNTU_RU.md), [0.5 architecture](docs/ARCHITECTURE_05_RU.md) and [historical five-host results](docs/FIELD_REPORT_RC3_EN.md).

## Safety and scope

The Alpha 2 gateway uses a dedicated WireGuard tunnel and mutual TLS 1.3. Keep the coordinator and control panel on loopback. Never route preview traffic to the private pilot. Never publish keys, private inputs, raw host logs or the dashboard URL. Only use public numerical inputs. Review the [security policy](SECURITY.md) before connecting a computer.

The core is limited to five active workers and five active requester credentials. A single trusted coordinator verifies fresh results. The private pilot has no public enrollment, automatic software deployment or high-availability guarantee. See the [Windows CI results](https://github.com/DUFZ777/fzor/actions) for the tested runner. Physical Windows 10 and 11 devices need separate acceptance.

## Cite FZOR

**Ubuntu trial**

DU (2027). *FZOR — Open Reasoning: Verifiable Volunteer Computing for Bounded Numerical Tasks* (Version 0.8.0-preview.3) [Computer software]. Zenodo. [10.5281/zenodo.25896575](https://doi.org/10.5281/zenodo.25896575)

**Private gateway**

DU (2026). *FZOR — Open Reasoning: Verifiable Volunteer Computing for Bounded Numerical Tasks* (Version 0.7.0-alpha.2) [Computer software]. Zenodo. [10.5281/zenodo.25501109](https://doi.org/10.5281/zenodo.25501109)

For reproducible research, cite the exact version you used. If your experiment also used the [Fix1 core](https://doi.org/10.5281/zenodo.25275619), cite it separately. The [project DOI](https://doi.org/10.5281/zenodo.25275359) covers all versions. See [CITATION.cff](CITATION.cff) and the [release checklist in Russian](docs/GITHUB_RU.md).

## Why FZOR exists

Founded by **DU**, FZOR explores whether shared computing can lower the cost of useful work and AI research. Participants decide what they contribute. The project was previously called LiCore RS and OROS. Read the [manifesto](MANIFESTO.md) and the [roadmap](docs/ROADMAP.md).

The source is free under [Apache 2.0](LICENSE). We welcome [contributions](CONTRIBUTING.md), reproducible benchmarks and [voluntary support](SUPPORT.md#bitcoin-btc). Donations help fund infrastructure, testing and independent review. No mining, token issuance, payouts or financial returns are offered. See the [funding policy](docs/FUNDING.md) and [research economics](docs/ECONOMICS_RU.md).

---

**P.S. from DU**

When humanity gazed into the abyss, the abyss gazed back.

That is no reason to turn away from the unknown. It is a reason to understand it, to take responsibility for what we create, and to keep advancing. We will develop technology and expand the possibilities of human and collective intelligence.

Forward. Forward. Forward.

— DU
