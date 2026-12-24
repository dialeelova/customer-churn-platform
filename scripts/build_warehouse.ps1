<#
Build the churn_dw warehouse from scratch: database, tables, raw load, silver, gold,
views, features, quality checks, scores, tests and a pg_dump backup.

Run with the virtual environment active:  .\scripts\build_warehouse.ps1
It never drops anything. If the database already holds warehouse tables it stops
without changing them.
#>
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not $env:VIRTUAL_ENV) { throw "Activate the virtual environment first: .venv\Scripts\Activate.ps1" }

# Load the PG* settings from .env into this session only
Get-Content .env | ForEach-Object {
    if ($_ -match '^(PG\w+)=(.*)$') { Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2] }
}
$db = $env:PGDATABASE
if (-not $db) { throw "PGDATABASE is not set in .env" }

function Run-Sql($file) {
    Write-Host "== $file"
    psql -v ON_ERROR_STOP=1 -q -f $file
    if ($LASTEXITCODE -ne 0) { throw "FAILED: $file" }
}

# 1. Database
$exists = psql -d postgres -t -A -c "SELECT 1 FROM pg_database WHERE datname = '$db'"
if ($exists -ne "1") {
    Write-Host "== creating database $db"
    psql -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db;"
    if ($LASTEXITCODE -ne 0) { throw "FAILED: create database" }
}
$tables = psql -t -A -c "SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('bronze','silver','gold')"
if ([int]$tables -gt 0) { throw "$db already has $tables warehouse tables. Nothing was changed." }

# 2. Tables and raw data
foreach ($f in Get-ChildItem sql\schemas\*.sql | Sort-Object Name) { Run-Sql $f.FullName }
Write-Host "== loading bronze (about 10 minutes)"
py src/ingestion/load_bronze.py
if ($LASTEXITCODE -ne 0) { throw "FAILED: load_bronze.py" }
$n = psql -t -A -c "SELECT count(*) FROM bronze.online_retail_raw"
Write-Host "bronze rows: $n (expected 1067371)"
if ($n -ne "1067371") { throw "Unexpected bronze row count" }

# 3. Silver, gold, views, features
$steps = @(
    "sql/transformations/01_build_silver_transactions.sql",
    "sql/transformations/02_build_gold.sql",
    "sql/marts/01_cohort_retention.sql",
    "sql/marts/02_rfm_segments.sql",
    "sql/marts/03_customer_orders.sql",
    "sql/features/01_build_features.sql",
    "sql/features/02_build_scoring_snapshot.sql"
)
foreach ($f in $steps) { Run-Sql $f }

# 4. Data quality checks (25 in total, none may FAIL)
foreach ($c in "silver_checks", "gold_checks", "features_checks") {
    $r = py src/ingestion/run_quality_checks.py "sql/quality/$c.sql" 2>&1
    $fail = ($r | Select-String '^FAIL').Count
    Write-Host ("{0}: {1} PASS, {2} WARN, {3} FAIL" -f $c, ($r | Select-String '^PASS').Count, ($r | Select-String '^WARN').Count, $fail)
    if ($fail -gt 0) { throw "Quality check failed: $c" }
}
$feat = psql -t -A -c "SELECT count(*) FROM gold.churn_features"
Write-Host "feature rows: $feat (expected 47933)"

# 5. Scores, tests, backup
py -m src.models.train_final
if ($LASTEXITCODE -ne 0) { throw "FAILED: train_final.py" }
py -m src.models.score
if ($LASTEXITCODE -ne 0) { throw "FAILED: score.py" }
py -m pytest -q 2>&1 | Select-Object -Last 2

New-Item -ItemType Directory -Force "$HOME\backups" | Out-Null
$dump = "$HOME\backups\$db.dump"
pg_dump -Fc -f $dump $db
if ($LASTEXITCODE -ne 0) { throw "FAILED: pg_dump" }
Write-Host ("backup: {0} ({1:N0} bytes)" -f $dump, (Get-Item $dump).Length)