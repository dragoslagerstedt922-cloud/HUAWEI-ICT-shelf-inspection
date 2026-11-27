param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$pythonExe = Join-Path $PSScriptRoot '.venv-inference\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw 'Inference environment missing. See outputs/15-FastAPI图片检测接口.md.'
}
& $pythonExe -m uvicorn main:app --app-dir $PSScriptRoot --host 127.0.0.1 --port $Port --workers 1
if ($LASTEXITCODE -ne 0) { throw "Inference server exited with code $LASTEXITCODE" }
