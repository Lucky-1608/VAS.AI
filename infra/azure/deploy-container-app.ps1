<#
.SYNOPSIS
    Deploys the VAS FastAPI backend to Azure Container Apps using Azure for Students.
.DESCRIPTION
    Reads secrets strictly from your local gitignored .env file, creates the Azure Resource Group,
    Container Apps Environment, and an Always-Warm (minReplicas=1) or Scale-to-Zero (minReplicas=0)
    Container App pulling ghcr.io/lucky-1608/vas-api:latest.
.EXAMPLE
    .\infra\azure\deploy-container-app.ps1 -VercelOrigin "https://vas-ai.vercel.app"
#>
param(
    [string]$ResourceGroup = "rg-vas-hackathon",
    [string]$Location = "centralindia",
    [string]$EnvironmentName = "env-vas-hackathon",
    [string]$AppName = "vas-api",
    [string]$Image = "ghcr.io/lucky-1608/vas-api:latest",
    [string]$VercelOrigin = "https://vas-ai.vercel.app",
    [int]$MinReplicas = 1,
    [int]$MaxReplicas = 1,
    [string]$EnvFile = ".env"
)

$ErrorActionPreference = "Stop"

function Invoke-Az {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$AzArgs)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & az @AzArgs 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
    if ($code -ne 0) {
        $msg = ($out | Out-String).Trim()
        throw "az $($AzArgs[0..([Math]::Min(2, $AzArgs.Length - 1))] -join ' ') failed (exit $code):`n$msg"
    }
    return ($out | Where-Object { $_ -is [string] -or $_.Exception -eq $null })
}

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "Azure CLI ('az') is not installed. Install it from https://aka.ms/installazurecliwindows and run 'az login'."
}

if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "Local .env file not found at '$EnvFile'."
}

# Parse local .env without printing secrets
$envMap = @{}
foreach ($rawLine in Get-Content -LiteralPath $EnvFile) {
    $line = $rawLine.Trim()
    if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) { continue }
    $idx = $line.IndexOf("=")
    $k = $line.Substring(0, $idx).Trim()
    $v = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
    $envMap[$k] = $v
}

$requiredKeys = @(
    "VAS_DATABASE_URL",
    "VAS_JWT_SECRET",
    "VAS_WEBHOOK_SIGNING_SECRET",
    "VAS_CREDENTIAL_ENCRYPTION_KEY",
    "ORACLE_OLLAMA_API_KEY"
)
foreach ($key in $requiredKeys) {
    if (-not $envMap.ContainsKey($key) -or [string]::IsNullOrWhiteSpace($envMap[$key])) {
        throw "Missing required value '$key' in $EnvFile."
    }
}

$dbUrl = $envMap["VAS_DATABASE_URL"]
if ($dbUrl -match "sqlite") {
    throw "VAS_DATABASE_URL points to SQLite. Set it to your Supabase PostgreSQL Pooler URI before deploying to Azure."
}
if ($dbUrl -match "@db\.[a-z0-9]+\.supabase\.co:5432") {
    Write-Warning "VAS_DATABASE_URL uses Supabase's IPv6-only Direct host (db.*.supabase.co:5432). Azure Container Apps requires Supabase's IPv4 Pooler host (*.pooler.supabase.com:6543 or :5432)."
    throw "Update VAS_DATABASE_URL in .env to your Supabase Transaction/Session Pooler URI and re-run."
}

$oracleBaseUrl = if ($envMap["ORACLE_OLLAMA_BASE_URL"]) { $envMap["ORACLE_OLLAMA_BASE_URL"] } else { "https://jarvis-ollama-in.duckdns.org/v1" }
$oracleModel = if ($envMap["ORACLE_OLLAMA_MODEL"]) { $envMap["ORACLE_OLLAMA_MODEL"] } else { "qwen3.6:35b" }
$corsOrigins = "$VercelOrigin,http://localhost:5173,http://127.0.0.1:5173"

Write-Host "Ensuring Azure Container Apps CLI extension is installed..."
Invoke-Az extension add --name containerapp --upgrade --only-show-errors | Out-Null

Write-Host "Creating resource group '$ResourceGroup' in '$Location'..."
Invoke-Az group create --name $ResourceGroup --location $Location --only-show-errors | Out-Null

Write-Host "Creating Container Apps environment '$EnvironmentName'..."
Invoke-Az containerapp env create `
    --name $EnvironmentName `
    --resource-group $ResourceGroup `
    --location $Location `
    --only-show-errors | Out-Null

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$existsRaw = & az containerapp show --name $AppName --resource-group $ResourceGroup --query "name" -o tsv --only-show-errors 2>$null
$existsCode = $LASTEXITCODE
$ErrorActionPreference = $prevEap
$exists = ($existsCode -eq 0 -and -not [string]::IsNullOrWhiteSpace(($existsRaw | Out-String)))

