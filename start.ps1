param([string]$Catalog, [string]$Config = "$PSScriptRoot/examples/regions.json", [int]$Port = 8765, [string]$ModelConfig, [string]$Deployment, [string]$ImportSqlite, [string]$SearchProvider)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
$defaultModels = Join-Path $PSScriptRoot 'var/default-models.json'
$protectedKeys = Join-Path $PSScriptRoot 'var/model-keys.dpapi.json'
if (-not $Deployment -and -not $SearchProvider -and (Test-Path -LiteralPath "$PSScriptRoot/var/default-search.json")) { $SearchProvider = "$PSScriptRoot/var/default-search.json" }
if (-not $Deployment) {
    if (-not $ModelConfig -and (Test-Path -LiteralPath $defaultModels)) { $ModelConfig = $defaultModels }
    if (Test-Path -LiteralPath $protectedKeys) {
        $keyRecords = Get-Content -LiteralPath $protectedKeys -Raw | ConvertFrom-Json
        foreach ($entry in $keyRecords.PSObject.Properties) {
            if ($entry.Name -notin @('COGAME_INTERACTION_MODEL_API_KEY','COGAME_RESEARCH_MODEL_API_KEY','BAIDU_SEARCH_API_KEY')) { continue }
            $secureKey = ConvertTo-SecureString $entry.Value
            $plainKey = [System.Net.NetworkCredential]::new('', $secureKey).Password
            [Environment]::SetEnvironmentVariable($entry.Name, $plainKey, 'Process')
            $plainKey = $null
        }
    }
}
$runtime = "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
if (-not (Test-Path -LiteralPath $runtime)) { $runtime = "python" }
$serverArgs = @("$PSScriptRoot/server.py", "--config", $Config, "--port", $Port)
if (-not $Deployment) { $serverArgs += '--account-login' }
if ($Catalog) { $serverArgs += @("--catalog", $Catalog) }
if ($ModelConfig) { $serverArgs += @("--model-config", $ModelConfig) }
if ($SearchProvider) { $serverArgs += @("--search-provider", $SearchProvider) }
if ($Deployment) { $serverArgs += @("--deployment", $Deployment) }
if ($ImportSqlite) { $serverArgs += @("--import-sqlite", $ImportSqlite) }
& $runtime @serverArgs
exit $LASTEXITCODE
