"""Asset-pricing regressions: CAPM, Fama-French 3-factor and Fama-French-Carhart 4-factor.

    r_i,t - rf_t = alpha + sum_k beta_k * f_k,t + e_t           (OLS, monthly data)

* Baseline inference uses classical (homoskedastic, uncorrelated) OLS standard errors.
* Robustness inference uses Newey-West HAC standard errors (heteroskedasticity- and
  autocorrelation-consistent), lag length floor(4 (T/100)^(2/9)) unless set in settings.yaml.
* Annualized alpha = 12 x monthly alpha (arithmetic, consistent with the return attribution).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.regression.rolling import RollingOLS

from .config import load_settings

MODELS: dict[str, list[str]] = {
    "CAPM": ["MKT_RF"],
    "FF3": ["MKT_RF", "SMB", "HML"],
    "FFC": ["MKT_RF", "SMB", "HML", "UMD"],
}
FACTOR_LABELS = {"MKT_RF": "Market (MKT-RF)", "SMB": "Size (SMB)", "HML": "Value (HML)",
                 "UMD": "Momentum (UMD)", "const": "Alpha"}


def newey_west_lags(n_obs: int) -> int:
    """Newey-West (1994) plug-in rule: floor(4 * (T/100)^(2/9))."""
    configured = load_settings()["analysis"].get("hac_maxlags")
    if configured is not None:
        return int(configured)
    return int(np.floor(4.0 * (n_obs / 100.0) ** (2.0 / 9.0)))


@dataclass
class RegressionResult:
    ticker: str
    model: str
    nobs: int
    params: pd.Series
    bse: pd.Series
    tvalues: pd.Series
    pvalues: pd.Series
    conf_int: pd.DataFrame
    bse_hac: pd.Series
    tvalues_hac: pd.Series
    pvalues_hac: pd.Series
    conf_int_hac: pd.DataFrame
    rsquared: float
    rsquared_adj: float
    condition_number: float
    full_rank: bool
    hac_lags: int
    resid: pd.Series = field(repr=False)
    excess_return: pd.Series = field(repr=False)
    factor_data: pd.DataFrame = field(repr=False)

    @property
    def alpha_monthly(self) -> float:
        return float(self.params["const"])

    @property
    def alpha_annual(self) -> float:
        return 12.0 * self.alpha_monthly


def run_regression(
    fund_returns: pd.Series, factors: pd.DataFrame, model: str, ticker: str = "",
    hac_lags: int | None = None,
) -> RegressionResult:
    """Estimate one factor model for one fund on the overlapping months (no gap filling)."""
    cols = MODELS[model]
    data = pd.concat([fund_returns.rename("r"), factors[cols + ["RF"]]], axis=1, join="inner").dropna()
    y = data["r"] - data["RF"]
    X = sm.add_constant(data[cols], has_constant="add")
    n, k = X.shape
    if n <= k + 1:
        raise ValueError(f"{ticker} {model}: only {n} observations for {k} parameters")
    full_rank = bool(np.linalg.matrix_rank(X.values) == k)
    if not full_rank:
        raise np.linalg.LinAlgError(f"{ticker} {model}: regressor matrix is rank deficient")

    lags = hac_lags if hac_lags is not None else newey_west_lags(n)
    ols = sm.OLS(y, X).fit()
    hac = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": lags, "use_correction": True},
                           use_t=True)
    ci = ols.conf_int(alpha=0.05)
    ci.columns = ["low", "high"]
    ci_hac = hac.conf_int(alpha=0.05)
    ci_hac.columns = ["low", "high"]
    return RegressionResult(
        ticker=ticker, model=model, nobs=int(n),
        params=ols.params, bse=ols.bse, tvalues=ols.tvalues, pvalues=ols.pvalues, conf_int=ci,
        bse_hac=hac.bse, tvalues_hac=hac.tvalues, pvalues_hac=hac.pvalues, conf_int_hac=ci_hac,
        rsquared=float(ols.rsquared), rsquared_adj=float(ols.rsquared_adj),
        condition_number=float(np.linalg.cond(X.values)), full_rank=full_rank, hac_lags=lags,
        resid=ols.resid, excess_return=y, factor_data=data[cols],
    )


def interpret_alpha(res: RegressionResult, level: float | None = None) -> str:
    """Plain-English significance label. Insignificant alpha is never called 'skill'."""
    level = level or load_settings()["analysis"]["significance_level"]
    a = res.alpha_monthly
    p_c, p_h = float(res.pvalues["const"]), float(res.pvalues_hac["const"])
    sign = "positive" if a > 0 else "negative"
    if p_c < level and p_h < level:
        return f"Significantly {sign} (classical and HAC p < {level:g})"
    if p_c < level or p_h < level:
        which = "classical" if p_c < level else "HAC"
        return f"{sign.capitalize()}, significant under {which} SE only (fragile)"
    return "Not statistically distinguishable from zero"


def run_all_models(
    returns: pd.DataFrame, factors: pd.DataFrame, start: pd.Period, end: pd.Period,
    tickers: list[str] | None = None,
) -> dict[tuple[str, str], RegressionResult]:
    tickers = tickers or list(returns.columns)
    out: dict[tuple[str, str], RegressionResult] = {}
    r = returns.loc[start:end]
    f = factors.loc[start:end]
    for t in tickers:
        for m in MODELS:
            out[(t, m)] = run_regression(r[t], f, m, ticker=t)
    return out


def coefficients_table(results: dict[tuple[str, str], RegressionResult]) -> pd.DataFrame:
    """Tidy table: one row per fund x model x term with classical and HAC inference."""
    rows = []
    for (t, m), res in results.items():
        for term in res.params.index:
            scale = 12.0 if term == "const" else 1.0  # alpha reported annualized; betas as-is
            rows.append({
                "ticker": t, "model": m, "term": "alpha" if term == "const" else term,
                "coef_monthly": float(res.params[term]) if term == "const" else np.nan,
                "coef": float(res.params[term]) * scale,
                "se": float(res.bse[term]) * scale,
                "t": float(res.tvalues[term]), "p": float(res.pvalues[term]),
                "ci_low": float(res.conf_int.loc[term, "low"]) * scale,
                "ci_high": float(res.conf_int.loc[term, "high"]) * scale,
                "se_hac": float(res.bse_hac[term]) * scale,
                "t_hac": float(res.tvalues_hac[term]), "p_hac": float(res.pvalues_hac[term]),
                "ci_low_hac": float(res.conf_int_hac.loc[term, "low"]) * scale,
                "ci_high_hac": float(res.conf_int_hac.loc[term, "high"]) * scale,
            })
    return pd.DataFrame(rows)


def model_summary_table(results: dict[tuple[str, str], RegressionResult]) -> pd.DataFrame:
    """One row per fund x model: alpha inference, betas, fit statistics, interpretation."""
    level = load_settings()["analysis"]["significance_level"]
    rows = []
    for (t, m), res in results.items():
        row = {
            "ticker": t, "model": m, "nobs": res.nobs,
            "alpha_monthly": res.alpha_monthly, "alpha_annual": res.alpha_annual,
            "alpha_se_annual": 12 * float(res.bse["const"]),
            "alpha_t": float(res.tvalues["const"]), "alpha_p": float(res.pvalues["const"]),
            "alpha_ci_low_annual": 12 * float(res.conf_int.loc["const", "low"]),
            "alpha_ci_high_annual": 12 * float(res.conf_int.loc["const", "high"]),
            "alpha_t_hac": float(res.tvalues_hac["const"]), "alpha_p_hac": float(res.pvalues_hac["const"]),
            "alpha_ci_low_annual_hac": 12 * float(res.conf_int_hac.loc["const", "low"]),
            "alpha_ci_high_annual_hac": 12 * float(res.conf_int_hac.loc["const", "high"]),
            "alpha_significant": bool(res.pvalues["const"] < level),
            "alpha_significant_hac": bool(res.pvalues_hac["const"] < level),
            "interpretation": interpret_alpha(res, level),
            "r_squared": res.rsquared, "adj_r_squared": res.rsquared_adj,
            "residual_vol_annual": float(res.resid.std(ddof=len(res.params)) * np.sqrt(12)),
            "condition_number": res.condition_number, "hac_lags": res.hac_lags,
        }
        for fac in MODELS["FFC"]:
            row[f"beta_{fac}"] = float(res.params[fac]) if fac in res.params else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def rolling_alpha(
    fund_returns: pd.Series, factors: pd.DataFrame, window: int = 36, model: str = "FFC"
) -> pd.DataFrame:
    """Rolling-window annualized alpha with a classical 95% confidence band."""
    cols = MODELS[model]
    data = pd.concat([fund_returns.rename("r"), factors[cols + ["RF"]]], axis=1, join="inner").dropna()
    if len(data) < window:
        return pd.DataFrame(columns=["alpha_annual", "ci_low", "ci_high"])
    y = data["r"] - data["RF"]
    X = sm.add_constant(data[cols], has_constant="add")
    roll = RollingOLS(y, X, window=window).fit()
    a = roll.params["const"] * 12
    se = roll.bse["const"] * 12
    tcrit = stats.t.ppf(0.975, window - X.shape[1])
    out = pd.DataFrame({"alpha_annual": a, "ci_low": a - tcrit * se, "ci_high": a + tcrit * se})
    return out.dropna()
