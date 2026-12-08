<#
.SYNOPSIS
    One-command deployment of VAS Backend (Azure Container Apps) + Frontend (Vercel).
.DESCRIPTION
    1. Verifies Azure CLI login (prompts az login if needed) and local .env (Supabase IPv4 pooler).
    2. Deploys/updates the VAS FastAPI backend on Azure Container Apps (Always Warm minReplicas=1 by default).
    3. Verifies Azure /health and /ready endpoints.
    4. Updates apps/web/vercel.json with the same-origin /api/:path* proxy rewrite to your Azure URL.
    5. Deploys apps/web to Vercel production via npx vercel@latest --prod.
    6. Syncs VAS_CORS_ORIGINS on Azure Container Apps to include your exact Vercel production URL.
.EXAMPLE
    .\infra\deploy-all.ps1
.EXAMPLE
    .\infra\deploy-all.ps1 -MinReplicas 0   # Scale-to-zero ($0/week)
#>
param(
    [string]$ResourceGroup = "rg-vas-hackathon",
    [string]$Location = "centralindia",
    [string]$EnvironmentName = "env-vas-hackathon",
    [string]$AppName = "vas-api",
    [string]$Image = "ghcr.io/lucky-1608/vas-api:latest",
    [int]$MinReplicas = 1,
    [int]$MaxReplicas = 1,
    [string]$EnvFile = ".env"
)

$ErrorActionPreference = "Stop"

# 1. Check required CLIs
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    Write-Host "Azure CLI ('az') is not installed." -ForegroundColor Yellow
    Write-Host "Install it once with:  winget install -e --id Microsoft.AzureCLI" -ForegroundColor Cyan
    Write-Host "Then restart your terminal and re-run:  .\infra\deploy-all.ps1"
    exit 1
}
if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
    throw "Node.js / npx is required for Vercel deployment."
}

# 2. Ensure Azure login
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& az account show --only-show-errors 2>$null | Out-Null
$azLoggedIn = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEap
if (-not $azLoggedIn) {
    Write-Host "Signing in to Azure (choose your Azure for Students account)..." -ForegroundColor Cyan
    & az login | Out-Null
}

# 3. Deploy Backend to Azure Container Apps
Write-Host "`n[1/4] Deploying VAS backend to Azure Container Apps..." -ForegroundColor Cyan
& "$PSScriptRoot\azure\deploy-container-app.ps1" `
    -ResourceGroup $ResourceGroup `
    -Location $Location `
    -EnvironmentName $EnvironmentName `
    -AppName $AppName `
    -Image $Image `
    -MinReplicas $MinReplicas `
    -MaxReplicas $MaxReplicas `
    -EnvFile $EnvFile

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$fqdnRaw = & az containerapp show --name $AppName --resource-group $ResourceGroup --query "properties.configuration.ingress.fqdn" -o tsv --only-show-errors 2>$null
$ErrorActionPreference = $prevEap
$fqdn = ($fqdnRaw | Out-String).Trim()
if (-not $fqdn) {
    throw "Failed to read Azure Container App FQDN."
}
$azureUrl = "https://$fqdn"

# 4. Verify backend /health and /ready
Write-Host "`n[2/4] Verifying Azure backend health & Supabase connectivity..." -ForegroundColor Cyan
$healthOk = $false
for ($i = 1; $i -le 12; $i++) {
    try {
        $h = Invoke-RestMethod -Uri "$azureUrl/health" -TimeoutSec 10
        $r = Invoke-RestMethod -Uri "$azureUrl/ready" -TimeoutSec 10
        if ($h.status -eq "ok" -and $r.status -eq "ready") {
            $healthOk = $true
            break
        }
    } catch {
        Write-Host "  Waiting for container startup ($i/12)..." -ForegroundColor DarkGray
        Start-Sleep -Seconds 5
    }
}
if (-not $healthOk) {
    Write-Warning "Container deployed at $azureUrl, but /ready did not return ready within 60s. Check logs with: az containerapp logs show -n $AppName -g $ResourceGroup --tail 50"
} else {
    Write-Host "  /health OK & /ready OK (Supabase connected)" -ForegroundColor Green
}

# 5. Wire same-origin /api/* proxy rewrite into apps/web/vercel.json
Write-Host "`n[3/4] Updating apps/web/vercel.json proxy rewrite -> $azureUrl..." -ForegroundColor Cyan
$vercelConfigPath = Join-Path (Split-Path $PSScriptRoot -Parent) "apps\web\vercel.json"
$vercelJson = Get-Content -LiteralPath $vercelConfigPath -Raw | ConvertFrom-Json
$otherRewrites = @($vercelJson.rewrites | Where-Object { $_.source -ne "/api/:path*" -and $_.source -ne "/(.*)" })
$vercelJson.rewrites = @(
    [PSCustomObject]@{ source = "/api/:path*"; destination = "$azureUrl/api/:path*" }
) + $otherRewrites + @(
    [PSCustomObject]@{ source = "/(.*)"; destination = "/index.html" }
)
[System.IO.File]::WriteAllText($vercelConfigPath, ($vercelJson | ConvertTo-Json -Depth 10), (New-Object System.Text.UTF8Encoding($false)))

# 6. Deploy Frontend to Vercel Production
Write-Host "`n[4/4] Deploying VAS frontend (apps/web) to Vercel..." -ForegroundColor Cyan
$webDir = Join-Path (Split-Path $PSScriptRoot -Parent) "apps\web"
Push-Location $webDir
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $vercelOutput = & npx --yes vercel@latest --prod --yes 2>&1
    $vercelCode = $LASTEXITCODE
    $vercelOutput | ForEach-Object { Write-Host $_ }
    if ($vercelCode -ne 0) {
        throw "Vercel deploy exited with code $vercelCode"
    }
    $vercelUrlMatch = ($vercelOutput | Out-String) | Select-String -Pattern "https://[a-zA-Z0-9\-]+\.vercel\.app" -AllMatches
    $vercelUrl = if ($vercelUrlMatch -and $vercelUrlMatch.Matches.Count -gt 0) {
        $vercelUrlMatch.Matches[$vercelUrlMatch.Matches.Count - 1].Value
    } else {
        ""
    }
} finally {
    $ErrorActionPreference = $prevEap
    Pop-Location
}

# 7. Sync exact Vercel origin into Azure CORS
if ($vercelUrl) {
    Write-Host "`nSyncing VAS_CORS_ORIGINS on Azure to include $vercelUrl..." -ForegroundColor Cyan
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & az containerapp update `
        --name $AppName `
        --resource-group $ResourceGroup `
        --set-env-vars "VAS_CORS_ORIGINS=$vercelUrl,http://localhost:5173,http://127.0.0.1:5173" `
        --only-show-errors 2>$null | Out-Null
    $ErrorActionPreference = $prevEap
}

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " VAS DEPLOYMENT COMPLETE" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host " Backend (Azure)  : $azureUrl"
if ($vercelUrl) {
    Write-Host " Frontend (Vercel): $vercelUrl"
}
Write-Host " Health           : $azureUrl/health"
Write-Host " Readiness        : $azureUrl/ready"
Write-Host ""
Write-Host " Teardown after hackathon:"
Write-Host "   az group delete --name $ResourceGroup --yes --no-wait"
