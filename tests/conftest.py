"""Skip API tests whose dependencies (database, model file) are not available."""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest


def _db_up():
    try:
        from sqlalchemy import text
        from src.db import get_engine
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def pytest_collection_modifyitems(config, items):
    model_file = Path(__file__).resolve().parents[1] / "models" / "churn_logreg.joblib"
    db = _db_up()
    for item in items:
        if item.name.startswith("test_score") and not db:
            item.add_marker(pytest.mark.skip(reason="database not available"))
        if item.name in ("test_predict_returns_probability", "test_predict_handles_missing_gap") and not model_file.exists():
            item.add_marker(pytest.mark.skip(reason="models/churn_logreg.joblib not found"))



