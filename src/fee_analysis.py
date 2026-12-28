"""Fee and managerial-value analysis.

Important: fund returns from Yahoo / N-PORT are already **net of operating expenses** (the NAV
is reduced daily by the expense ratio). The estimated alpha is therefore *net* alpha and the
expense ratio is NOT subtracted again.

Approximate gross alpha = net alpha + expense ratio. This is an approximation: it ignores
trading costs (which are inside NAV returns but not in the expense ratio) and any change in the
expense ratio during the window.
"""
from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from .config import fund_by_ticker, load_funds, load_settings, path

COMPARISON_PAIRS: list[tuple[str, str]] = [
    ("FBGRX", "VUG"), ("VWNDX", "VTV"), ("FXAIX", "VOO"), ("SPMO", "VOO"), ("USMV", "VTI"),
]


def _latest_prospectus_fees() -> pd.DataFrame:
    f = path("processed") / "prospectus_fees.csv"
    if not f.exists():
        return pd.DataFrame()
    df = pd.read_csv(f)
    if df.empty:
        return df
    df = df.sort_values("filing_date").groupby("ticker").tail(1).set_index("ticker")
    return df


def _yahoo_snapshots() -> dict[str, Any]:
    f = path("processed") / "yahoo_snapshots.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def expense_table() -> pd.DataFrame:
    """Current expense data per fund with an explicit source for every value.

    Priority: (1) inline-XBRL fee table of the latest prospectus on EDGAR, (2) curated value in
    config/funds.yaml (with its own source), (3) Yahoo snapshot (labelled as such).
    """
    prosp = _latest_prospectus_fees()
    snaps = _yahoo_snapshots()
    rows = []
    for f in load_funds():
        t = f["ticker"]
        row: dict[str, Any] = {"ticker": t, "category": f["category"]}
        facts = f.get("facts") or {}
        if t in prosp.index and pd.notna(prosp.loc[t].get("expense_ratio_net")):
            p = prosp.loc[t]
            row.update(expense_ratio=float(p["expense_ratio_net"]),
                       expense_ratio_gross=_num(p.get("expense_ratio_gross")),
                       management_fee=_num(p.get("management_fee")),
                       turnover=_num(p.get("turnover")),
                       expense_source=f"SEC EDGAR {p['form']} filed {p['filing_date']} (inline XBRL)",
                       expense_source_url=p.get("source_url"), expense_as_of=p["filing_date"])
        elif facts.get("expense_ratio") is not None:
            row.update(expense_ratio=float(facts["expense_ratio"]),
                       management_fee=_num(facts.get("management_fee")),
                       turnover=_num(facts.get("turnover")),
                       expense_source=facts.get("expense_source", "config/funds.yaml"),
                       expense_source_url=facts.get("expense_source_url"),
                       expense_as_of=facts.get("expense_as_of"))
        else:
            info = (snaps.get(t) or {}).get("info", {})
            er = info.get("annualReportExpenseRatio")
            if er is None and info.get("netExpenseRatio") is not None:
                er = float(info["netExpenseRatio"]) / 100.0  # Yahoo reports this field in percent
            row.update(expense_ratio=_num(er), management_fee=np.nan, turnover=np.nan,
                       expense_source="Yahoo Finance snapshot (fallback)",
                       expense_source_url=f"https://finance.yahoo.com/quote/{t}",
                       expense_as_of=(snaps.get(t) or {}).get("retrieved_at", "")[:10])
        rows.append(row)
    return pd.DataFrame(rows).set_index("ticker")


def _num(v: Any) -> float:
    try:
        return float(v) if v is not None and not (isinstance(v, float) and np.isnan(v)) else np.nan
    except (TypeError, ValueError):
        return np.nan


def cost_projection(expense_ratio: float, amount: float = 10_000.0, years: int | None = None,
                    annual_return: float | None = None) -> dict[str, float]:
    """Hypothetical cost of owning a fund.

    * ``first_year_cost``      = expense ratio x amount (simple annual cost).
    * ``cumulative_fee_drag``  = value after N years at the gross return minus value after N
      years at (gross return - expense ratio). This includes the compounding lost to fees.
    """
    s = load_settings()["analysis"]
    years = years or s["fee_example_years"]
    g = annual_return if annual_return is not None else s["fee_example_return"]
    if expense_ratio is None or np.isnan(expense_ratio):
        return {"first_year_cost": np.nan, "cumulative_fee_drag": np.nan, "years": years}
    no_fee = amount * (1 + g) ** years
    with_fee = amount * (1 + g - expense_ratio) ** years
    return {"first_year_cost": expense_ratio * amount, "cumulative_fee_drag": no_fee - with_fee,
            "years": years}


