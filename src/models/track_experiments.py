"""Log the walk-forward churn model evaluation to MLflow (one run per model).

Run:  py -W ignore -m src.models.track_experiments
View: mlflow ui --backend-store-uri sqlite:///mlflow.db   (then open http://127.0.0.1:5000)
"""
import mlflow
import pandas as pd

from src.models import churn_models as cm

TRACKING_URI = "sqlite:///mlflow.db"
EXPERIMENT = "churn-walk-forward"
METRICS = ["roc_auc", "pr_auc", "precision_top10", "recall_top10", "brier", "base_rate"]
KEPT_PARAMS = ("n_estimators", "max_depth", "learning_rate", "subsample", "colsample_bytree", "max_iter")


def model_params(build):
    if build is None:
        return {}
    params = build().get_params()
    return {k.split("__")[-1]: v for k, v in params.items() if k.split("__")[-1] in KEPT_PARAMS}


def main():
    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)

    data = cm.load_data()
    results, _ = cm.walk_forward(data)
    latest = str(data["snapshot_date"].max().date())

    for name, features, build in cm.MODELS:
        rows = results[results["model"] == name].sort_values("snapshot_date")
        with mlflow.start_run(run_name=name):
            mlflow.log_params({
                "model": name,
                "n_features": len(features) if features else 0,
                "horizon_days": cm.HORIZON_DAYS,
                "min_train_snapshots": cm.MIN_TRAIN_SNAPSHOTS,
                "feature_rows": len(data),
                "latest_snapshot": latest,
                "test_snapshots": len(rows),
                **model_params(build),
            })
            for metric in METRICS:
                value = rows[metric].mean()
                if pd.notna(value):
                    mlflow.log_metric(metric, float(value))
            for step, value in enumerate(rows["roc_auc"]):
                mlflow.log_metric("roc_auc_by_snapshot", float(value), step=step)
            mlflow.log_text(rows.to_csv(index=False), "per_snapshot_results.csv")

    print(f"Logged {len(cm.MODELS)} runs to experiment '{EXPERIMENT}' ({TRACKING_URI})")
    print(cm.summarize(results).to_string())


if __name__ == "__main__":
    main()