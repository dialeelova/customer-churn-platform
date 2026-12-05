"""Unit tests for the PSI calculation in src/models/drift_check.py. No database needed."""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from src.models import drift_check as dc


def test_psi_of_identical_samples_is_zero():
    x = np.random.default_rng(0).normal(size=5000)
    assert dc.psi(x, x) < 1e-9


def test_psi_is_small_for_two_samples_of_the_same_distribution():
    rng = np.random.default_rng(2)
    assert dc.psi(rng.normal(size=5000), rng.normal(size=5000)) < dc.MODERATE


def test_psi_detects_a_shifted_distribution():
    rng = np.random.default_rng(1)
    assert dc.psi(rng.normal(0, 1, 5000), rng.normal(1.5, 1, 5000)) > dc.MAJOR


def test_psi_handles_a_binary_feature():
    ref = np.array([1] * 800 + [0] * 200)
    cur = np.array([1] * 200 + [0] * 800)
    assert dc.psi(ref, cur) > dc.MAJOR


def test_psi_of_a_constant_feature_is_zero():
    assert dc.psi(np.ones(100), np.ones(50)) == 0.0


def test_psi_ignores_missing_values():
    ref = pd.Series([1.0, 2.0, np.nan, 3.0] * 100)
    assert dc.psi(ref, ref) == 0.0


def test_status_thresholds():
    assert [dc.status(v) for v in (0.0, 0.1, 0.25)] == ["ok", "moderate", "MAJOR"]