# Developer build (Windows): produces Releases\CAPRI.exe exactly like CI does.
# End users never run this — they download CAPRI.exe from GitHub Releases.
param([string]$Version = "")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not $Version) { $Version = (python -c "import sys; sys.path.insert(0,'src'); import capri; print(capri.__version__)").Trim() + "-local" }
python -m pip install -e ".[dev,build]"
python -m pytest -q
python packaging/make_version_info.py $Version
pyinstaller packaging/capri.spec --noconfirm --clean
$env:QT_QPA_PLATFORM = "offscreen"
$proc = Start-Process dist\CAPRI\CAPRI.exe -ArgumentList "--self-test", "build\self-test.json", "--data-dir", "build\self-test-data" -PassThru
if (-not $proc.WaitForExit(180000)) { $proc.Kill(); throw "Self-test timed out" }
Remove-Item Env:QT_QPA_PLATFORM
Get-Content build\self-test.json
if ($proc.ExitCode -ne 0) { throw "Self-test failed" }
& "$PSScriptRoot\install_vpk.ps1"
vpk pack --packId CAPRI --packVersion $Version --packDir dist\CAPRI --mainExe CAPRI.exe --packTitle CAPRI `
  --packAuthors b-neless --runtime win-x64 --icon src\capri\assets\capri.ico --splashImage src\capri\assets\splash.png --outputDir Releases
Copy-Item Releases\CAPRI-win-Setup.exe Releases\CAPRI.exe -Force
Write-Host "Built Releases\CAPRI.exe ($Version)"
