# FZOR 0.5.0 RC1 — operator-reported acceptance

**Scope:** separate Ubuntu 24.04 container and a Windows 11 PC; historical RC3 five-node network unchanged. This is a sanitized summary of the operator's report supplied to the maintainer, not a new independent WAN or penetration test.

| Check | Reported outcome |
|---|---|
| Clean package hashes | 70/70 source; 52/52 Windows |
| Ubuntu unit tests | 107/107 |
| Variance reference | 13460581959/64000000 |
| Primes through 1,000,000 | 78498 |
| Monte Carlo reference | 101/32 |
| Cache repeat | All cached; no new contribution receipt |
| Worker quota | 80% of one logical CPU; 256 MiB |
| Recovery | Coordinator restored from checkpoint |
| Unauthorized address | No response |
| Paid API | Disabled; zero budget |
| Optional Neural Lab | 18,576 parameters; logits matched monolith per report; modified weights rejected; block0 replica recovered; 30.3 seconds, about 329 MiB |
| Windows 11 local lab | A real worker, primes through 10,000 = 1229, one verified commit; Job Object CPU/RAM limits reported; no remaining FZOR processes after manual stop |

NumPy was needed by the optional neural experiment and is now documented. Exact operator dependency versions and numerical logit error are not supplied in this summary. The Windows run returned exit 1 following manual termination after the verified result; this is not an unattended zero-exit acceptance. Investigate unexpected nonzero exits and confirm cleanup.

**Not tested:** native Windows 10, Windows-to-VPS WireGuard/WAN, second physical worker for RC1, sustained cross-host load, remote distributed neural inference, full dependency review or independent penetration test. The original source was unchanged by the operator; doc2 changes documentation/package metadata and CI syntax only. Public enrollment remains blocked. Conditional GO for preparing an experimental source pre-release, pending rights, repository checks, CI and owner approval. No measured speedup or cost reduction claimed.
