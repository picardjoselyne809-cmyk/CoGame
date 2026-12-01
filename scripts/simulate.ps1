$runtime = "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
if (-not (Test-Path -LiteralPath $runtime)) { $runtime = "python" }
& $runtime "$PSScriptRoot/../co/simulate.py" @args
exit $LASTEXITCODE
