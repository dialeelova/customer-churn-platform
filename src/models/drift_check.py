"""Drift check: does the data we score today look like the data the model was trained on?

Compares every model feature in gold.churn_scoring (the customers scored now) with
gold.churn_features (all labeled training snapshots) using the population stability
index (PSI). Rule of thumb: below 0.10 stable, 0.10 to 0.25 moderate shift, above 0.25
major shift. The typical_month and max_month columns show how much each feature moves
between consecutive monthly training snapshots, so a shift can be judged against
ordinary month-to-month and seasonal variation.

Run:  py -W ignore -m src.models.drift_check
"""
from pathlib import Path

import numpy as np
import pandas as pd

from src.db import query
from src.models.churn_models import BASE_FEATURES, load_data

MODERATE, MAJOR = 0.10, 0.25
MAX_LEVELS = 10
EPS = 1e-4
REPORT = Path("docs/drift_report.md")


def psi(ref, cur, bins=10):
    """Population stability index of cur against ref. Missing values are ignored."""
    ref = pd.Series(ref).dropna().astype(float)
    cur = pd.Series(cur).dropna().astype(float)
    if len(ref) == 0 or len(cur) == 0:
        return np.nan
    if ref.nunique() <= MAX_LEVELS:
        levels = sorted(set(ref.unique()) | set(cur.unique()))
        p = np.array([(ref == v).mean() for v in levels])
        q = np.array([(cur == v).mean() for v in levels])
    else:
        edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
        inner = edges[1:-1]
        p = np.bincount(np.searchsorted(inner, ref.to_numpy(), side="right"), minlength=len(inner) + 1) / len(ref)
        q = np.bincount(np.searchsorted(inner, cur.to_numpy(), side="right"), minlength=len(inner) + 1) / len(cur)
    p, q = np.clip(p, EPS, None), np.clip(q, EPS, None)
    return float(np.sum((q - p) * np.log(q / p)))


def status(value):
    if value >= MAJOR:
        return "MAJOR"
    return "moderate" if value >= MODERATE else "ok"


def monthly_psi(df, feature):
    """Median and maximum PSI between each snapshot and the one before it."""
    snaps = sorted(df["snapshot_date"].unique())
    values = [
        psi(df.loc[df["snapshot_date"] == a, feature], df.loc[df["snapshot_date"] == b, feature])
        for a, b in zip(snaps[:-1], snaps[1:])
    ]
    return float(np.nanmedian(values)), float(np.nanmax(values))


def load_scoring():
    scoring = query("SELECT * FROM gold.churn_scoring")
    scoring["has_gap"] = (scoring["avg_gap_days"] >= 0).astype(int)
    scoring["avg_gap_days"] = scoring["avg_gap_days"].where(scoring["avg_gap_days"] >= 0)
    return scoring


def run_check(train, scoring):
    rows = []
    for feature in BASE_FEATURES:
        value = psi(train[feature], scoring[feature])
        typical, worst = monthly_psi(train, feature)
        rows.append({
            "feature": feature, "psi": round(value, 3), "status": status(value),
            "typical_month": round(typical, 3), "max_month": round(worst, 3),
            "mean_train": round(float(train[feature].mean()), 2),
            "mean_now": round(float(scoring[feature].mean()), 2),
            "missing_train": round(float(train[feature].isna().mean()), 3),
            "missing_now": round(float(scoring[feature].isna().mean()), 3),
        })
    return pd.DataFrame(rows).sort_values("psi", ascending=False).reset_index(drop=True)


def to_markdown(table):
    cols = list(table.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, row in table.iterrows():
        lines.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return "\n".join(lines)


def main():
    train, scoring = load_data(), load_scoring()
    table = run_check(train, scoring)
    major = int((table["status"] == "MAJOR").sum())
    moderate = int((table["status"] == "moderate").sum())

    print(f"Reference: {len(train):,} labeled training rows. Scored now: {len(scoring):,} customers.")
    print(table.to_string(index=False))
    print(f"\n{major} features with major shift (PSI >= {MAJOR}), {moderate} moderate (>= {MODERATE}).")

    REPORT.write_text("\n".join([
        "# Drift check",
        "",
        f"Reference: {len(train):,} labeled training rows (snapshots {train['snapshot_date'].min().date()} "
        f"to {train['snapshot_date'].max().date()}).",
        f"Scored now: {len(scoring):,} customers at snapshot {scoring['snapshot_date'].max()}.",
        "",
        f"PSI below {MODERATE} is stable, {MODERATE} to {MAJOR} is a moderate shift, above {MAJOR} is a major shift. "
        "typical_month and max_month are the median and maximum PSI between consecutive training snapshots.",
        "",
        to_markdown(table),
        "",
        "Caveat: the training data has only one December (2010), so seasonal shifts in the scoring snapshot are still possible. "
        "A feature is only a concern if its PSI is well above max_month.",
        "",
    ]), encoding="utf-8")
    print(f"Report written to {REPORT}")


if __name__ == "__main__":
    main()
