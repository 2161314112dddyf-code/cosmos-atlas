param([switch]$DevelopmentSample, [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if ($DevelopmentSample) {
    $env:COSMOS_DATA_ROOT = Join-Path (Get-Location) '.runtime/sample-data'
    $env:COSMOS_REPORTS_ROOT = Join-Path (Get-Location) 'reports/development-sample'
    Write-Host 'REAL DEVELOPMENT PREFIX SAMPLE. NOT THE FULL NED CATALOG.'
} else {
    Remove-Item Env:COSMOS_DATA_ROOT -ErrorAction SilentlyContinue
    Remove-Item Env:COSMOS_REPORTS_ROOT -ErrorAction SilentlyContinue
}
& .venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port $Port
