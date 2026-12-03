"""Train the final churn model on all labeled snapshots and save it to models/."""
from pathlib import Path

import joblib

from src.models.churn_models import BASE_FEATURES, load_data, logistic_model

OUT = Path("models/churn_logreg.joblib")


def main():
    data = load_data()
    model = logistic_model().fit(data[BASE_FEATURES], data["churned"])
    OUT.parent.mkdir(exist_ok=True)
    joblib.dump({"model": model, "features": BASE_FEATURES,
                 "trained_on_rows": len(data),
                 "last_snapshot": str(data["snapshot_date"].max().date())}, OUT)
    print(f"Saved {OUT} (trained on {len(data):,} rows)")


if __name__ == "__main__":
    main()
