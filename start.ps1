# Start an existing local installation without changing the system execution policy.
param(
    [switch]$OllamaCpu,
    [ValidateRange(1, 65535)][int]$Port = 8000
)

$ErrorActionPreference = "Stop"
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) {
        throw "Create the Python environment as described in README.md before starting."
    }
    if (-not (Test-Path -LiteralPath "frontend\dist\index.html")) {
        throw "Build the frontend as described in README.md before starting."
    }
    if ($OllamaCpu) {
        & $python scripts/serve_cpu.py --port $Port
    } else {
        & $python -m uvicorn transaudit.api:app --host 127.0.0.1 --port $Port --no-access-log --no-proxy-headers
    }
} finally {
    Pop-Location
}
