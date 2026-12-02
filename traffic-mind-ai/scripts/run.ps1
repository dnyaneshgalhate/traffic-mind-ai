# Start Traffic Mind AI (Windows). Usage: .\scripts\run.ps1 [-Dev] [-NoOpen]
param([switch]$Dev, [switch]$NoOpen)
Set-Location (Join-Path $PSScriptRoot "..")
$vpy = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { Write-Error "Run .\scripts\setup.ps1 first."; exit 1 }
if (Test-Path .env) {
  Get-Content .env | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$' -and -not $_.TrimStart().StartsWith("#")) {
      [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim('"').Trim("'"), "Process") } }
}
$hostName = if ($env:TM_HOST) { $env:TM_HOST } else { "127.0.0.1" }
$port = if ($env:TM_PORT) { $env:TM_PORT } else { "8000" }
if (-not $Dev -and -not (Test-Path frontend\dist\index.html)) { Write-Error "Dashboard not built. Run setup.ps1, or use -Dev."; exit 1 }
$procs = @()
try {
  $procs += Start-Process -FilePath $vpy -ArgumentList "-m","backend" -NoNewWindow -PassThru
  if ($Dev) { $procs += Start-Process -FilePath "npm.cmd" -ArgumentList "run","dev","--","--host","127.0.0.1" -WorkingDirectory "frontend" -NoNewWindow -PassThru }
  $up = $false
  for ($i = 0; $i -lt 60; $i++) {
    try { Invoke-RestMethod "http://${hostName}:$port/api/health" -TimeoutSec 2 | Out-Null; $up = $true; break } catch { Start-Sleep -Milliseconds 500 }
    if ($procs[0].HasExited) { Write-Error "backend exited during start-up"; exit 1 }
  }
  if (-not $up) { Write-Error "backend did not become healthy"; exit 1 }
  $url = if ($Dev) { "http://127.0.0.1:5173" } else { "http://${hostName}:$port" }
  Write-Host "[run] Traffic Mind AI is up: $url   (Ctrl+C to stop)"
  if (-not $NoOpen) { Start-Process $url }
  while ($true) {
    foreach ($p in $procs) { if ($p.HasExited) { Write-Host "[run] a process exited; stopping"; exit 1 } }
    Start-Sleep -Seconds 2
  }
} finally {
  foreach ($p in $procs) { if ($p -and -not $p.HasExited) { & taskkill /PID $p.Id /T /F 2>$null | Out-Null } }
}
