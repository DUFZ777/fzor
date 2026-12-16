$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Run windows-install.ps1 first' }
$state = Join-Path $env:LOCALAPPDATA ('FZOR-LocalLab-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $state | Out-Null
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls $state /inheritance:r /grant:r "*${sid}:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'ACL setup failed' }
try {
    if ((Read-Host 'Start one LOCAL test worker, up to 10% CPU and one logical CPU? Type yes') -ne 'yes') { Write-Host 'Cancelled; no worker started'; return }
    & $py -B local_pc.py --data $state --percent 10 --consent
    if ($LASTEXITCODE -ne 0) { throw 'Local test failed; do not bypass resource limits' }
} finally {
    # Only delete this newly created lab directory, never FZOR-Pilot or any other state.
    if (Test-Path $state) { Remove-Item -LiteralPath $state -Recurse -Force }
}
