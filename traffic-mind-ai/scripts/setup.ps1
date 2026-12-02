# Traffic Mind AI setup (Windows PowerShell). Usage: .\scripts\setup.ps1 [-SkipWeights] [-SkipFrontend]
param([switch]$SkipWeights, [switch]$SkipFrontend)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$py = $null
foreach ($c in @("py -3.12", "py -3.11", "py -3.10", "python3", "python")) {
  try {
    $parts = $c.Split(" ")
    $exe = $parts[0]; $args0 = @($parts | Select-Object -Skip 1)
    $ok = & $exe @args0 -c "import sys; print(int(sys.version_info >= (3,10)))" 2>$null
    if ($ok -eq "1") { $py = $c; break }
  } catch {}
}
if (-not $py) { Write-Error "Python 3.10+ not found. Install from https://www.python.org/downloads/ (tick 'Add to PATH')."; exit 1 }
$parts = $py.Split(" "); $exe = $parts[0]; $args0 = @($parts | Select-Object -Skip 1)
Write-Host "[setup] python: $(& $exe @args0 --version)"

if (-not (Test-Path .venv)) { & $exe @args0 -m venv .venv }
$vpy = ".\.venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip | Out-Null
Write-Host "[setup] installing Python dependencies (torch and ultralytics are large)"
& $vpy -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Error "pip install failed"; exit 1 }

if (-not $SkipFrontend) {
  if ((Get-Command node -ErrorAction SilentlyContinue) -and (Get-Command npm -ErrorAction SilentlyContinue)) {
    Push-Location frontend
    npm install --no-audit --no-fund
    if ($LASTEXITCODE -eq 0) { npm run build }
    Pop-Location
  } else { Write-Warning "Node.js 18+ not found; install from https://nodejs.org/ then re-run." }
}
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "[setup] created .env" }
New-Item -ItemType Directory -Force data, models\vehicle, models\siren, reports | Out-Null
if (-not $SkipWeights) {
  & $vpy -m training.vehicle_download_weights
  if ($LASTEXITCODE -ne 0) { Write-Warning "weights download failed; place yolov8n.pt in models\vehicle\" }
}
if (-not (Get-Command arduino-cli -ErrorAction SilentlyContinue)) { Write-Host "  arduino-cli NOT found (only needed for scripts\upload_firmware.ps1)" }
Write-Host "[setup] siren model is not included; see README 'Siren model'."
Write-Host "[setup] done. Start with: .\scripts\run.ps1"
