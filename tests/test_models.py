"""Unit tests for src/models/churn_models.py. They use synthetic data and need no database."""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from src.models import churn_models as cm


def test_signed_log_preserves_sign_and_zero():
    out = cm.signed_log(np.array([-100.0, 0.0, 100.0]))
    assert out[0] < 0 and out[1] == 0 and out[2] > 0
    assert out[0] == -out[2]


def test_top_decile_perfect_ranking():
    y = np.array([1] * 10 + [0] * 90)
    recall, precision = cm.top_decile(y, y.astype(float))
    assert recall == 1.0 and precision == 1.0


def test_top_decile_small_known_case():
    # 10 customers, so the top 10% is exactly the one with the highest score
    y = np.array([1, 0, 1, 0, 0, 0, 0, 0, 0, 0])
    score = np.arange(10, 0, -1, dtype=float)
    recall, precision = cm.top_decile(y, score)
    assert recall == 0.5 and precision == 1.0


def test_top_decile_random_scores_are_near_the_base_rate():
    rng = np.random.default_rng(0)
    y = (rng.random(2000) < 0.5).astype(int)
    recall, precision = cm.top_decile(y, rng.random(2000))
    assert 0.35 < precision < 0.65


def _synthetic(n_snapshots=8, per=60):
    rng = np.random.default_rng(1)
    rows = []
    for i in range(n_snapshots):
        date = pd.Timestamp("2010-06-01") + pd.DateOffset(months=i)
        for c in range(per):
            row = {f: float(rng.integers(1, 10)) for f in cm.BASE_FEATURES}
            row["customer_key"] = c
            row["snapshot_date"] = date
            row["churned"] = int(row["recency_days"] > 5)
            rows.append(row)
    return pd.DataFrame(rows)


class _SpyModel:
    """Wraps a model and records the newest snapshot date it was trained on."""

    def __init__(self, inner, df, log):
        self.inner, self.df, self.log = inner, df, log

    def fit(self, X, y):
        self.log.append(self.df.loc[X.index, "snapshot_date"].max())
        self.inner.fit(X, y)
        return self

    def predict_proba(self, X):
        return self.inner.predict_proba(X)


def test_walk_forward_trains_only_on_known_outcomes(monkeypatch):
    df = _synthetic()
    newest_train = []
    monkeypatch.setattr(cm, "MODELS", [
        ("recency baseline", None, None),
        ("logistic regression", cm.BASE_FEATURES,
         lambda: _SpyModel(cm.logistic_model(), df, newest_train)),
    ])
    results, preds = cm.walk_forward(df)
    test_dates = sorted(pd.to_datetime(preds["snapshot_date"].unique()))
    assert len(test_dates) >= 1
    assert len(newest_train) == len(test_dates)
    for test_date, newest in zip(test_dates, newest_train):
        assert newest + pd.Timedelta(days=cm.HORIZON_DAYS) <= test_date
    assert set(results["model"]) == {"recency baseline", "logistic regression"}


def test_summarize_has_one_row_per_model_in_model_order():
    names = [m[0] for m in cm.MODELS]
    rows = [
        {"model": name, "pr_auc": 0.5, "roc_auc": 0.6, "precision_top10": 0.7,
         "recall_top10": 0.1, "brier": 0.2, "base_rate": 0.5}
        for name in names for _ in range(2)
    ]
    summary = cm.summarize(pd.DataFrame(rows))
    assert list(summary.index) == names
    assert (summary["lift_top10"] - 1.4).abs().max() < 1e-9
