# OROS 0.4.0-rc3 — closed five-server field report

**Recorded:** 2026-12-15. **Project:** Open Reasoning Operating System (OROS). **Status:** experimental release candidate. **Wire contract:** `licore-public-int-v1`.

**Tested archive:** `OROS_0.4.0_RC3_ClosedPilot.zip`  
**SHA-256:** `c9e4e0a5b3667555049d3f7569c36c36f5fb4d43ff906d1ae2a6083c2c54db77`

## 1. Evidence and scope

This anonymized report transcribes the owner-supplied deployment agent's report about five Ubuntu 24.04 VPS. The present reporting session did not independently access the VPS. Raw paired timing samples, full host logs, exact WAN benchmark command lines and before/after counters were not provided; confidence intervals and all load conditions cannot be reconstructed. Results below marked as field observations are reported by the operator. A separate local archive retest on 2026-12-15 is recorded in section 6.

## 2. Topology and resource limits (reported)

Five trusted servers on an existing private WireGuard network; S1 is both coordinator and worker. S2–S5 are requesters/workers. The server identifiers are anonymized. No reserve or external node participated. One worker reaches the coordinator through another private-network node.

| Node | Logical CPUs (RC2 inventory) | RC3 worker CPU cap (actual cgroup `cpu.max`) |
|---|---:|---:|
| S1 | 8 | 80% of one logical CPU |
| S2 | 12 | 100% of one logical CPU |
| S3 | 4 | 40% of one logical CPU |
| S4 | 4 | 40% of one logical CPU |
| S5 | 4 | 40% of one logical CPU |
| Total | 32 | 2.8 logical CPUs |

These are worker limits, not measured processing capacity. The optional aggregate coordinator+worker cap was not enabled, so the coordinator was not subject to the worker cap. Paid APIs and public enrollment remained disabled.

## 3. Upgrade and operational acceptance (reported)

The original RC2 code passed checksum verification on all five nodes. With no active campaigns, the operator stopped pilot services, backed up state and performed the RC3 code-only upgrade. All 72 tests passed on each of the five hosts (five repetitions of the same suite, not 360 distinct tests). Existing keys, databases, certificates, WireGuard, firewall and unrelated services were retained. No state migration was required.

The coordinator reported `0.4.0-rc3`; `/health` succeeded from all five nodes. A reserve node outside the access list could not connect to the coordinator port. A signed checkpoint was copied to another node and its fingerprint matched. The coordinator restarted with the checkpoint and all five workers returned to service with their verified caps.

## 4. Numerical correctness and failure recovery (reported)

| Operation | Result |
|---|---|
| Population variance | Exact fraction `13460581959/64000000` |
| Prime count up to 1,000,000 | `78498` |
| Monte Carlo π estimate | `101/32` (= 3.15625; an estimate, not exact π) |
| Repeat variance after upgrade | 16/16 previously verified fragments served from cache |
| Automatic route | Local compute selected, matching the reference |

A live lease on S1 at generation 1 was observed before the worker was stopped. After expiry, the fragment was reassigned to S2 at generation 3. Exactly one commit was reported. The result `785138/1000000` matched the local reference and was not a cache hit. The operation type and elapsed recovery time for this particular WAN experiment were not specified. This demonstrates fencing and reassignment in the reported scenario, not general availability or exactly-once physical execution.

## 5. Performance (reported)

30 paired variance runs on S1. The operator reported a fresh cold computation and a fully cached warm computation for every pair, with matching results. The exact count, chunk size, seeds and background load of the new RC3 pairs were not separately stated; the prior RC2 workload of 16,000 points is not assumed to be the RC3 workload.

| Mode | p50 (ms) | p95 (ms) |
|---|---:|---:|
| Local | 10.2 | 13.4 |
| Cold network | 4760 | 5250 |
| Warm network | 49.8 | 69.4 |

Ratios of medians: cold/local = 466.67; warm/local = 4.88; cold/warm = 95.58. Ratios of p95: cold/local = 391.79; warm/local = 5.18. These are ratios of aggregates, not mean per-pair speedups. No network speedup was observed. The automatic router correctly left the operation local because the required cold p95 improvement of more than 20% was absent.

| Service | CPU seconds during comparative run |
|---|---:|
| S1 coordinator | 24.0 |
| S1 worker | 20.0 |
| S2 worker | 28.3 |
| S3 worker | 21.3 |
| S4 worker | 15.1 |
| S5 worker | 24.5 |
| Workers subtotal | 109.2 |
| Pilot services total | 133.2 |

S1 private interface: approximately 1.6 MB inbound and 2.7 MB outbound (4.3 MB combined). Counters cover the reported interval, not necessarily only one job's payload. CPU seconds are not energy, money or FLOPS. Local CLI, OS and unrelated process costs were not provided.

## 6. Separate local archive retest

On 2026-12-15, the original ZIP hash matched, all 45 SHA256SUMS entries passed (46 packaged files), and `python3 -B -m unittest discover -s tests -v` passed 72/72 tests in 9.223 s. A separate `python3 -B pilot_demo.py` test used five processes over localhost HTTPS: 32/32 fragments completed, 16/16 cache hits on the repeat, and a killed worker's fragment was recovered after 5.378 s at generation 3 with a 5-second test lease (production lease is 45 s). Two campaigns including setup and failure took 12.846 s. Numerical references matched. This was a local Linux container test, not Ubuntu systemd or WAN. The original source archive was not modified. A limited filename and known credential-format scan found no obvious secrets; it is not a comprehensive security review.

## 7. Verdict and limitations

**Source publication:** recommended as an experimental pre-release after the owner confirms publication rights, brand rights, credential rotation where necessary, secret/history review and green GitHub CI. Keep the tested archive unchanged; attach this report separately or commit it as documentation without changing the source tag.

**Closed five-server pilot:** functional acceptance reported by the operator. **Public volunteer enrollment: NO-GO.** No public anti-Sybil or production-grade DoS protection, independently audited RC3 security, high-availability coordinator, or complete telemetry retention/legal policy. One coordinator remains a single point of failure; privileged host administrators can read local secrets. Exact recomputation remains required. GPU compute, Telegram UI, unrestricted LLM task compilation, live provider billing and scientific novelty were not validated by this trial. No speed or energy advantage is claimed.

**Next experiment:** separately measure queue, claim, execution, transfer, verification and commit. Compare larger jobs and several chunk sizes at matched resource limits, respecting the existing contract and lease durations. Collect sanitized paired raw samples and CPU/network counters. Investigate batching, adaptive polling and mathematically justified verification methods; do not remove exact recomputation without validated equivalent safeguards. Retain the negative performance result as a baseline for future versions.
