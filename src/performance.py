"""Historical performance metrics and research-window selection.

Conventions (all inputs are *monthly decimal* returns):

* Annualized arithmetic return = 12 x mean monthly return.
* CAGR (geometric)            = (prod(1 + r))^(12 / n) - 1.
  The two differ: the arithmetic mean is always >= the geometric mean (volatility drag).
* Annualized volatility        = monthly standard deviation x sqrt(12)  (sample std, ddof=1).
* Sharpe ratio                 = 12 x mean(r - rf) / (std(r - rf) x sqrt(12)).
* Maximum drawdown             = min over t of (wealth_t / running peak_t - 1).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import load_settings, path

MONTHS_PER_YEAR = 12


# ----------------------------------------------------------------------------- loading
def _read_monthly_csv(file) -> pd.DataFrame:
    df = pd.read_csv(file, index_col=0)
    df.index = pd.PeriodIndex(df.index.astype(str), freq="M", name="month")
    return df.sort_index()


def load_factors() -> pd.DataFrame:
    return _read_monthly_csv(path("processed") / "factors_monthly.csv")


def load_fund_returns() -> pd.DataFrame:
    return _read_monthly_csv(path("processed") / "fund_returns_monthly.csv")


# ----------------------------------------------------------------------------- window
@dataclass(frozen=True)
class ResearchWindow:
    start: pd.Period
    end: pd.Period
    months: int
    funds_excluded: tuple[str, ...] = ()

    def slice(self, df: pd.DataFrame | pd.Series):
        return df.loc[self.start:self.end]

    def label(self) -> str:
        return f"{self.start} to {self.end} ({self.months} months)"


def select_window(
    returns: pd.DataFrame, factors: pd.DataFrame, n_months: int | None = None
) -> ResearchWindow:
    """Latest common ``n_months`` completed months for which every fund AND the factors exist.

    The end month is *data-determined*: the latest month where all funds have a return and the
    Fama-French factors are published. Funds that do not have a full ``n_months`` history inside
    the window are reported in ``funds_excluded`` (their gaps are never filled).
    """
    n = n_months or load_settings()["analysis"]["window_months"]
    factor_months = factors.dropna(how="any").index
    complete = returns.notna().all(axis=1)
    common = returns.index[complete].intersection(factor_months)
    if len(common) == 0:
        raise ValueError("No month has returns for every fund and published factors.")
    end = common.max()
    start = end - (n - 1)
    in_window = returns.loc[start:end]
    excluded = tuple(c for c in returns.columns if in_window[c].notna().sum() < n)
    if len(in_window) < n:
        raise ValueError(f"Only {len(in_window)} months available before {end}; need {n}.")
    return ResearchWindow(start=start, end=end, months=n, funds_excluded=excluded)


# ----------------------------------------------------------------------------- metrics
def annualized_arithmetic(r: pd.Series) -> float:
    return float(r.mean() * MONTHS_PER_YEAR)


def cagr(r: pd.Series) -> float:
    n = r.count()
    return float((1.0 + r).prod() ** (MONTHS_PER_YEAR / n) - 1.0)


def cumulative_return(r: pd.Series) -> float:
    return float((1.0 + r).prod() - 1.0)


def annualized_volatility(r: pd.Series) -> float:
    return float(r.std(ddof=1) * np.sqrt(MONTHS_PER_YEAR))


def sharpe_ratio(r: pd.Series, rf: pd.Series) -> float:
    ex = (r - rf).dropna()
    sd = ex.std(ddof=1)
    return float(ex.mean() * MONTHS_PER_YEAR / (sd * np.sqrt(MONTHS_PER_YEAR))) if sd > 0 else np.nan


def wealth_index(r: pd.Series, start_value: float = 1.0) -> pd.Series:
    return start_value * (1.0 + r).cumprod()


def drawdown_series(r: pd.Series) -> pd.Series:
    w = wealth_index(r)
    # include the starting value 1.0 as the first peak so an immediate loss counts
    peak = np.maximum.accumulate(np.concatenate([[1.0], w.values]))[1:]
    return pd.Series(w.values / peak - 1.0, index=r.index)


def max_drawdown(r: pd.Series) -> float:
    return float(drawdown_series(r).min())


def tracking_error(r: pd.Series, bench: pd.Series) -> float:
    return float((r - bench).std(ddof=1) * np.sqrt(MONTHS_PER_YEAR))


def performance_table(
    returns: pd.DataFrame, factors: pd.DataFrame, window: ResearchWindow,
    benchmark: str | None = None,
) -> pd.DataFrame:
    """One row per fund with every metric required in spec section 5."""
    benchmark = benchmark or load_settings()["analysis"]["benchmark_ticker"]
    r_w = window.slice(returns)
    rf = window.slice(factors["RF"])
    bench = r_w[benchmark] if benchmark in r_w else None
    rows = []
    for t in r_w.columns:
        r = r_w[t].dropna()
        row = {
            "ticker": t,
            "n_months": int(r.count()),
            "avg_monthly_return": float(r.mean()),
            "annualized_arithmetic_return": annualized_arithmetic(r),
            "cagr": cagr(r),
            "cumulative_return": cumulative_return(r),
            "annualized_volatility": annualized_volatility(r),
            "sharpe_ratio": sharpe_ratio(r, rf.loc[r.index]),
            "max_drawdown": max_drawdown(r),
        }
        if bench is not None:
            row["cagr_minus_benchmark"] = row["cagr"] - cagr(bench)
            row["arith_minus_benchmark"] = row["annualized_arithmetic_return"] - annualized_arithmetic(bench)
            row["tracking_error_vs_benchmark"] = tracking_error(r, bench.loc[r.index]) if t != benchmark else 0.0
            row["correlation_with_benchmark"] = float(r.corr(bench.loc[r.index]))
        rows.append(row)
    return pd.DataFrame(rows).set_index("ticker")


def cumulative_wealth(returns: pd.DataFrame, start: pd.Period, end: pd.Period) -> pd.DataFrame:
    """Growth of $1 for each fund between start and end (NaN where a fund has no data)."""
    r = returns.loc[start:end]
    return (1.0 + r).cumprod()
