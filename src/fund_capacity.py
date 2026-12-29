"""Fund capacity, decreasing returns to scale, and investor flows (active funds only).

Theory (Berk & Green 2004; Song 2020, "The Mismatch Between Mutual Fund Scale and Skill"):

    gross alpha_t = a - b * AUM_{t-1}          a = skill, b = scale sensitivity (b > 0 => DRS)
    net alpha_t   = gross alpha_t - expenses
    equilibrium AUM* solves  E[net alpha] = 0  ->  AUM* = a_net / b

Empirical implementation (monthly, per fund):

    r_t - rf_t = a_net + b_m MKT_t + b_s SMB_t + b_h HML_t + b_u UMD_t - b * AUM_{t-1} + e_t

with AUM in $ billions (series-level net assets from Form N-PORT). Because returns are net of
fees, ``a_net`` already includes expenses. AUM* is reported ONLY when b > 0 is statistically
significant under both classical and HAC standard errors and a_net > 0; otherwise the fund is
classified "Insufficient evidence". A fund is never classified as oversized because it is large.

Known caveats (written into every output): per-fund time-series scale regressions suffer from
small-sample (Stambaugh) bias because AUM is persistent and mechanically linked to past returns;
AUM is endogenous to performance; manager changes, omitted variables and market regimes are not
controlled for; and AUM here is the mutual-fund series, which may understate strategy size when
the same team runs other vehicles.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .config import load_settings, path, tickers_in_category
from .factor_models import MODELS

CAVEATS = (
    "Exploratory and non-causal. Per-fund scale regressions are subject to small-sample "
    "(Stambaugh) bias because AUM is persistent and mechanically driven by past returns; AUM is "
    "endogenous to performance; manager changes, omitted variables and market regimes are not "
    "controlled for; AUM is series-level mutual-fund net assets and may understate total "
    "strategy size."
)

CLASS_OVERSIZED = "Evidence consistent with potential oversizing"
CLASS_UNDERSIZED = "Evidence consistent with potential undersizing"
CLASS_EQUILIBRIUM = "Near estimated equilibrium"
CLASS_INSUFFICIENT = "Insufficient evidence"


# ============================================================================= data
def load_nport() -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """Quarterly net assets and monthly N-PORT data, or None if EDGAR data were not retrieved."""
    qa, mo = path("processed") / "nport_net_assets_quarterly.csv", path("processed") / "nport_monthly.csv"
    if not qa.exists() or not mo.exists():
        return None
    assets = pd.read_csv(qa)
    monthly = pd.read_csv(mo)
    for df in (assets, monthly):
        df["month"] = pd.PeriodIndex(df["month"].astype(str), freq="M")
    return assets, monthly


def reconstruct_monthly_tna(
    quarterly_assets: pd.DataFrame, monthly: pd.DataFrame, class_returns: pd.Series
) -> pd.DataFrame:
    """Monthly series-level TNA from quarter-end net assets plus monthly returns and flows.

    Between quarter ends:  TNA_m = TNA_{m-1} * (1 + r_m) + (sales_m - redemptions_m)
    The roll-forward restarts at every reported quarter-end value (``source='reported'``);
    intermediate months are ``source='reconstructed'``. The roll-forward is also carried to the
    next quarter end so its error versus the reported value can be measured.

    ``r_m`` is the share-class return (N-PORT reported class return when available, else the
    Yahoo total return), an approximation of the series return when classes differ in fees.
    """
    qa = quarterly_assets.set_index("month")["net_assets"].dropna().sort_index()
    mo = monthly.set_index("month").sort_index()
    r = mo["nport_class_return"].combine_first(class_returns.reindex(mo.index))
    new_money = mo["sales"] - mo["redemption"]
    rows = []
    errors = []
    quarter_ends = list(qa.index)
    for i, q in enumerate(quarter_ends):
        tna = float(qa.loc[q])
        rows.append({"month": q, "tna": tna, "source": "reported"})
        nxt = quarter_ends[i + 1] if i + 1 < len(quarter_ends) else None
        m = q + 1
        horizon_end = nxt if nxt is not None else mo.index.max()
        while m <= horizon_end:
            if m not in r.index or pd.isna(r.get(m)) or pd.isna(new_money.get(m)):
                break
            tna = tna * (1.0 + float(r[m])) + float(new_money[m])
            if nxt is not None and m == nxt:
                errors.append({"quarter_end": nxt, "reconstructed": tna, "reported": float(qa.loc[nxt]),
                               "relative_error": tna / float(qa.loc[nxt]) - 1.0})
                break
            rows.append({"month": m, "tna": tna, "source": "reconstructed"})
            m += 1
    out = pd.DataFrame(rows).drop_duplicates("month", keep="first").set_index("month").sort_index()
    out.attrs["reconstruction_errors"] = pd.DataFrame(errors)
    return out


def build_fund_panel(returns: pd.DataFrame, factors: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Monthly panel (active funds) with returns, factors, lagged TNA and new-money flows.

    Returns (panel, reconstruction_errors).
    """
    loaded = load_nport()
    if loaded is None:
        return pd.DataFrame(), pd.DataFrame()
    assets, monthly = loaded
    frames, errs = [], []
    for t in tickers_in_category("active"):
        qa, mo = assets[assets["ticker"] == t], monthly[monthly["ticker"] == t]
        if qa.empty or mo.empty or t not in returns:
            continue
        tna = reconstruct_monthly_tna(qa, mo, returns[t])
        e = tna.attrs.get("reconstruction_errors")
        if e is not None and not e.empty:
            e = e.copy()
            e.insert(0, "ticker", t)
            errs.append(e)
        mo_i = mo.set_index("month")
        df = pd.DataFrame(index=tna.index)
        df["ticker"] = t
        df["tna"] = tna["tna"]
        df["tna_source"] = tna["source"]
        df["tna_lag"] = df["tna"].shift(1)
        # only use the lag when the previous calendar month exists
        prev_ok = pd.Series(df.index, index=df.index).diff().apply(lambda x: getattr(x, "n", None)) == 1
        df.loc[~prev_ok, "tna_lag"] = np.nan
        df["sales"] = mo_i["sales"].reindex(df.index)
        df["redemption"] = mo_i["redemption"].reindex(df.index)
        df["reinvestment"] = mo_i["reinvestment"].reindex(df.index)
        df["new_money_flow"] = (df["sales"] - df["redemption"]) / df["tna_lag"]
        df["r"] = returns[t].reindex(df.index)
        df = df.join(factors[MODELS["FFC"] + ["RF"]], how="left")
        df["excess"] = df["r"] - df["RF"]
        frames.append(df)
    if not frames:
        return pd.DataFrame(), pd.DataFrame()
    panel = pd.concat(frames)
    panel.index.name = "month"
    return panel, (pd.concat(errs) if errs else pd.DataFrame())


