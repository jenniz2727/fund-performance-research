"""Shared fixtures. All data here are SYNTHETIC and exist only to test the software."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def synthetic_factors() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    idx = pd.period_range("2015-01", periods=120, freq="M", name="month")
    return pd.DataFrame({
        "MKT_RF": rng.normal(0.008, 0.045, len(idx)),
        "SMB": rng.normal(0.001, 0.025, len(idx)),
        "HML": rng.normal(0.002, 0.03, len(idx)),
        "UMD": rng.normal(0.005, 0.04, len(idx)),
        "RF": np.full(len(idx), 0.002),
    }, index=idx)


@pytest.fixture
def synthetic_fund(synthetic_factors) -> tuple[pd.Series, dict]:
    """Fund generated from a known factor model: alpha 0.2%/month, betas (1.1, 0.3, -0.4, 0.2)."""
    rng = np.random.default_rng(7)
    true = {"const": 0.002, "MKT_RF": 1.1, "SMB": 0.3, "HML": -0.4, "UMD": 0.2}
    f = synthetic_factors
    r = (f["RF"] + true["const"] + true["MKT_RF"] * f["MKT_RF"] + true["SMB"] * f["SMB"]
         + true["HML"] * f["HML"] + true["UMD"] * f["UMD"] + rng.normal(0, 0.004, len(f)))
    return r.rename("FAKE"), true
