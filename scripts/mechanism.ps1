$runtime = "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
if (-not (Test-Path -LiteralPath $runtime)) { $runtime = "python" }
$previousEncoding = $env:PYTHONIOENCODING
try {
    $env:PYTHONIOENCODING = 'utf-8'
    & $runtime "$PSScriptRoot/../co/mechanism.py" @args
    $resultCode = $LASTEXITCODE
} finally {
    $env:PYTHONIOENCODING = $previousEncoding
}
exit $resultCode