# ============================================================================= scale regressions
def scale_regression(df: pd.DataFrame, min_obs: int = 36, level: float | None = None) -> dict:
    """Per-fund DRS regression and capacity classification (see module docstring)."""
    level = level or load_settings()["analysis"]["significance_level"]
    cols = MODELS["FFC"]
    d = df.dropna(subset=["excess", "tna_lag"] + cols)
    ticker = df["ticker"].iloc[0] if len(df) else ""
    base = {"ticker": ticker, "nobs": int(len(d)), "caveats": CAVEATS}
    if len(d) < min_obs:
        return {**base, "classification": CLASS_INSUFFICIENT,
                "reason": f"only {len(d)} monthly observations with AUM (< {min_obs})"}
    X = sm.add_constant(d[cols].assign(tna_lag_bn=d["tna_lag"] / 1e9), has_constant="add")
    y = d["excess"]
    lags = int(np.floor(4 * (len(d) / 100) ** (2 / 9)))
    ols = sm.OLS(y, X).fit()
    hac = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": lags, "use_correction": True}, use_t=True)
    a = float(ols.params["const"])          # monthly net intercept
    b = -float(ols.params["tna_lag_bn"])    # scale sensitivity, per $1bn, monthly
    p_b, p_b_hac = float(ols.pvalues["tna_lag_bn"]), float(hac.pvalues["tna_lag_bn"])
    current_aum = float(df["tna"].dropna().iloc[-1])
    out = {
        **base,
        "period": f"{d.index.min()} to {d.index.max()}",
        "net_intercept_annual": 12 * a,
        "net_intercept_p_hac": float(hac.pvalues["const"]),
        "scale_sensitivity_annual_per_bn": 12 * b,
        "scale_sensitivity_se_hac_annual": 12 * float(hac.bse["tna_lag_bn"]),
        "scale_p": p_b, "scale_p_hac": p_b_hac,
        "scale_ci_low_annual_hac": -12 * float(hac.conf_int().loc["tna_lag_bn", 1]),
        "scale_ci_high_annual_hac": -12 * float(hac.conf_int().loc["tna_lag_bn", 0]),
        "r_squared": float(ols.rsquared),
        "current_aum_usd": current_aum,
        "expected_net_alpha_at_current_aum_annual": 12 * (a - b * current_aum / 1e9),
        "aum_start_usd": float(d["tna_lag"].iloc[0]),
        "equilibrium_aum_usd": np.nan, "equilibrium_ci_low_usd": np.nan, "equilibrium_ci_high_usd": np.nan,
    }
    if not (b > 0 and p_b < level and p_b_hac < level):
        stats = f"b = {12*b:+.4f}/yr per $1bn, classical p = {p_b:.2f}, HAC p = {p_b_hac:.2f}"
        if b <= 0:
            why = "estimated scale effect has the wrong sign for decreasing returns to scale"
        elif p_b < level or p_b_hac < level:
            which = "HAC" if p_b_hac < level else "classical"
            why = (f"decreasing returns to scale significant under {which} standard errors only "
                   "(fragile; both are required)")
        else:
            why = "no statistically significant decreasing returns to scale"
        out.update(classification=CLASS_INSUFFICIENT, reason=f"{why} ({stats})")
        return out
    if a <= 0:
        out.update(classification=CLASS_INSUFFICIENT,
                   reason="significant DRS but non-positive intercept: implied equilibrium AUM <= 0 is not meaningful")
        return out
    # Equilibrium AUM* = a / b  ($bn). Delta-method SE using the HAC covariance.
    cov = hac.cov_params().loc[["const", "tna_lag_bn"], ["const", "tna_lag_bn"]].values
    # with coefficient c = -b:  g = a / b = -a / c ;  dg/da = -1/c, dg/dc = a / c^2
    c = -b
    grad = np.array([-1.0 / c, a / c ** 2])
    se = float(np.sqrt(grad @ cov @ grad))
    eq = a / b
    lo, hi = eq - 1.96 * se, eq + 1.96 * se
    out.update(equilibrium_aum_usd=eq * 1e9, equilibrium_ci_low_usd=max(lo, 0) * 1e9,
               equilibrium_ci_high_usd=hi * 1e9)
    cur_bn = current_aum / 1e9
    if cur_bn > hi:
        cls = CLASS_OVERSIZED
    elif cur_bn < max(lo, 0):
        cls = CLASS_UNDERSIZED
    else:
        cls = CLASS_EQUILIBRIUM
    out.update(classification=cls,
               reason=f"current AUM ${cur_bn:,.1f}bn vs estimated equilibrium ${eq:,.1f}bn "
                      f"(95% CI ${max(lo,0):,.1f}-{hi:,.1f}bn)",
               excess_or_unused_capacity_usd=(eq - cur_bn) * 1e9)
    return out


