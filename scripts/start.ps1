$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (!(Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  Write-Host "فایل .env ساخته شد. رمز POSTGRES_PASSWORD را در آن تغییر دهید و دوباره اجرا کنید."
  exit 1
}
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed" }
Write-Host "دیجی کلاس در حال اجراست: http://localhost:8080"
