# Copies the local TRACE database to the hosted one on Render. Run it from the project folder with TRACE running:
#   powershell -ExecutionPolicy Bypass -File scripts/upload-database.ps1
# WARNING: replaces everything in the hosted database. The local database is only read.
$ErrorActionPreference = "Stop"
$url = (Read-Host "Paste the External Database URL from Render").Trim()
if ($url -notmatch '^postgres(ql)?://[^@\s]+@[^/\s]+/\S+$') { Write-Host "That is not a database URL. Nothing was changed."; exit 1 }
if ($url -match '@(localhost|127\.0\.0\.1|postgres)[:/]') { Write-Host "That is the local database. Nothing was changed."; exit 1 }

# The simulator's answer key (the truth schema's rows) stays on this computer; the website never reads it.
$job = 'set -e; f=$(mktemp); trap "rm -f $f" EXIT; ' +
       'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-acl --exclude-table-data="truth.*" -f $f; ' +
       'echo Uploading, this can take several minutes...; ' +
       'pg_restore --clean --if-exists --no-owner --no-acl --single-transaction -d "$TARGET_URL" $f; ' +
       'echo Payments now in the hosted database:; psql "$TARGET_URL" -Atc "select count(*) from transactions"; ' +
       'vacuumdb --analyze-only --schema=public -q -d "$TARGET_URL"'
$job = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($job))  # avoids Windows quoting problems
$env:TARGET_URL = $url
try {
    docker compose exec -T -e TARGET_URL postgres bash -c "echo $job | base64 -d | bash"
    if ($LASTEXITCODE -ne 0) { Write-Host "The upload failed and was undone. See the message above."; exit 1 }
    Write-Host "Done."
} finally { Remove-Item Env:TARGET_URL }
