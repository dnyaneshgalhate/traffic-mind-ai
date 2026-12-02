# Compile and upload the Arduino Uno firmware (Windows). Usage: .\scripts\upload_firmware.ps1 [-Port COM3] [-CompileOnly] [-Fqbn arduino:avr:uno]
# SAFETY: disconnect lamp drivers/relays from mains (use LEDs) while flashing.
param([string]$Port = "", [string]$Fqbn = "arduino:avr:uno", [switch]$CompileOnly)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Get-Command arduino-cli -ErrorAction SilentlyContinue)) { Write-Error "arduino-cli not found. Install from https://arduino.github.io/arduino-cli/ (or use the Arduino IDE with firmware\TrafficMindFirmware)."; exit 1 }
if (-not (arduino-cli core list | Select-String "arduino:avr")) { arduino-cli core update-index; arduino-cli core install arduino:avr }
$sketch = "firmware\TrafficMindFirmware"
arduino-cli compile --fqbn $Fqbn $sketch
if ($LASTEXITCODE -ne 0) { exit 1 }
if ($CompileOnly) { Write-Host "[fw] compile OK (not uploaded)"; exit 0 }
if (-not $Port) {
  $found = @(arduino-cli board list | Select-String "Arduino" | ForEach-Object { ($_ -split "\s+")[0] })
  if ($found.Count -eq 1) { $Port = $found[0] }
  elseif ($found.Count -gt 1) { Write-Error "Several boards: $($found -join ', '). Choose with -Port."; exit 1 }
  else { Write-Host "No Arduino detected. Visible ports:"; arduino-cli board list; exit 1 }
}
arduino-cli upload -p $Port --fqbn $Fqbn $sketch
Write-Host "[fw] uploaded to $Port. Open Hardware setup in the dashboard to connect and run checks."
