$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (Test-Path .venv) { throw 'Existing .venv; do not overwrite' }
& py -3.14 -c 'import sys; assert sys.maxsize > 2**32'
if ($LASTEXITCODE -ne 0) { throw '64-bit Python 3.14 required' }
& py -3.14 -B verify_release.py
if ($LASTEXITCODE -ne 0) { throw 'Integrity check failed' }
# Python 3.14 x64 must already be installed from python.org or a trusted source.
& py -3.14 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Python venv failed' }
if ((Read-Host 'Install cryptography from PyPI into local venv? Type yes') -ne 'yes') { throw 'Not authorized' }
& .\.venv\Scripts\python.exe -I -B -m pip --isolated install --only-binary=:all: --require-hashes -r .\network\requirements-windows.lock
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_fzor.py -v
if ($LASTEXITCODE -ne 0) { throw 'Test failed' }
& .\.venv\Scripts\python.exe -m pip freeze
Write-Host 'Code ready. No worker started. No keys generated. Follow docs/WINDOWS_RU.md.'
