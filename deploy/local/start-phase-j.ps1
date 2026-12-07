# Local Phase J API with T14 deferred. Run React separately with npm run dev in web/.
param([switch]$EnableT14)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $projectRoot
if ($EnableT14) {
    Remove-Item Env:PROPCLUE_LOCAL_DEFER_T14 -ErrorAction SilentlyContinue
} else {
    $env:PROPCLUE_LOCAL_DEFER_T14 = '1'
}
& (Join-Path $projectRoot '.venv\Scripts\python.exe') -m uvicorn api.main:app --host 127.0.0.1 --port 8700 --reload --reload-dir api --env-file .env.local --timeout-graceful-shutdown 3
exit $LASTEXITCODE
