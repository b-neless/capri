# Install the vpk CLI matching the installed velopack Python package (major.minor), as Velopack recommends.
$ErrorActionPreference = "Stop"
$py = (python -c "import importlib.metadata as m; print(m.version('velopack'))").Trim()
Write-Host "velopack (Python) $py"
$parts = $py.Split(".")
$candidates = @($py, "$($parts[0]).$($parts[1]).*", "$($parts[0]).*")
foreach ($v in $candidates) {
  dotnet tool install -g vpk --version $v
  if ($LASTEXITCODE -eq 0) { Write-Host "Installed vpk $v"; exit 0 }
}
Write-Warning "No vpk version matched $py; installing the latest vpk."
dotnet tool install -g vpk
exit $LASTEXITCODE
