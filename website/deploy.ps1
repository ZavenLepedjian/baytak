# Publishes website/public to the API storage account's static website.
param(
    [string]$Account = "baytakapi8803",
    [string]$ResourceGroup = "rg-northeurope",
    [string]$Source = (Join-Path $PSScriptRoot "public")
)

$ErrorActionPreference = "Stop"

az storage blob service-properties update --account-name $Account --auth-mode key `
    --static-website --index-document index.html --404-document 404.html -o none
if ($LASTEXITCODE -ne 0) { throw "Could not turn on static website hosting." }

$assets = @(
    @{ Pattern = "*.woff2"; Type = "font/woff2"; Cache = 604800 },
    @{ Pattern = "*.jpg"; Type = "image/jpeg"; Cache = 604800 },
    @{ Pattern = "*.png"; Type = "image/png"; Cache = 604800 },
    @{ Pattern = "*.webp"; Type = "image/webp"; Cache = 604800 },
    @{ Pattern = "*.mp4"; Type = "video/mp4"; Cache = 86400 },
    @{ Pattern = "*.ico"; Type = "image/x-icon"; Cache = 300 },
    @{ Pattern = "*.webmanifest"; Type = "application/manifest+json"; Cache = 300 },
    @{ Pattern = "*.svg"; Type = "image/svg+xml"; Cache = 300 },
    @{ Pattern = "*.css"; Type = "text/css; charset=utf-8"; Cache = 300 },
    @{ Pattern = "*.js"; Type = "text/javascript; charset=utf-8"; Cache = 300 },
    @{ Pattern = "*.txt"; Type = "text/plain; charset=utf-8"; Cache = 300 },
    @{ Pattern = "*.html"; Type = "text/html; charset=utf-8"; Cache = 300 }
)
foreach ($asset in $assets) {
    az storage blob upload-batch --account-name $Account --auth-mode key --destination '$web' --source $Source `
        --pattern $asset.Pattern --overwrite --content-type $asset.Type --content-cache-control "public, max-age=$($asset.Cache)" -o none
    if ($LASTEXITCODE -ne 0) { throw "Upload failed for $($asset.Pattern)." }
}

$endpoint = az storage account show -g $ResourceGroup -n $Account --query "primaryEndpoints.web" -o tsv
if ($LASTEXITCODE -ne 0 -or -not $endpoint) { throw "Could not resolve the published endpoint." }
Write-Host "Published: $endpoint"
