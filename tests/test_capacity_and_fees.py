import numpy as np
import pandas as pd
import pytest

from src import fee_analysis as fa
from src import fund_capacity as fc
from src.factor_models import MODELS


def _panel(synthetic_factors, a=0.003, b_per_bn=0.0, tna_path=None, noise=0.002, seed=0):
    """Synthetic fund panel: excess = a + MKT - b * TNA_lag(bn) + noise."""
    rng = np.random.default_rng(seed)
    f = synthetic_factors
    n = len(f)
    tna = tna_path if tna_path is not None else np.linspace(1e9, 10e9, n)
    df = pd.DataFrame(index=f.index)
    df["ticker"] = "FAKE"
    df["tna"] = tna
    df["tna_lag"] = df["tna"].shift(1)
    for c in MODELS["FFC"] + ["RF"]:
        df[c] = f[c]
    df["excess"] = a + f["MKT_RF"] - b_per_bn * df["tna_lag"] / 1e9 + rng.normal(0, noise, n)
    return df


def test_large_aum_without_drs_is_insufficient_not_oversized(synthetic_factors):
    p = _panel(synthetic_factors, tna_path=np.linspace(400e9, 500e9, len(synthetic_factors)))
    out = fc.scale_regression(p)
    assert out["classification"] == fc.CLASS_INSUFFICIENT
    assert np.isnan(out["equilibrium_aum_usd"])


def test_too_few_observations_is_insufficient(synthetic_factors):
    p = _panel(synthetic_factors).iloc[:20]
    assert fc.scale_regression(p)["classification"] == fc.CLASS_INSUFFICIENT


def test_strong_drs_gives_equilibrium_and_oversized(synthetic_factors):
    # a = 0.5%/month, b = 0.1%/month per $1bn -> AUM* = $5bn; fund ends at $10bn
    p = _panel(synthetic_factors, a=0.005, b_per_bn=0.001, noise=0.0005)
    out = fc.scale_regression(p)
    assert out["equilibrium_aum_usd"] == pytest.approx(5e9, rel=0.15)
    assert out["classification"] == fc.CLASS_OVERSIZED
    assert out["equilibrium_ci_low_usd"] < out["equilibrium_aum_usd"] < out["equilibrium_ci_high_usd"]


def test_tna_reconstruction_matches_when_flows_consistent():
    months = pd.period_range("2026-01", "2026-06", freq="M")
    r = pd.Series([0.01, 0.02, -0.01, 0.03, 0.00, 0.01], index=months)
    sales = pd.Series(5.0, index=months)
    red = pd.Series(2.0, index=months)
    tna = [100.0]
    for m in months[1:]:
        tna.append(tna[-1] * (1 + r[m]) + sales[m] - red[m])
    qa = pd.DataFrame({"month": [months[0], months[3]], "net_assets": [tna[0], tna[3]]})
    mo = pd.DataFrame({"month": months, "nport_class_return": r.values, "sales": sales.values,
                       "redemption": red.values})
    out = fc.reconstruct_monthly_tna(qa, mo, r)
    err = out.attrs["reconstruction_errors"]
    assert err["relative_error"].abs().max() < 1e-12
    assert out.loc[months[1], "tna"] == pytest.approx(tna[1])
    assert out.loc[months[3], "source"] == "reported"


def test_cost_projection():
    p = fa.cost_projection(0.0075, amount=10_000, years=10, annual_return=0.05)
    assert p["first_year_cost"] == pytest.approx(75.0)
    expected = 10_000 * (1.05 ** 10 - (1.05 - 0.0075) ** 10)
    assert p["cumulative_fee_drag"] == pytest.approx(expected)


def test_gross_alpha_is_net_plus_fee_not_double_counted():
    expenses = pd.DataFrame({"category": ["active"], "expense_ratio": [0.007], "management_fee": [np.nan],
                             "turnover": [np.nan], "expense_source": ["test"]}, index=["X"])
    summary = pd.DataFrame({"ticker": ["X"], "model": ["FFC"], "alpha_annual": [-0.004], "alpha_p_hac": [0.5]})
    t = fa.fee_value_table(expenses, summary)
    assert t.loc["X", "net_alpha_ffc"] == pytest.approx(-0.004)
    assert t.loc["X", "approx_gross_alpha_ffc"] == pytest.approx(0.003)
