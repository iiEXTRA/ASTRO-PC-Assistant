# Start ASTRO AI from the source folder: the bundled Python if there is one, else .venv
$py = Join-Path $PSScriptRoot "python\pythonw.exe"
if (-not (Test-Path $py)) { $py = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe" }
if (-not (Test-Path $py)) { Write-Host "Create .venv first, see README.md"; exit 1 }
Start-Process -FilePath $py -ArgumentList "-m", "astro_ai" -WorkingDirectory $PSScriptRoot