def capacity_table(panel: pd.DataFrame) -> pd.DataFrame:
    if panel.empty:
        return pd.DataFrame()
    return pd.DataFrame([scale_regression(g) for _, g in panel.groupby("ticker", sort=False)])


def aum_growth_table(panel: pd.DataFrame) -> pd.DataFrame:
    """AUM change over the available N-PORT period, split into market return vs net new money."""
    rows = []
    for t, g in panel.groupby("ticker", sort=False):
        g = g.dropna(subset=["tna"])
        if len(g) < 2:
            continue
        start, end = g["tna"].iloc[0], g["tna"].iloc[-1]
        years = (g.index.max() - g.index.min()).n / 12
        flows = (g["sales"] - g["redemption"]).iloc[1:].sum()
        rows.append({"ticker": t, "first_month": str(g.index.min()), "last_month": str(g.index.max()),
                     "aum_start_usd": start, "aum_end_usd": end,
                     "aum_growth_total": end / start - 1,
                     "aum_cagr": (end / start) ** (1 / years) - 1 if years > 0 else np.nan,
                     "cumulative_new_money_usd": flows,
                     "cumulative_new_money_pct_of_start": flows / start})
    return pd.DataFrame(rows)


# ============================================================================= flows (Song 2020)
def trailing_return_components(
    returns: pd.Series, factors: pd.DataFrame, beta_window: int = 36, horizon: int = 12
) -> pd.DataFrame:
    """For each month t: trailing-``horizon`` factor-related and abnormal (alpha) returns.

    Betas come from a ``beta_window`` regression ending *before* the measurement window
    (months t-horizon-beta_window+1 .. t-horizon), so there is no look-ahead.
    factor_related_t = sum_{s=t-h+1..t} beta' f_s ; abnormal_t = sum (r_s - rf_s) - factor_related_t.
    """
    cols = MODELS["FFC"]
    d = pd.concat([returns.rename("r"), factors[cols + ["RF"]]], axis=1, join="inner").dropna()
    d["ex"] = d["r"] - d["RF"]
    out = []
    idx = d.index
    for i in range(beta_window + horizon - 1, len(d)):
        est = d.iloc[i - horizon - beta_window + 1: i - horizon + 1]
        meas = d.iloc[i - horizon + 1: i + 1]
        # require contiguous months
        if (est.index[-1] - est.index[0]).n != beta_window - 1 or (meas.index[-1] - meas.index[0]).n != horizon - 1:
            continue
        X = sm.add_constant(est[cols], has_constant="add")
        beta = sm.OLS(est["ex"], X).fit().params[cols]
        fac = float((meas[cols] @ beta).sum())
        out.append({"month": idx[i], "factor_related_12m": fac, "abnormal_12m": float(meas["ex"].sum()) - fac})
    return pd.DataFrame(out).set_index("month") if out else pd.DataFrame()


