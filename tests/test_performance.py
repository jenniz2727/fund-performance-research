import numpy as np
import pandas as pd
import pytest

from src import performance as pf
from src.data_collection import compute_daily_total_returns, compute_monthly_total_returns


def test_cagr_and_cumulative_known_series():
    # +10% then -10% per month: cumulative = 1.1 * 0.9 - 1 = -1%
    r = pd.Series([0.10, -0.10])
    assert pf.cumulative_return(r) == pytest.approx(-0.01)
    assert pf.cagr(r) == pytest.approx(0.99 ** 6 - 1)
    # arithmetic annualized is 0 even though wealth fell: arithmetic != geometric
    assert pf.annualized_arithmetic(r) == pytest.approx(0.0)


def test_constant_return_cagr_equals_compounded_monthly():
    r = pd.Series([0.01] * 60)
    assert pf.cagr(r) == pytest.approx(1.01 ** 12 - 1)
    assert pf.annualized_volatility(r) == pytest.approx(0.0)


def test_max_drawdown_known_path():
    # wealth: 1.0 -> 1.2 -> 0.9 -> 1.08 ; peak 1.2, trough 0.9 => -25%
    r = pd.Series([0.2, -0.25, 0.2])
    assert pf.max_drawdown(r) == pytest.approx(-0.25)


def test_max_drawdown_immediate_loss_counts():
    assert pf.max_drawdown(pd.Series([-0.1, 0.05])) == pytest.approx(-0.1)


def test_sharpe_ratio_formula():
    r = pd.Series([0.02, 0.00, 0.01, 0.03])
    rf = pd.Series([0.001] * 4)
    ex = r - rf
    expected = ex.mean() * 12 / (ex.std(ddof=1) * np.sqrt(12))
    assert pf.sharpe_ratio(r, rf) == pytest.approx(expected)


def _toy_history():
    idx = pd.to_datetime(["2020-01-30", "2020-01-31", "2020-02-03", "2020-02-28", "2020-03-02"])
    return pd.DataFrame({
        "Close": [10.0, 10.0, 9.5, 10.0, 10.0],
        "Adj Close": [9.5, 9.5, 9.5, 10.0, 10.0],
        "Dividends": [0.0, 0.0, 0.5, 0.0, 0.0],   # distribution on ex-date: price falls by 0.5
        "Capital Gains": [0.0] * 5,
    }, index=idx)


def test_total_return_reinvests_distribution():
    tr = compute_daily_total_returns(_toy_history())
    # On the ex-date price drops 10 -> 9.5 but 0.5 is paid: total return = 0
    assert tr.loc["2020-02-03"] == pytest.approx(0.0)
    assert tr.loc["2020-02-28"] == pytest.approx(10.0 / 9.5 - 1)


def test_monthly_returns_drop_inception_and_incomplete_month():
    m = compute_monthly_total_returns(_toy_history(), as_of=pd.Timestamp("2020-03-15"))
    assert list(m.index.astype(str)) == ["2020-02"]  # Jan = inception month, Mar = incomplete
    assert m["total_return"].iloc[0] == pytest.approx(10.0 / 9.5 - 1)


def test_select_window_uses_latest_common_month(synthetic_factors):
    idx = synthetic_factors.index
    rets = pd.DataFrame({"A": 0.01, "B": 0.01}, index=idx.append(pd.PeriodIndex(["2025-01"], freq="M")))
    rets.loc[idx[-1], "B"] = np.nan  # B missing the last factor month -> window ends one month earlier
    w = pf.select_window(rets, synthetic_factors, n_months=60)
    assert w.end == idx[-2]
    assert w.start == idx[-2] - 59
    assert w.funds_excluded == ()


def test_select_window_flags_short_history(synthetic_factors):
    rets = pd.DataFrame({"A": 0.01, "B": np.nan}, index=synthetic_factors.index)
    rets.loc[synthetic_factors.index[-30:], "B"] = 0.01
    w = pf.select_window(rets, synthetic_factors, n_months=60)
    assert w.funds_excluded == ("B",)
