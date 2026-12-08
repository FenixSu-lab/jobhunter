$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:JOBHUNTER_AUTO_INIT = "1"
python -B -m jobhunter.worker