def flow_regressions(panel: pd.DataFrame, returns: pd.DataFrame, factors: pd.DataFrame) -> dict:
    """Pooled exploratory regressions with fund fixed effects and Driscoll-Kraay (time HAC) SEs.

    (1) flow_{t+1} ~ abnormal_12m_t + factor_related_12m_t + log(TNA_t)       (Song 2020 test)
    (2) abnormal return over t+1..t+12 ~ log(TNA_t) + flow_t                  (size -> future alpha)
    """
    if panel.empty:
        return {"status": "data unavailable: N-PORT AUM/flow data were not retrieved"}
    frames = []
    for t, g in panel.groupby("ticker", sort=False):
        comp = trailing_return_components(returns[t].dropna(), factors)
        if comp.empty:
            continue
        g = g.join(comp, how="left")
        g["flow_next"] = g["new_money_flow"].shift(-1)
        g["log_tna"] = np.log(g["tna"])
        # forward 12-month abnormal return = trailing abnormal 12m measured 12 months ahead
        g["abnormal_fwd_12m"] = comp["abnormal_12m"].reindex(g.index + 12).values
        frames.append(g)
    if not frames:
        return {"status": "insufficient history for flow regressions"}
    p = pd.concat(frames).reset_index()
    results: dict = {"status": "ok", "caveats": "Correlational evidence only; 5 funds; overlapping 12-month windows."}

    def fe_ols(dep: str, regs: list[str]) -> dict:
        d = p.dropna(subset=[dep] + regs).copy()
        if len(d) < 30 or d["ticker"].nunique() < 2:
            return {"nobs": len(d), "status": "insufficient observations"}
        dummies = pd.get_dummies(d["ticker"], prefix="fe", drop_first=True, dtype=float)
        X = sm.add_constant(pd.concat([d[regs], dummies], axis=1), has_constant="add")
        time_codes = (d["month"] - d["month"].min()).apply(lambda x: x.n).astype(int).values
        fit = sm.OLS(d[dep], X).fit(cov_type="hac-groupsum",
                                    cov_kwds={"time": time_codes, "maxlags": 12}, use_t=True)
        return {"nobs": int(len(d)), "funds": int(d["ticker"].nunique()), "r_squared": float(fit.rsquared),
                "coefficients": {k: {"coef": float(fit.params[k]), "se": float(fit.bse[k]),
                                     "t": float(fit.tvalues[k]), "p": float(fit.pvalues[k])} for k in regs},
                "period": f"{d['month'].min()} to {d['month'].max()}"}

    results["flow_on_past_returns"] = fe_ols("flow_next", ["abnormal_12m", "factor_related_12m", "log_tna"])
    results["future_alpha_on_size"] = fe_ols("abnormal_fwd_12m", ["log_tna", "new_money_flow"])
    results["panel_rows"] = p
    return results


def pooled_scale_regression(panel: pd.DataFrame) -> dict:
    """Robustness: FFC excess return on log lagged TNA with fund fixed effects (Driscoll-Kraay SE).

    log size is used here (not $ level) so the largest fund does not dominate the pooled slope.
    """
    if panel.empty:
        return {"status": "data unavailable"}
    d = panel.dropna(subset=["excess", "tna_lag"] + MODELS["FFC"]).reset_index()
    if d["ticker"].nunique() < 2:
        return {"status": "insufficient funds"}
    d["log_tna_lag"] = np.log(d["tna_lag"])
    # fund-specific factor loadings: interact factors with fund dummies
    parts = [d[["log_tna_lag"]]]
    for t in d["ticker"].unique():
        m = (d["ticker"] == t).astype(float)
        parts.append(pd.DataFrame({f"{f}_{t}": d[f] * m for f in MODELS["FFC"]}))
        parts.append(pd.DataFrame({f"fe_{t}": m}))
    X = pd.concat(parts, axis=1)
    time_codes = (d["month"] - d["month"].min()).apply(lambda x: x.n).astype(int).values
    fit = sm.OLS(d["excess"], X).fit(cov_type="hac-groupsum", cov_kwds={"time": time_codes, "maxlags": 3},
                                     use_t=True)
    return {"status": "ok", "nobs": int(len(d)), "funds": int(d["ticker"].nunique()),
            "log_tna_coef_monthly": float(fit.params["log_tna_lag"]),
            "log_tna_coef_annual": 12 * float(fit.params["log_tna_lag"]),
            "se_annual": 12 * float(fit.bse["log_tna_lag"]), "p": float(fit.pvalues["log_tna_lag"]),
            "interpretation": "annual change in abnormal return for a 1-unit increase in log AUM "
                              "(~2.7x larger fund), within-fund"}
