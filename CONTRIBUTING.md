# Contributing to FZOR

## Help test the network console

Choose one small experiment and report what you measured. You can run all three without access to the founder’s server.

1. **Two physical Ubuntu hosts.** In your own isolated pilot, compare both consoles, pause one worker while idle and measure time to disappearance and recovery. Confirm a fresh contribution on each computer. Share counts, elapsed times and versions only.
2. **Windows 10 and 11.** On a machine you control, check standard-user startup, the resource panel, process cleanup and reconnect after a brief outage. Include the Windows build, Python version and the outcome. Keep device names, network fingerprints and logs private.
3. **Accelerators.** Compare an explicitly selected physical OpenCL device with the CPU reference on all three supported operations. Report correctness before throughput, peak memory and energy per verified unit. Never route untested kernels to a live pilot.

[Open an issue](https://github.com/DUFZ777/fzor/issues/new/choose) or make a focused pull request with a failing regression test and its fix. New adapters must preserve opt-in limits and signature checks. For the console run `python -B -m unittest discover -s tests -p test_console.py -v` with the trial dependencies installed. See the [operator guide](docs/CONSOLE_RU.md).

## Contribution process

Issues, reproducible benchmarks, documentation, tests and pull requests are welcome. Free source does not imply access to the private compute pilot or maintainer servers.

- Open an issue describing the problem, environment, assumptions and expected result. Never submit logs with keys, private network addresses, credentials or personal data. For suspected vulnerabilities use a private report to the maintainer, not a public exploit or secret.
- Fork the repository, create a feature branch, keep changes focused and include regression tests. Explain numerical contracts, security boundaries, benchmark methodology, and compatibility/migration consequences. Separate measured results from hypotheses.
- Run `python -B -m unittest discover -s tests -v` on Linux and `python -B pilot_demo.py` with OpenSSL; run the documented Windows portable suite and native acceptance when touching Windows. No live paid API keys or production access in CI.
- Submit a pull request. By submitting a contribution, confirm that you have rights to submit it under Apache-2.0. Maintainer approval and passing checks are required before merge. No automatic deployment from pull requests. Protect the main branch, use least-privilege CI, and review dependencies and license changes. Releases and membership changes are explicit maintainer decisions.
- Do not introduce arbitrary remote execution, hidden workloads, unverified token/reward claims, or weakening of resource/security limits. Use synthetic data for tests.

Founding maintainer **DU**. See the [Network build and test guide](network/README.md) and [release checklist](docs/GITHUB_RU.md).
