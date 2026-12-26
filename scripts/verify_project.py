"""Acceptance check for the churn platform: runs each part and prints PASS or FAIL.

Prerequisites: the virtual environment is active and the warehouse is built
(scripts/build_warehouse.ps1). Run from the project root:

    py -W ignore scripts/verify_project.py
    py -W ignore scripts/verify_project.py --notebooks    # also run every notebook (slow)

Nothing in the repository is changed. The model-training and MLflow checks write to a
temporary folder, and the scoring check rewrites gold.customer_risk_scores with the same values.
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
warnings.filterwarnings("ignore")

RESULTS = []

EXPECTED_ROWS = {
    "bronze.online_retail_raw": 1_067_371,
    "silver.transactions": 1_067_371,
    "gold.fact_sales": 797_883,
    "gold.dim_customer": 5_942,
    "gold.dim_product": 4_646,
    "gold.dim_date": 739,
    "gold.churn_features": 47_933,
    "gold.churn_scoring": 3_471,
}

SAMPLE_CUSTOMER = {
    "orders_all": 2, "orders_30d": 0, "orders_90d": 0, "orders_180d": 2,
    "recency_days": 162, "tenure_days": 163, "avg_gap_days": 1.0,
    "recency_to_gap_ratio": 162.0, "spend_180d": 100.97, "spend_all": 100.97,
    "avg_order_value": 50.49, "distinct_products": 3, "cancel_invoices": 1,
    "cancelled_value": 0, "is_uk": 1,
}


def check(name):
    def decorator(fn):
        def run():
            start = time.time()
            try:
                detail, status = fn() or "", "PASS"
            except Exception as exc:
                detail, status = f"{type(exc).__name__}: {(str(exc)[:100] + " ... " + str(exc)[-300:]) if len(str(exc)) > 420 else str(exc)}", "FAIL"
            seconds = time.time() - start
            RESULTS.append((status, name, detail, seconds))
            print(f"{status}  {name} ({seconds:.0f}s)  {detail}", flush=True)
        return run
    return decorator


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


@check("1 Packages import")
def packages():
    import importlib
    names = ["numpy", "pandas", "scipy", "sklearn", "xgboost", "shap", "lifelines", "lifetimes",
             "mlflow", "fastapi", "streamlit", "sqlalchemy", "psycopg2", "joblib", "httpx"]
    missing = []
    for name in names:
        try:
            importlib.import_module(name)
        except Exception:
            missing.append(name)
    expect(not missing, "cannot import: " + ", ".join(missing))
    import pandas
    expect(pandas.__version__.startswith("2."), f"pandas {pandas.__version__}, lifelines needs pandas 2")
    return f"{len(names)} packages, pandas {pandas.__version__}"


@check("2 Database connection")
def database():
    from src.db import query
    return "connected to " + query("SELECT current_database() AS db")["db"][0]


@check("3 Warehouse tables and views")
def warehouse():
    from src.db import query
    wrong = []
    for table, want in EXPECTED_ROWS.items():
        got = int(query(f"SELECT count(*) AS n FROM {table}")["n"][0])
        if got != want:
            wrong.append(f"{table} has {got:,}, expected {want:,}")
    expect(not wrong, "; ".join(wrong))
    views = query("SELECT viewname AS v FROM pg_views WHERE schemaname = 'gold' "
                  "UNION SELECT matviewname FROM pg_matviews WHERE schemaname = 'gold'")["v"].tolist()
    missing = {"vw_cohort_retention", "vw_rfm", "vw_customer_orders"} - set(views)
    expect(not missing, f"missing views: {sorted(missing)}")
    return f"{len(EXPECTED_ROWS)} tables with the expected row counts, 3 views"


@check("4 Feature table")
def features():
    from src.db import query
    t = query("SELECT snapshot_date, customer_key, churned FROM gold.churn_features")
    expect(t["snapshot_date"].nunique() == 16, f"{t['snapshot_date'].nunique()} snapshots, expected 16")
    expect(not t.duplicated(["snapshot_date", "customer_key"]).any(), "duplicate customer-snapshot rows")
    expect(t["churned"].notna().all(), "missing churn labels")
    rate = float(t["churned"].astype(float).mean())
    expect(abs(rate - 0.509) < 0.002, f"churn rate {rate:.3f}, expected about 0.509")
    return f"16 snapshots, no duplicates, churn rate {rate:.3f}"


@check("5 Data quality checks")
def quality():
    total = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for name in ("silver_checks", "gold_checks", "features_checks"):
        out = subprocess.run([sys.executable, "src/ingestion/run_quality_checks.py", f"sql/quality/{name}.sql"],
                             capture_output=True, text=True, cwd=ROOT).stdout
        for line in out.splitlines():
            key = line.split(" ", 1)[0]
            if key in total:
                total[key] += 1
    expect(total["FAIL"] == 0, f"{total['FAIL']} checks failed")
    expect(sum(total.values()) == 25, f"{sum(total.values())} checks ran, expected 25")
    return f"{total['PASS']} PASS, {total['WARN']} WARN, 0 FAIL"


@check("6 Walk-forward models reproduce the documented results")
def models():
    from src.models import churn_models as cm
    results, _ = cm.walk_forward(cm.load_data())
    expect(results["snapshot_date"].nunique() == 10, "expected 10 test snapshots")
    summary = results.groupby("model").agg(roc=("roc_auc", "mean"), p10=("precision_top10", "mean"))
    want = {"recency baseline": (0.674, 0.755), "logistic regression": (0.779, 0.835),
            "xgboost": (0.767, 0.813), "xgboost + month": (0.772, 0.836)}
    bad = []
    for name, (roc, p10) in want.items():
        got = summary.loc[name]
        if abs(got["roc"] - roc) > 0.002 or abs(got["p10"] - p10) > 0.002:
            bad.append(f"{name}: ROC-AUC {got['roc']:.3f}, precision {got['p10']:.3f}")
    expect(not bad, "differs from the documented results: " + "; ".join(bad))
    return "ROC-AUC 0.674 / 0.779 / 0.767 / 0.772 as documented"


@check("7 Final model trains, saves and scores the customers")
def final_model():
    import joblib
    from src.db import query
    from src.models import score, train_final
    from src.models.churn_models import load_data
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        train_final.OUT = Path(tmp) / "model.joblib"
        with contextlib.redirect_stdout(io.StringIO()):
            train_final.main()
        art = joblib.load(train_final.OUT)
    expect({"model", "features", "last_snapshot"} <= set(art), "model file is missing expected keys")
    p = art["model"].predict_proba(load_data().tail(5)[art["features"]])[:, 1]
    expect(((p >= 0) & (p <= 1)).all(), "probabilities outside 0..1")
    with contextlib.redirect_stdout(io.StringIO()):
        score.main()
    s = query("SELECT * FROM gold.customer_risk_scores")
    expect(len(s) == 3471, f"{len(s):,} scored customers, expected 3,471")
    top = s.loc[s["risk_rank"] == 1, "customer_id"].tolist()
    expect(top == [16498], f"rank 1 is {top}, expected [16498]")
    return f"3,471 customers scored, rank 1 is customer 16498, {s['risk_decile'].nunique()} deciles"


@check("8 API: starts a real server and calls every endpoint")
def api():
    import httpx
    base = "http://127.0.0.1:8765"
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1",
                             "--port", "8765"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        started = False
        for _ in range(40):
            try:
                started = httpx.get(base + "/health", timeout=2).status_code == 200
            except httpx.HTTPError:
                started = False
            if started:
                break
            time.sleep(1)
        expect(started, "server did not start within 40 seconds")
        health = httpx.get(base + "/health").json()
        expect(health["database"] == "ok", f"health: {health}")
        expect(health["model_file"] is True, "models/churn_logreg.joblib is missing (py -m src.models.train_final)")
        r = httpx.get(base + "/score/16498").json()
        expect(r["risk_rank"] == 1, f"/score/16498 returned {r}")
        expect(httpx.get(base + "/score/1").status_code == 404, "/score/1 should return 404")
        p = httpx.post(base + "/predict", json=SAMPLE_CUSTOMER)
        expect(p.status_code == 200 and 0 <= p.json()["risk_score"] <= 1, f"/predict returned {p.status_code} {p.text[:100]}")
        bad = httpx.post(base + "/predict", json={**SAMPLE_CUSTOMER, "recency_days": 300})
        expect(bad.status_code == 422, f"invalid input returned {bad.status_code}, expected 422")
        return "/health, /score, /predict and input validation all work"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


@check("9 Dashboard runs without errors")
def dashboard():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=120).run()
    expect(not at.exception, "; ".join(str(e.value) for e in at.exception)[:300])
    values = [str(m.value) for m in at.metric]
    return f"no errors, {len(values)} headline numbers: " + ", ".join(values)


@check("10 MLflow tracking logs the four model runs")
def mlflow_tracking():
    import mlflow
    from src.models import track_experiments as te
    previous = os.getcwd()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.chdir(tmp)
        try:
            te.TRACKING_URI = "sqlite:///" + (Path(tmp) / "mlflow.db").as_posix()
            with contextlib.redirect_stdout(io.StringIO()):
                te.main()
            runs = mlflow.search_runs(experiment_names=[te.EXPERIMENT])
        finally:
            os.chdir(previous)
    expect(len(runs) == 4, f"{len(runs)} runs logged, expected 4")
    roc = runs.loc[runs["tags.mlflow.runName"] == "logistic regression", "metrics.roc_auc"].iloc[0]
    expect(abs(roc - 0.779) < 0.002, f"logistic regression ROC-AUC {roc:.3f}")
    return f"4 runs logged, logistic regression ROC-AUC {roc:.3f}"


@check("11 Drift check")
def drift():
    from src.models import drift_check as dc
    from src.models.churn_models import load_data
    table = dc.run_check(load_data(), dc.load_scoring())
    expect(len(table) == 16, f"{len(table)} features checked, expected 16")
    expect(table["psi"].notna().all(), "some PSI values are missing")
    major = table.loc[table["status"] == "MAJOR", "feature"].tolist()
    return f"16 features checked, major shift: {major}"


@check("12 Repository hygiene: no secrets or large files tracked")
def hygiene():
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT).stdout
    files = [f for f in out.split("\n") if f]
    expect(files, "git ls-files returned nothing (not a git checkout?)")
    bad = [f for f in files if f == ".env" or f.startswith(("data/raw/", "models/"))
           or f.endswith((".dump", ".csv", ".xlsx"))]
    expect(not bad, f"files that should not be tracked: {bad}")
    password = os.environ.get("PGPASSWORD", "").encode()
    check_value = len(password) >= 4 and password.lower() != b"postgres"
    pattern = re.compile(rb"password=(?!os\.|\$|\{|\*|<)[A-Za-z0-9!@#$%^&*._~-]{4,}")
    leaks, big = [], []
    for f in files:
        path = ROOT / f
        if not path.is_file():
            continue
        if path.stat().st_size > 5_000_000:
            big.append(f)
            continue
        raw = path.read_bytes()
        if (check_value and password in raw) or pattern.search(raw):
            leaks.append(f)
    expect(not leaks, f"possible password in: {leaks}")
    expect(not big, f"files over 5 MB: {big}")
    return f"{len(files)} tracked files, no secrets found"


def notebook_check(path):
    @check(f"13 Notebook {path.name} runs top to bottom")
    def run_notebook():
        import nbformat
        from nbclient import NotebookClient
        nb = nbformat.read(path, as_version=4)
        NotebookClient(nb, timeout=1200, kernel_name="python3",
                       resources={"metadata": {"path": str(path.parent)}}).execute()
        return "no cell raised an error"
    return run_notebook


def main():
    checks = [packages, database, warehouse, features, quality, models, final_model,
              api, dashboard, mlflow_tracking, drift, hygiene]
    if "--notebooks" in sys.argv:
        checks += [notebook_check(p) for p in sorted((ROOT / "notebooks").glob("*.ipynb"))]
    print(f"Running {len(checks)} checks. The model checks take a few minutes.\n", flush=True)
    for run in checks:
        run()
    failed = [r for r in RESULTS if r[0] == "FAIL"]
    minutes = sum(r[3] for r in RESULTS) / 60
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} checks passed in {minutes:.1f} minutes.")
    for _, name, detail, _ in failed:
        print(f"FAILED: {name}: {detail}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()