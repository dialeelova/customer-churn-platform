# Customer Churn Platform

[![CI](https://github.com/dialeelova/customer-churn-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/dialeelova/customer-churn-platform/actions/workflows/ci.yml)

End-to-end customer churn prediction on a real retail dataset: a PostgreSQL warehouse, SQL analytics, Jupyter analysis, leakage-safe features, walk-forward model evaluation, customer value forecasting, a scoring API, a dashboard, automated tests and drift checks.
 

## In plain words

This project looks at the past sales of an online gift shop and flags the customers who are most likely to stop buying in the next 3 months, so a team knows who to contact first. Among the 10% of customers it flags as highest risk, about 84 in 100 really did stop buying. A simple rule based on who has not bought lately gets about 76 in 100. It is a learning and portfolio project built on public data, not a ready-made business tool.

## The question 

Which customers are about to stop buying, and which ones should a retention team contact first?

## Data

[UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii): 1,067,371 invoice lines from a UK online gift retailer, December 2009 to December 2011.

The retailer has no subscriptions, so churn means inactivity. A customer is active if they bought in the last 180 days, and churned if they make no purchase in the following 90 days. The definition and its limits are in [docs/churn_definition.md](docs/churn_definition.md).


## Architecture

```mermaid
flowchart LR
    A[Excel source] --> B[bronze: raw text]
    B --> C[silver: typed, cleaned, flagged]
    C --> D[gold: star schema]
    D --> E[feature table in SQL]
    E --> F[models and notebooks]
    F --> G[scoring API and dashboard]
```

Design decisions are in [docs/warehouse_design.md](docs/warehouse_design.md).

## What is built

- **Warehouse (PostgreSQL):** bronze, silver and gold layers with a star schema, all defined in `sql/`. Duplicate rows and non-product lines are flagged, not deleted.
- **Data quality:** 25 SQL checks across silver, gold and the feature table, run by a small Python runner. Revenue in gold reconciles exactly to silver.
- **Analytics in SQL:** cohort retention and RFM segment views.
- **Features:** 47,933 rows (one per active customer per monthly snapshot, 16 snapshots). Every feature uses only data before the snapshot, and SQL checks recount features and labels independently to catch leakage.
- **Modeling:** walk-forward evaluation, where each month is scored by a model trained only on snapshots whose outcome was already known. Runs are logged to MLflow.
- **Survival and customer value:** Kaplan-Meier curves and a BG/NBD + Gamma-Gamma value model.
- **Interpretation and business impact:** SHAP explanations and a campaign value estimate, in the notebooks and in [docs/business_impact.md](docs/business_impact.md).
- **Scoring API (FastAPI):** `/health`, `/score/{customer_id}` and `/predict`. A Docker Compose stack (API plus PostgreSQL) is built and smoke-tested in CI: the API starts and reports a working database connection.
- **Dashboard (Streamlit):** risk overview and customer lookup.
- **Quality gates:** pytest tests for the model code, the drift calculations and the API, run by GitHub Actions on every push. Tests that need the database or the trained model file are skipped when those are missing. GitHub Actions also builds the Docker image and starts the compose stack as a smoke test. A PSI drift check compares the customers scored now with the training data.
- **Notebooks:** data overview, churn definition sensitivity, cohorts and hypothesis test, modeling, survival and value, SHAP interpretation, campaign value.

## Results

Mean over 10 test snapshots (Dec 2010 to Sep 2011). About 53% of test customers churned.

| Model | ROC-AUC | Precision in top 10% |
|-------|---------|----------------------|
| Recency baseline | 0.674 | 0.755 |
| Logistic regression | 0.779 | 0.835 |
| XGBoost | 0.767 | 0.813 |
| XGBoost + snapshot month | 0.772 | 0.836 |

- Logistic regression was the best model. With 16 features the signal is mostly linear.
- Ranking works: the highest-risk decile churned at 81%, the lowest at 10%.
- Raw probabilities are not reliable. Calibration depends on the season, so the model is used for ranking, not as an absolute churn rate.
- The purchase forecast was within 1% of actual (7,731 predicted against 7,753) on a six-month holdout that includes the Oct-Nov peak.
- The customers scored at the latest snapshot differ from the training data mainly because the customer base is older and the season differs. The risk ranking barely changes when the one feature outside its training range (tenure) is capped. See [docs/drift_notes.md](docs/drift_notes.md).

More detail: [docs/modeling_notes.md](docs/modeling_notes.md), [docs/data_notes.md](docs/data_notes.md) and [docs/drift_report.md](docs/drift_report.md).

## Screenshot

![Contact list from the Streamlit dashboard](docs/images/dashboard.jpg)

The Streamlit dashboard lists the active customers by risk rank, with the observed churn rate of each risk decile and the revenue at risk.

## Repository layout

- `sql/schemas`, `sql/transformations`, `sql/marts`, `sql/features`: warehouse, views and feature table
- `sql/quality`: data quality and leakage checks
- `src/`: ingestion, quality runner, database helper, models, MLflow tracking and drift checks
- `api/`: FastAPI scoring service
- `dashboard/`: Streamlit dashboard
- `tests/`: pytest tests
- `.github/workflows/`: CI
- `notebooks/`: analysis notebooks
- `docs/`: problem statement, churn definition, design, findings and drift notes

## Run it 

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # or requirements-lock.txt for the exact versions tested on Windows with Python 3.13
copy .env.example .env
```

Edit `.env` with your PostgreSQL settings, download the dataset and build the warehouse with `.\scripts\build_warehouse.ps1`, as described in [data/README.md](data/README.md). Then:

```powershell
py -m pytest -q                                  # tests
py -W ignore scripts/verify_project.py              # check every part against the built warehouse
py -m src.models.churn_models                    # walk-forward evaluation
py -W ignore -m src.models.track_experiments     # log the runs to MLflow
mlflow ui --backend-store-uri sqlite:///mlflow.db
py -W ignore -m src.models.drift_check           # drift report
uvicorn api.main:app --reload                    # API docs at http://localhost:8000/docs
streamlit run dashboard/app.py                   # dashboard
```

`/predict` needs the model file (`py -m src.models.train_final`), and `/score` and the dashboard need the scores table (`py -m src.models.score`).

## Roadmap

| Part | Topic | Status |
|------|-------|--------|
| 0 to 7 | Setup, scoping, warehouse, ingestion, SQL analytics, EDA, features, modeling | Done |
| 8 | Interpretation and business impact | Done |
| 9 | Streamlit dashboard | Done |
| 10 | API and Docker | Done |
| 11 | Tests, CI, experiment tracking and drift check | Done |
| 12 | Final polish | Done |

## Limitations

One retailer, about two years of data, and no marketing or support data. The first walk-forward test months (Dec 2010 and Jan 2011) are scored by models trained only on snapshots from Jun to Oct 2010, which contain no winter data, so they are the hardest. The final model has one December (2010) to learn from. Value estimates cover only customers with at least one repeat purchase. The setup script is written for Windows PowerShell. CI builds the Docker image and checks that the API starts and reaches PostgreSQL, but it does not test /score or /predict against real data.
