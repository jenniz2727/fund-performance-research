"""Return attribution: where did each fund's annualized arithmetic return come from?

Using the Fama-French-Carhart regression over the research window:

    12 * mean(r) = 12 * mean(rf)                        risk-free return
                 + sum_k beta_k * 12 * mean(f_k)          factor contributions (MKT, SMB, HML, UMD)
                 + 12 * alpha                             net alpha

This identity is exact for OLS with an intercept because the residuals average to zero, so the
reconciliation error should be ~1e-16. It is asserted (tolerance from settings.yaml).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import load_settings
from .factor_models import MODELS, RegressionResult


class AttributionError(AssertionError):
    pass


def attribute(res: RegressionResult, rf: pd.Series) -> dict[str, float]:
    """Decompose one fund's annualized arithmetic return using a fitted regression."""
    idx = res.excess_return.index
    rf_s = rf.loc[idx]
    total = 12.0 * float((res.excess_return + rf_s).mean())
    out = {"annualized_arithmetic_return": total, "risk_free": 12.0 * float(rf_s.mean())}
    for fac in MODELS["FFC"]:
        if fac in res.params.index:
            out[f"contrib_{fac}"] = float(res.params[fac]) * 12.0 * float(res.factor_data[fac].mean())
        else:
            out[f"contrib_{fac}"] = 0.0
    out["alpha"] = res.alpha_annual
    out["factor_implied_return"] = out["risk_free"] + sum(out[f"contrib_{f}"] for f in MODELS["FFC"])
    out["reconciliation_error"] = total - (out["factor_implied_return"] + out["alpha"])
    tol = float(load_settings()["analysis"]["attribution_tolerance"])
    if abs(out["reconciliation_error"]) > tol:
        raise AttributionError(
            f"{res.ticker} {res.model}: attribution does not reconcile "
            f"(error {out['reconciliation_error']:.3e} > {tol:g})")
    return out


def attribution_table(results: dict[tuple[str, str], RegressionResult], rf: pd.Series,
                      model: str = "FFC") -> pd.DataFrame:
    rows = []
    for (t, m), res in results.items():
        if m != model:
            continue
        rows.append({"ticker": t, "model": m, **attribute(res, rf)})
    return pd.DataFrame(rows).set_index("ticker")


def comparison_table(
    perf: pd.DataFrame, summary: pd.DataFrame, attribution: pd.DataFrame,
    expenses: pd.DataFrame, aum: pd.Series | None = None,
) -> pd.DataFrame:
    """The spec-section-7 comparison table (one row per fund)."""
    alphas = summary.pivot(index="ticker", columns="model", values="alpha_annual")
    ffc = summary[summary["model"] == "FFC"].set_index("ticker")
    out = pd.DataFrame(index=perf.index)
    out["cagr_5y"] = perf["cagr"]
    out["annualized_arithmetic_return"] = perf["annualized_arithmetic_return"]
    out["capm_alpha"] = alphas["CAPM"]
    out["ff3_alpha"] = alphas["FF3"]
    out["ffc_alpha"] = alphas["FFC"]
    out["ffc_alpha_p_hac"] = ffc["alpha_p_hac"]
    out["factor_implied_return"] = attribution["factor_implied_return"]
    out["beta_mkt"] = ffc["beta_MKT_RF"]
    out["beta_smb"] = ffc["beta_SMB"]
    out["beta_hml"] = ffc["beta_HML"]
    out["beta_umd"] = ffc["beta_UMD"]
    out["expense_ratio"] = expenses["expense_ratio"] if "expense_ratio" in expenses else np.nan
    out["aum_usd"] = aum if aum is not None else np.nan
    return out
