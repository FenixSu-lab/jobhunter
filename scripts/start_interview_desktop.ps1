$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$health = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 5
if (-not $health.ok) {
    throw "JobHunter Web is not running."
}

$exe = Join-Path $root "desktop\dist\win-unpacked\JobHunter Interview.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    $exe = Join-Path $root "desktop\node_modules\electron\dist\electron.exe"
    Start-Process -FilePath $exe -ArgumentList @(
        (Join-Path $root "desktop")
    ) -WorkingDirectory (Join-Path $root "desktop")
} else {
    Start-Process -FilePath $exe
}
