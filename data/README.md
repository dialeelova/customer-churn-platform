# Data and warehouse setup

Raw data is not stored in Git. One script builds the whole warehouse. It is written for Windows PowerShell and is run from the project root with the virtual environment active.

## Requirements

- Python 3.13 and the packages in `requirements.txt` (`pip install -r requirements.txt`)
- PostgreSQL, with `psql` and `pg_dump` on the PATH
- `online_retail_II.xlsx` from https://archive.ics.uci.edu/dataset/502/online+retail+ii, saved as `data/raw/online_retail_II.xlsx`

## Steps

1. Copy `.env.example` to `.env` and set `PGHOST`, `PGPORT`, `PGDATABASE` (use `churn_dw`), `PGUSER` and `PGPASSWORD`. Avoid `#`, quotes and spaces in the password.
2. Activate the environment and run the script:

```powershell
.venv\Scripts\Activate.ps1
.\scripts\build_warehouse.ps1
```

It takes about 15 minutes, mostly reading the Excel file, and prints little while it does.

## What the script does

1. Creates the database if it does not exist.
2. Runs the files in `sql/schemas` in order.
3. Loads the Excel file into the bronze table (`src/ingestion/load_bronze.py`).
4. Builds silver and gold (`sql/transformations`).
5. Creates the views (`sql/marts`), the feature table and the scoring snapshot (`sql/features`).
6. Runs the 25 data quality checks and stops if any of them FAIL.
7. Scores the active customers (`src.models.score`) and runs the tests.
8. Saves a backup to `%USERPROFILE%\backups\<database>.dump`.

## What a good run looks like

| Check | Expected |
|-------|----------|
| Bronze rows | 1,067,371 |
| Quality checks | silver 8 PASS 2 WARN, gold 5 PASS 1 WARN, features 9 PASS 0 WARN, no FAIL |
| Feature rows | 47,933 |
| Customers scored | 3,471 at snapshot 2011-12-10 |
| Tests | 19 passed |

## Re-running and restoring

The script never drops anything. If the database already contains warehouse tables it stops without changing them. To rebuild from scratch, drop the database yourself or use a new `PGDATABASE` name. To restore the backup:

```powershell
psql -d postgres -c "CREATE DATABASE churn_dw;"
pg_restore -d churn_dw "$HOME\backups\churn_dw.dump"
```

## After the build

The model file used by `/predict` is created separately with `py -m src.models.train_final`. API tests that need it are skipped when it is missing. The script reads your `.env` values into the current terminal only, so open a new terminal after you change the password.
