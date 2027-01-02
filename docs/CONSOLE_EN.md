# FZOR terminal console

Run `fzor` on an enrolled participant, or `sudo fzor` on the first Ubuntu node. The display refreshes every five seconds. Ctrl+C exits the monitor and leaves the worker running. Use `fzor status` for one read. English is the default, even on a Russian OS. Use `--lang ru` for a single command in Russian. [Русская инструкция](CONSOLE_RU.md).

## Existing Ubuntu server

Close any running monitor. If you have preview.2, download the source archive and checksum from the [preview.3 release](https://github.com/DUFZ777/fzor/releases/tag/v0.8.0-preview.3). Run the following in their directory on the standard first node as root. The updater accepts only a known console, checks fresh signed snapshots from the same coordinator, keeps a backup under `/root` and restores the previous console if the final check fails.

```bash
(
  set -euo pipefail
  sha256sum -c FZOR_0.8.0_preview3_SHA256SUMS.txt
  d=$(mktemp -d)
  unzip -q FZOR_0.8.0_preview3_Source.zip -d "$d"
  cd "$d/fzor"
  python3 -I -B verify_release.py
  bash update-console.sh --apply
)
```

Only `/usr/local/bin/fzor` changes on the installed node. No service is restarted. The gateway, WireGuard, dependencies and key material stay in place. Relaunch the command to see the new version. The operator can verify one small public job on an idle network with `sudo fzor check --yes`. This writes a work record. A cache hit is reported separately. Use `sudo fzor pause --yes`, `sudo fzor start --yes` or `sudo fzor restart --yes` to control the local worker. Wait for in-flight work to finish before pausing or restarting.

## First console installation

Download [fzor.py](https://github.com/DUFZ777/fzor/releases/download/v0.8.0-preview.3/fzor.py) outside your verified installation. Verify the file before running it.

```bash
echo '791f5f16aadb6333eb114d842227e38a03c52ed8d72e41af0c2a9247d86a6526  fzor.py' | sha256sum -c -
```

Stop on a mismatch. As root on an existing standard Ubuntu server, install to a fresh path with the following commands.

```bash
(
  set -euo pipefail
  test -f /opt/fzor-06/network_view.py
  test -f /var/lib/fzor06-requester/node.json
  test ! -e /usr/local/bin/fzor
  test ! -L /usr/local/bin/fzor
  install -m 755 -o root -g root fzor.py /usr/local/bin/fzor
  /usr/local/bin/fzor status
)
```

For a paired Ubuntu participant with the standard `~/fzor-participant` directory, install as that user instead.

```bash
(
  set -euo pipefail
  test -f "$HOME/fzor-participant/device/node.json"
  mkdir -p "$HOME/.local/bin"
  test ! -e "$HOME/.local/bin/fzor"
  test ! -L "$HOME/.local/bin/fzor"
  install -m 755 fzor.py "$HOME/.local/bin/fzor"
  "$HOME/.local/bin/fzor" status
)
```

Use the full path if your terminal has not added that directory to PATH. For an existing paired Windows installation, run the following in PowerShell in the folder containing the downloaded console. Select the trusted, extracted network directory containing the client transport. No administrator privileges are required.

```powershell
if ((Get-FileHash .\fzor.py -Algorithm SHA256).Hash -ne '791f5f16aadb6333eb114d842227e38a03c52ed8d72e41af0c2a9247d86a6526') { throw 'Checksum mismatch' }
$network = Read-Host 'Full path of the network directory'
$python = Join-Path $env:LOCALAPPDATA 'FZOR-Gate07\venv\Scripts\python.exe'
& $python -I -B .\fzor.py --app (Join-Path $network 'app')
```

With the preview.3 development network bundle you can also run `.\windows.ps1 console` or `.\windows.ps1 console -Lang ru`. Use `fzor panel` only on a paired personal worker. The separate local resource panel uses English.

## Read the numbers

- The fingerprint identifies the coordinator. Compare the full `network` in `fzor status --json` over a trusted channel. That output is independent of the display language.
- Online counts worker keys active in the preceding 35 seconds. Multiple keys can share one physical machine. The coordinator does not count as another worker.
- Slots and CPU or RAM figures describe reported limits. They do not measure throughput. Missing or expired telemetry is shown as unknown. A failed signature or stale response clears the visible counts.
- A stopped 0.7 gateway is compatible with a healthy local coordinator. The display alone cannot confirm reachability from a second computer. Keep the coordinator on loopback. A remote worker needs its own approved profile, private network path and client certificate.
- To monitor a separate temporary round, run `python3 -I -B fzor.py --url "$URL" --pin="$PIN"` as an ordinary user in the trusted trial environment. The trial has its own coordinator and expires. Its totals are independent of the permanent network.
