import numpy as np
import pandas as pd
import pytest

from src import factor_models as fm
from src import return_attribution as ra


def test_ffc_recovers_known_parameters(synthetic_fund, synthetic_factors):
    r, true = synthetic_fund
    res = fm.run_regression(r, synthetic_factors, "FFC", ticker="FAKE")
    for k, v in true.items():
        assert res.params[k] == pytest.approx(v, abs=0.03 if k != "const" else 0.001)
    assert res.alpha_annual == pytest.approx(12 * res.alpha_monthly)
    assert res.nobs == 120
    assert res.rsquared > 0.95
    lo, hi = res.conf_int.loc["MKT_RF"]
    assert lo < 1.1 < hi


def test_capm_alpha_absorbs_omitted_factors(synthetic_fund, synthetic_factors):
    """CAPM alpha differs from FFC alpha when the fund has style exposures (lecture point)."""
    r, _ = synthetic_fund
    capm = fm.run_regression(r, synthetic_factors, "CAPM")
    ffc = fm.run_regression(r, synthetic_factors, "FFC")
    assert abs(capm.alpha_monthly - ffc.alpha_monthly) > 1e-4


def test_hac_differs_from_classical_with_autocorrelated_errors(synthetic_factors):
    rng = np.random.default_rng(1)
    e = np.zeros(len(synthetic_factors))
    for i in range(1, len(e)):
        e[i] = 0.8 * e[i - 1] + rng.normal(0, 0.01)
    r = synthetic_factors["RF"] + synthetic_factors["MKT_RF"] + e
    res = fm.run_regression(pd.Series(r, index=synthetic_factors.index), synthetic_factors, "CAPM")
    assert res.bse_hac["const"] != pytest.approx(res.bse["const"], rel=0.05)


def test_newey_west_rule_for_60_months():
    assert fm.newey_west_lags(60) == 3


def test_rank_deficiency_detected(synthetic_factors):
    f = synthetic_factors.copy()
    f["SMB"] = f["MKT_RF"] * 2  # perfectly collinear
    with pytest.raises(np.linalg.LinAlgError):
        fm.run_regression(f["MKT_RF"] + f["RF"], f, "FF3")


def test_interpretation_never_calls_insignificant_alpha_skill(synthetic_factors):
    rng = np.random.default_rng(3)
    r = synthetic_factors["RF"] + synthetic_factors["MKT_RF"] + rng.normal(0, 0.03, len(synthetic_factors))
    res = fm.run_regression(r, synthetic_factors, "CAPM")
    if res.pvalues["const"] > 0.05 and res.pvalues_hac["const"] > 0.05:
        assert fm.interpret_alpha(res) == "Not statistically distinguishable from zero"


def test_attribution_reconciles_exactly(synthetic_fund, synthetic_factors):
    r, _ = synthetic_fund
    res = fm.run_regression(r, synthetic_factors, "FFC", ticker="FAKE")
    a = ra.attribute(res, synthetic_factors["RF"])
    total = a["risk_free"] + sum(a[f"contrib_{f}"] for f in fm.MODELS["FFC"]) + a["alpha"]
    assert total == pytest.approx(12 * r.mean(), abs=1e-12)
    assert abs(a["reconciliation_error"]) < 1e-12


def test_rolling_alpha_shape(synthetic_fund, synthetic_factors):
    r, _ = synthetic_fund
    roll = fm.rolling_alpha(r, synthetic_factors, window=36)
    assert len(roll) == 120 - 36 + 1
    assert (roll["ci_low"] <= roll["alpha_annual"]).all()
