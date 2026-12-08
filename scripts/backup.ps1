$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (!(Test-Path ".env")) { throw "فایل .env پیدا نشد." }
$vars = @{}
Get-Content ".env" | ForEach-Object {
  if ($_ -match '^\s*([^#][^=]*)=(.*)$') { $vars[$matches[1].Trim()] = $matches[2].Trim() }
}
$user = if ($vars.POSTGRES_USER) { $vars.POSTGRES_USER } else { "digiclass" }
$db = if ($vars.POSTGRES_DB) { $vars.POSTGRES_DB } else { "digiclass" }
New-Item -ItemType Directory -Force -Path "backups" | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
docker compose exec -T db pg_dump -U $user $db | Out-File -Encoding utf8 "backups/digiclass-$stamp.sql"
if ($LASTEXITCODE -ne 0) { throw "Backup failed" }
Write-Host "Backup saved to backups/digiclass-$stamp.sql"
