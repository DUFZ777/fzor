# Changelog

## 0.8.0-preview.3 · English console and verified dependencies · 2 January 2027

- The local panel now consumes bounded form bytes on refused requests to avoid intermittent Windows connection resets. Refused data never reaches the worker controls.
- Fresh VMs wait up to two minutes for time synchronization before the first-node installer proceeds. Unknown clock states stop setup.
- English output by default, Russian via `--lang ru`. The JSON schema and the wire protocol are unchanged.
- Existing first nodes can switch consoles with checksum checks, a backup and a same-coordinator check.
- New Linux gateway and Windows client installs check exact wheel hashes. The trial and development gateway use cryptography 51.0.1.
- The operator view distinguishes a stopped 0.7 gateway from the local coordinator. No ports are opened.

## 0.8.0-preview.2 · Terminal console · 2 January 2027

- Add a standalone command for an installed coordinator, paired devices and temporary rounds. Check signed freshness, show a common network fingerprint and separate idle workers from unknown data.
- Support an explicit one-fragment check on the standard host. Verify its signed result and distinguish cache reuse. Only the local administrator can start, pause or restart the standard worker.
- Recover a lost result acknowledgment with a fresh request nonce and the same lease. Limit retries and preserve the original error during cleanup.
- Handle disconnects at the HTTP read deadline, wait for the first capacity report on new hosts and keep the verified tree clean when launching Python children.
- Exercise the console through two mTLS profiles. Extend hosted Linux and Windows checks. The core contract, admission policy and private operator data remain unchanged.

## 0.8.0-preview.1 · Ubuntu volunteer rounds · 26 December 2026

- Run an isolated, temporary round with a signed admission check, short sessions and a fixed set of public inputs. Self-service admission applies only to this preview.
- Let a volunteer select Python or an OpenCL device and restrict assignments to chosen operations. Check every fresh result with the CPU reference and verify each receipt.
- Add a signed aggregate trial view and a separate read-only status command for the installed pilot. Compute the rolling 60-second counts and units in one query with a consistent time boundary.
- Enforce one policy in the development gateway. Stop it after revocation or a failed restart. Keep the two-certificate fixture confined to local tests.
- Use `FZOR_Network_development.zip` for the development build. Earlier archives and identifiers are unchanged.

## 0.7.0-alpha.2 — optional private worker gateway
- Pair one trusted computer using a dedicated WireGuard profile, mutual TLS 1.3 and signed worker requests.
- Check routing conflicts before staging. Limit request sizes, bound responses and restrict access to worker routes.
- Provide separate checks for pre-approval state, recent VPN handshakes and confirmed work by both machines.
- Build the standalone ZIP from a fixed list of repository files. Test fixtures use synthetic routes.
- Preserve the 0.6.0-rc1 runtime and existing server data. Windows WAN acceptance remains pending.

## 0.6.0-rc1-fix1 — Ubuntu installer maintenance
- Create compute.db exclusively with mode 0600 before coordinator initialization. Check its mode and owner.
- Add an in-place permission repair for existing isolated RC1 hosts. Avoid a transient assertion traceback while awaiting the worker.
- No changes to the protocol, Windows binaries, service keys or enrollment.

## 0.6.0-rc1 — experimental multicore/control candidate
- Explicit bounded parallel child processes, coordinator-authorized slots, independent CPU and RAM ceilings.
- Signed aggregate RAM/slots, strict quarantine of concurrent leases, loopback-only browser control with saved consent.
- Isolated one-host lab and new persistent local-only VPS installer. Native systemd/Windows and WAN validation remain gates; no public network or unattended code update.

## 0.5.0-rc1-doc2 — CI configuration, documentation/package revision
- Publish DU-designated voluntary BTC receiving address and funding policy.
- Add sanitized operator acceptance summaries; clarify Windows 11 local vs remaining Windows 10/WAN tests.
- List NumPy for optional Neural Lab; clarify publication procedure and release names.
- Fix Windows CI YAML parsing (block scalar for pip install command).
- No runtime/protocol changes. Closed pilot only.

## 0.5.0-rc1 — experimental research
- Keep RC3/RC4 public numeric contract, state and keys; upgrade accepts an exact known installed baseline.
- Add bounded owner-approved local compute plans and signed fresh-address contribution receipts.
- Bound total HTTP read and TLS handshake duration; reject nonfinite JSON.
- Add optional isolated tiny transformer training/sharded execution experiment, signed Safetensors manifests and local replica failover.
- Founder: DU. Publish manifesto, economics, research and threat model; no token, public enrollment, WAN LLM or production claim.

## 0.4.0-rc4
- Participant-visible aggregate stats and experimental Windows source client with local laboratory.

## 0.4.0-rc3
- Adaptive local-first routing and verified CPU guards; five-VPS field report (operator-reported) retained.
