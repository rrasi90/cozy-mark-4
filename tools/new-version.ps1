<#
.SYNOPSIS
    Scaffold a new advanced-version folder from versions\TEMPLATE.

.DESCRIPTION
    نسخهٔ جدید را از روی قالب می‌سازد: شمارهٔ نسخه خودکار تعیین می‌شود،
    جای‌نگهدارهای {{VERSION}} و {{NAME}} و {{DATE}} پر می‌شوند.
    نسخهٔ مبنا (v1) در پوشهٔ foiley\ ریشهٔ ریپو است؛ نخستین نسخهٔ پیشرفته v2 است.

.EXAMPLE
    .\tools\new-version.ps1 -Name "performance-study"
    # creates versions\v2-performance-study\README.md
#>
param(
    [Parameter(Mandatory = $true)][string]$Name
)

$ErrorActionPreference = "Stop"
$repoRoot   = Split-Path -Parent $PSScriptRoot
$versionsDir = Join-Path $repoRoot "versions"
$templateDir = Join-Path $versionsDir "TEMPLATE"

if (-not (Test-Path -LiteralPath $templateDir)) {
    throw "Template not found: $templateDir"
}

$slug = ($Name.ToLower() -replace '[^a-z0-9]+', '-').Trim('-')
if (-not $slug) { throw "Name must contain at least one letter or digit." }

$existing = Get-ChildItem -LiteralPath $versionsDir -Directory |
    Where-Object { $_.Name -match '^v(\d+)-' } |
    ForEach-Object { [int]([regex]::Match($_.Name, '^v(\d+)-').Groups[1].Value) }
$next = if ($existing) { ($existing | Measure-Object -Maximum).Maximum + 1 } else { 2 }
$version = "v$next"
$folderName = "$version-$slug"
$targetDir = Join-Path $versionsDir $folderName

if (Test-Path -LiteralPath $targetDir) {
    throw "Version folder already exists: $targetDir"
}

New-Item -ItemType Directory -Path $targetDir | Out-Null
$template = Get-Content -LiteralPath (Join-Path $templateDir "README.md") -Raw -Encoding utf8
$filled = $template -replace '\{\{VERSION\}\}', $version `
                    -replace '\{\{NAME\}\}', $slug `
                    -replace '\{\{DATE\}\}', (Get-Date -Format "yyyy-MM-dd")
Set-Content -LiteralPath (Join-Path $targetDir "README.md") -Value $filled -Encoding utf8

Write-Output "Created $targetDir"
Write-Output "Fill in its README, add the Foiley model and analysis files, then commit."
