# Contributing to FZOR

Issues, reproducible benchmarks, documentation, tests and pull requests are welcome. Free source does not imply access to the private compute pilot or maintainer servers.

- Open an issue describing the problem, environment, assumptions and expected result. Never submit logs with keys, private network addresses, credentials or personal data. For suspected vulnerabilities use a private report to the maintainer, not a public exploit or secret.
- Fork the repository, create a feature branch, keep changes focused and include regression tests. Explain numerical contracts, security boundaries, benchmark methodology, and compatibility/migration consequences. Separate measured results from hypotheses.
- Run `python -B -m unittest discover -s tests -v` on Linux and `python -B pilot_demo.py` with OpenSSL; run the documented Windows portable suite and native acceptance when touching Windows. No live paid API keys or production access in CI.
- Submit a pull request. By submitting a contribution, confirm that you have rights to submit it under Apache-2.0. Maintainer approval and passing checks are required before merge. No automatic deployment from pull requests. Protect the main branch, use least-privilege CI, and review dependencies and license changes. Releases and membership changes are explicit maintainer decisions.
- Do not introduce arbitrary remote execution, hidden workloads, unverified token/reward claims, or weakening of resource/security limits. Use synthetic data for tests.

Founding maintainer **DU**. See the [Network build and test guide](network/README.md) and [release checklist](docs/GITHUB_RU.md).
