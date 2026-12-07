param([switch]$Refresh)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$python = Join-Path (Get-Location) '.venv/Scripts/python.exe'
if (-not (Test-Path $python)) { throw 'Create .venv and install requirements.lock.txt first.' }
$steps = @(@('doctor'),@('fetch','--source','all'),@('parse','--source','all'),@('transform','--profile','course'),@('aggregate','--profile','course'),@('validate'),@('publish'),@('benchmark','--suite','course'))
foreach ($step in $steps) {
    if ($Refresh -and $step[0] -eq 'fetch') { $step += '--refresh' }
    & $python -m pipelines.cli @step
    if ($LASTEXITCODE -ne 0) { throw "Pipeline stopped at $($step[0]); previous release remains active." }
}
