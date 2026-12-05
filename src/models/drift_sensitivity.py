"""Follow-up drift checks for the latest scoring snapshot.

1. PSI against the newest labeled snapshot and against the same season one year earlier,
   not just all training rows (separates the ageing of the customer base from a real
   change in behavior).
2. Share of scored customers outside the training range, per feature.
3. How much the risk ranking changes if tenure_days is capped at the training maximum.

Run:  py -W ignore -m src.models.drift_sensitivity
"""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from src.models.churn_models import BASE_FEATURES, load_data
from src.models.drift_check import load_scoring, psi

MODEL_PATH = Path("models/churn_logreg.joblib")


def share_outside_range(train, scoring, feature):
    values = scoring[feature].dropna()
    if values.empty:
        return np.nan
    return float(((values > train[feature].max()) | (values < train[feature].min())).mean())


def ranking_change(model, scoring, features, cap_feature, cap_value, top_frac=0.10):
    """Compare risk scores with and without capping one feature at a training maximum."""
    X = scoring[features].copy()
    before = model.predict_proba(X)[:, 1]
    X[cap_feature] = X[cap_feature].clip(upper=cap_value)
    after = model.predict_proba(X)[:, 1]
    k = max(1, int(len(before) * top_frac))

    def top(v):
        return set(np.argsort(-v)[:k])

    return {
        "spearman": float(spearmanr(before, after)[0]),
        "top10_overlap": len(top(before) & top(after)) / k,
        "mean_score_change": float((after - before).mean()),
    }


def same_season_snapshot(train, scoring_date):
    """Training snapshot closest to the scoring date one year earlier."""
    target = scoring_date - pd.DateOffset(years=1)
    dates = pd.Series(train["snapshot_date"].unique())
    nearest = dates.iloc[(dates - target).abs().argmin()]
    return train[train["snapshot_date"] == nearest]


def main():
    train, scoring = load_data(), load_scoring()
    latest = train[train["snapshot_date"] == train["snapshot_date"].max()]
    season = same_season_snapshot(train, pd.Timestamp(scoring["snapshot_date"].max()))
    print(f"Newest labeled snapshot: {latest['snapshot_date'].max().date()} ({len(latest):,} rows). "
          f"Same season last year: {season['snapshot_date'].max().date()} ({len(season):,} rows). "
          f"Scored now: {len(scoring):,}.\n")

    table = pd.DataFrame({
        "feature": BASE_FEATURES,
        "psi_all_training": [round(psi(train[f], scoring[f]), 3) for f in BASE_FEATURES],
        "psi_newest": [round(psi(latest[f], scoring[f]), 3) for f in BASE_FEATURES],
        "psi_same_season": [round(psi(season[f], scoring[f]), 3) for f in BASE_FEATURES],
        "outside_train_range": [round(share_outside_range(train, scoring, f), 3) for f in BASE_FEATURES],
    })
    print(table.to_string(index=False))

    if not MODEL_PATH.exists():
        print("\nModel file not found. Run py -m src.models.train_final to enable the tenure-cap check.")
        return
    artifact = joblib.load(MODEL_PATH)
    cap = train["tenure_days"].max()
    change = ranking_change(artifact["model"], scoring, artifact["features"], "tenure_days", cap)
    print(f"\nCapping tenure_days at the training maximum ({cap:.0f} days):")
    print(f"  rank correlation {change['spearman']:.4f}, top-10% overlap {change['top10_overlap']:.3f}, "
          f"mean score change {change['mean_score_change']:+.4f}")


if __name__ == "__main__":
    main()