if ($exists) {
    Write-Host "Updating existing Container App '$AppName'..."
    Invoke-Az containerapp secret set `
        --name $AppName `
        --resource-group $ResourceGroup `
        --secrets `
            "vas-db-url=$($envMap['VAS_DATABASE_URL'])" `
            "vas-jwt-secret=$($envMap['VAS_JWT_SECRET'])" `
            "vas-webhook-secret=$($envMap['VAS_WEBHOOK_SIGNING_SECRET'])" `
            "vas-cred-key=$($envMap['VAS_CREDENTIAL_ENCRYPTION_KEY'])" `
            "oracle-api-key=$($envMap['ORACLE_OLLAMA_API_KEY'])" `
        --only-show-errors | Out-Null

    Invoke-Az containerapp update `
        --name $AppName `
        --resource-group $ResourceGroup `
        --image $Image `
        --command /bin/bash `
        --args /app/infra/azure/start-demo.sh `
        --cpu 0.5 `
        --memory 1.0Gi `
        --min-replicas $MinReplicas `
        --max-replicas $MaxReplicas `
        --set-env-vars `
            "VAS_ENV=production" `
            "VAS_DEBUG=false" `
            "VAS_PUBLIC_DEMO_MODE=true" `
            "VAS_ALLOW_SEED_USERS=false" `
            "VAS_DATABASE_URL=secretref:vas-db-url" `
            "VAS_JWT_SECRET=secretref:vas-jwt-secret" `
            "VAS_WEBHOOK_SIGNING_SECRET=secretref:vas-webhook-secret" `
            "VAS_CREDENTIAL_ENCRYPTION_KEY=secretref:vas-cred-key" `
            "ORACLE_OLLAMA_API_KEY=secretref:oracle-api-key" `
            "ORACLE_OLLAMA_BASE_URL=$oracleBaseUrl" `
            "ORACLE_OLLAMA_MODEL=$oracleModel" `
            "VAS_PRIMARY_PROVIDER=oracle_ollama" `
            "VAS_FALLBACK_ENABLED=true" `
            "VAS_ORACLE_MAX_CONCURRENCY=1" `
            "VAS_CORS_ORIGINS=$corsOrigins" `
        --only-show-errors | Out-Null
} else {
    Write-Host "Creating Container App '$AppName' (minReplicas=$MinReplicas, maxReplicas=$MaxReplicas)..."
    Invoke-Az containerapp create `
        --name $AppName `
        --resource-group $ResourceGroup `
        --environment $EnvironmentName `
        --image $Image `
        --command /bin/bash `
        --args /app/infra/azure/start-demo.sh `
        --target-port 8000 `
        --ingress external `
        --cpu 0.5 `
        --memory 1.0Gi `
        --min-replicas $MinReplicas `
        --max-replicas $MaxReplicas `
        --secrets `
            "vas-db-url=$($envMap['VAS_DATABASE_URL'])" `
            "vas-jwt-secret=$($envMap['VAS_JWT_SECRET'])" `
            "vas-webhook-secret=$($envMap['VAS_WEBHOOK_SIGNING_SECRET'])" `
            "vas-cred-key=$($envMap['VAS_CREDENTIAL_ENCRYPTION_KEY'])" `
            "oracle-api-key=$($envMap['ORACLE_OLLAMA_API_KEY'])" `
        --env-vars `
            "VAS_ENV=production" `
            "VAS_DEBUG=false" `
            "VAS_PUBLIC_DEMO_MODE=true" `
            "VAS_ALLOW_SEED_USERS=false" `
            "VAS_DATABASE_URL=secretref:vas-db-url" `
            "VAS_JWT_SECRET=secretref:vas-jwt-secret" `
            "VAS_WEBHOOK_SIGNING_SECRET=secretref:vas-webhook-secret" `
            "VAS_CREDENTIAL_ENCRYPTION_KEY=secretref:vas-cred-key" `
            "ORACLE_OLLAMA_API_KEY=secretref:oracle-api-key" `
            "ORACLE_OLLAMA_BASE_URL=$oracleBaseUrl" `
            "ORACLE_OLLAMA_MODEL=$oracleModel" `
            "VAS_PRIMARY_PROVIDER=oracle_ollama" `
            "VAS_FALLBACK_ENABLED=true" `
            "VAS_ORACLE_MAX_CONCURRENCY=1" `
            "VAS_CORS_ORIGINS=$corsOrigins" `
        --only-show-errors | Out-Null
}

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$fqdnRaw = & az containerapp show --name $AppName --resource-group $ResourceGroup --query "properties.configuration.ingress.fqdn" --output tsv --only-show-errors 2>$null
$fqdnCode = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($fqdnCode -ne 0) {
    throw "Failed to fetch Azure Container App FQDN for '$AppName'."
}
$fqdn = ($fqdnRaw | Out-String).Trim()
$baseUrl = "https://$fqdn"
Write-Host ""
Write-Host "Deployment complete!" -ForegroundColor Green
Write-Host "Azure Backend URL : $baseUrl"
Write-Host "Health check      : $baseUrl/health"
Write-Host "Readiness check   : $baseUrl/ready"
Write-Host ""
Write-Host "Next step: add this rewrite rule at the top of apps/web/vercel.json:"
Write-Host "  { `"source`": `"/api/:path*`", `"destination`": `"$baseUrl/api/:path*`" }"
