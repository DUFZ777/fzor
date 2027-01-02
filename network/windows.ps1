param([ValidateSet("install","join","panel","status","receipts","console")][string]$Action="status", [ValidateSet("en","ru")][string]$Lang="en")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$base=Join-Path $env:LOCALAPPDATA 'FZOR-Gate07'
$state=Join-Path $base 'device'
$py=Join-Path $base 'venv\Scripts\python.exe'
$config=Join-Path $state 'node.json'
if ($Action -eq 'install'){
 if(Test-Path $base){throw 'Existing installation, no overwrite'}
 & py -3.14 -B .\app\verify_release.py
 if($LASTEXITCODE){throw 'App integrity check failed'}
 New-Item -ItemType Directory -Path $base | Out-Null
 $sid=[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
 & icacls $base /inheritance:r /grant:r "*${sid}:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F"
 if($LASTEXITCODE){throw 'ACL setup failed'}
 & py -3.14 -m venv (Join-Path $base 'venv')
 if($LASTEXITCODE){throw 'venv failed'}
 & $py -I -B -m pip --isolated install --only-binary=:all: --require-hashes -r .\requirements-windows.lock
 if($LASTEXITCODE){throw 'Dependency installation failed'}
 & $py -I -B -m pip check
 if($LASTEXITCODE){throw 'Dependency check failed'}
} elseif ($Action -eq 'join'){
 $file=Read-Host 'Full path to gateway public JSON'
 $sha=Read-Host 'Verified gateway SHA256'
 if((Read-Host 'Volunteer CPU for bounded public tasks under local limits? Type yes') -ne 'yes'){throw 'No consent'}
 & $py -B .\enrollment.py $state join $file $sha --consent
 if(!$LASTEXITCODE){Write-Host (Join-Path $state 'device.public.json')}
} elseif ($Action -eq 'panel'){
 & $py -B .\app\control_panel.py --state $state --config $config
} elseif ($Action -eq 'console'){
 & $py -I -B .\app\fzor.py --lang $Lang --app (Join-Path $PSScriptRoot 'app') --config $config
} elseif ($Action -eq 'status'){
 & $py -B .\app\network_view.py --config $config
} else {
 & $py -B .\app\contribution_view.py --config $config
}
if($LASTEXITCODE){throw 'FZOR command failed'}