def fee_value_table(expenses: pd.DataFrame, summary: pd.DataFrame, amount: float = 10_000.0) -> pd.DataFrame:
    """Expense ratio, cost per ``amount``, net alpha and approximate gross alpha (FFC)."""
    ffc = summary[summary["model"] == "FFC"].set_index("ticker")
    out = expenses[["category", "expense_ratio", "management_fee", "turnover", "expense_source"]].copy()
    proj = out["expense_ratio"].apply(lambda er: cost_projection(er, amount))
    out[f"annual_cost_per_{int(amount)}"] = [p["first_year_cost"] for p in proj]
    out[f"fee_drag_{int(amount)}_{proj.iloc[0]['years']}y"] = [p["cumulative_fee_drag"] for p in proj]
    out["net_alpha_ffc"] = ffc["alpha_annual"]
    out["net_alpha_ffc_p_hac"] = ffc["alpha_p_hac"]
    out["approx_gross_alpha_ffc"] = out["net_alpha_ffc"] + out["expense_ratio"]
    out["alpha_covers_fee"] = np.where(out["category"] == "active",
                                       out["net_alpha_ffc"] > 0, np.nan)
    return out


def pair_comparison(perf: pd.DataFrame, summary: pd.DataFrame, expenses: pd.DataFrame,
                    pairs: list[tuple[str, str]] | None = None, amount: float = 10_000.0) -> pd.DataFrame:
    """Side-by-side differences for each (fund, comparison fund) pair."""
    pairs = pairs or COMPARISON_PAIRS
    ffc = summary[summary["model"] == "FFC"].set_index("ticker")
    rows = []
    for a, b in pairs:
        if a not in perf.index or b not in perf.index:
            continue
        er_a, er_b = expenses.loc[a, "expense_ratio"], expenses.loc[b, "expense_ratio"]
        rows.append({
            "fund": a, "comparison": b,
            "fund_category": fund_by_ticker(a)["category"],
            "cagr_fund": perf.loc[a, "cagr"], "cagr_comparison": perf.loc[b, "cagr"],
            "cagr_difference": perf.loc[a, "cagr"] - perf.loc[b, "cagr"],
            "ffc_alpha_fund": ffc.loc[a, "alpha_annual"], "ffc_alpha_comparison": ffc.loc[b, "alpha_annual"],
            "ffc_alpha_difference": ffc.loc[a, "alpha_annual"] - ffc.loc[b, "alpha_annual"],
            "ffc_alpha_p_hac_fund": ffc.loc[a, "alpha_p_hac"],
            "expense_ratio_fund": er_a, "expense_ratio_comparison": er_b,
            "expense_ratio_difference": er_a - er_b,
            f"extra_annual_cost_per_{int(amount)}": (er_a - er_b) * amount,
            "volatility_difference": perf.loc[a, "annualized_volatility"] - perf.loc[b, "annualized_volatility"],
            "sharpe_difference": perf.loc[a, "sharpe_ratio"] - perf.loc[b, "sharpe_ratio"],
        })
    return pd.DataFrame(rows)


def exposure_check(summary: pd.DataFrame, level: float | None = None) -> pd.DataFrame:
    """Do passive / smart-beta funds deliver their intended factor exposures?"""
    level = level or load_settings()["analysis"]["significance_level"]
    ffc = summary[summary["model"] == "FFC"].set_index("ticker")
    checks = {
        "VOO": ("MKT_RF", "approx_one"), "VTI": ("MKT_RF", "approx_one"), "FXAIX": ("MKT_RF", "approx_one"),
        "VUG": ("HML", "negative"), "VTV": ("HML", "positive"),
        "SPMO": ("UMD", "positive"), "USMV": ("MKT_RF", "below_one"),
    }
    for f in load_funds():  # allow config overrides / additions
        for fac, exp in (f.get("expected_exposure") or {}).items():
            checks[f["ticker"]] = (fac, exp)
    rows = []
    for t, (fac, exp) in checks.items():
        if t not in ffc.index:
            continue
        beta = ffc.loc[t, f"beta_{fac}"]
        if exp == "positive":
            ok = beta > 0
        elif exp == "negative":
            ok = beta < 0
        elif exp == "below_one":
            ok = beta < 1
        else:
            ok = abs(beta - 1) < 0.05
        rows.append({"ticker": t, "factor": fac, "expected": exp, "beta": beta,
                     "r_squared": ffc.loc[t, "r_squared"], "consistent": bool(ok)})
    return pd.DataFrame(rows)
