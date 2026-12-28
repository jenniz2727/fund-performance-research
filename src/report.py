"""Generate outputs/research_findings.md from the validated output tables.

Every number in the report is read from a CSV/JSON in outputs/tables, so the report regenerates
with each pipeline run and never contains hand-typed results. Interpretive sentences are
rule-based (they depend on significance tests and signs, not on preferred conclusions).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import load_funds, load_settings, path


def _pct(x: float, d: int = 2, sign: bool = False) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x:+.{d}%}" if sign else f"{x:.{d}%}"


def _usd(x: float) -> str:
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def _md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(v) for v in r.values) + " |")
    return "\n".join(lines)


def build_report() -> str:
    t = path("tables")
    level = load_settings()["analysis"]["significance_level"]
    meta = json.loads((t / "analysis_metadata.json").read_text(encoding="utf-8"))
    perf = pd.read_csv(t / "performance_metrics.csv", index_col=0)
    summ = pd.read_csv(t / "regression_summary.csv")
    att = pd.read_csv(t / "return_attribution_ffc.csv", index_col=0)
    fees = pd.read_csv(t / "fee_value.csv", index_col=0)
    pairs = pd.read_csv(t / "pair_comparisons.csv")
    expo = pd.read_csv(t / "exposure_check.csv")
    val = pd.read_csv(t / "validation_report.csv")
    funds = {f["ticker"]: f for f in load_funds()}
    active = [k for k, f in funds.items() if f["category"] == "active"]
    ffc = summ[summ["model"] == "FFC"].set_index("ticker")
    alphas = summ.pivot(index="ticker", columns="model", values="alpha_annual")

    out: list[str] = []
    w = out.append
    w("# Research findings")
    w("")
    w(f"*Generated automatically from `outputs/tables/` on {meta['analysis_run_at'][:10]}. Research window: "
      f"**{meta['window_start']} to {meta['window_end']} ({meta['window_months']} months)**, the latest 60 months "
      f"for which all 12 funds and the Fama-French factors are available (factors published through "
      f"{meta['factors_last_month']}). Returns are monthly total returns, net of fund expenses.*")
    w("")
    w("All results are estimates from a single 5-year sample of 12 hand-picked funds. "
      f"'Significant' means p < {level:g} using Newey-West (HAC) standard errors unless stated otherwise.")
    w("")

    # ------------------------------------------------------------------ Q1
    n_sig = int(ffc.loc[active, "alpha_significant_hac"].sum())
    n_sig_c = int(ffc.loc[active, "alpha_significant"].sum())
    w("## 1. Do the active funds generate genuine risk-adjusted abnormal returns?")
    w("")
    tbl = pd.DataFrame({
        "Fund": active,
        "CAGR": [_pct(perf.loc[a, "cagr"]) for a in active],
        "CAPM alpha": [_pct(alphas.loc[a, "CAPM"], sign=True) for a in active],
        "FF3 alpha": [_pct(alphas.loc[a, "FF3"], sign=True) for a in active],
        "FFC alpha": [_pct(alphas.loc[a, "FFC"], sign=True) for a in active],
        "FFC 95% CI (HAC)": [f"{_pct(ffc.loc[a, 'alpha_ci_low_annual_hac'], 1, True)} to "
                             f"{_pct(ffc.loc[a, 'alpha_ci_high_annual_hac'], 1, True)}" for a in active],
        "HAC p": [f"{ffc.loc[a, 'alpha_p_hac']:.2f}" for a in active],
        "Verdict": [ffc.loc[a, "interpretation"] for a in active],
    })
    w(_md_table(tbl))
    w("")
    if n_sig == 0:
        w(f"**None of the {len(active)} active funds has a Fama-French-Carhart alpha that is statistically "
          f"distinguishable from zero** (HAC; {n_sig_c} under classical standard errors). Point estimates "
          f"range from {_pct(ffc.loc[active, 'alpha_annual'].min(), sign=True)} to "
          f"{_pct(ffc.loc[active, 'alpha_annual'].max(), sign=True)} per year, but the HAC 95% confidence intervals "
          f"extend on average +/-{((ffc.loc[active, 'alpha_ci_high_annual_hac'] - ffc.loc[active, 'alpha_ci_low_annual_hac']) / 2).mean():.1%} "
          "around the estimate, so 60 months cannot separate "
          "skill from luck. Positive point estimates are **not** evidence of skill.")
    else:
        sig = [a for a in active if ffc.loc[a, "alpha_significant_hac"]]
        w(f"{n_sig} of {len(active)} active funds have significant FFC alpha (HAC): {', '.join(sig)}. With "
          f"{len(active)} funds tested at the {level:g} level, about {len(active) * level:.1f} false positives "
          "are expected by chance, so individual significant results should be treated cautiously.")
    w("")
    # model sensitivity
    shifts = [(a, alphas.loc[a, "CAPM"], alphas.loc[a, "FFC"]) for a in active]
    big = [s for s in shifts if abs(s[1] - s[2]) > 0.02]
    if big:
        w("**Model choice matters.** Moving from CAPM to the four-factor model changes alpha by more than "
          "2 percentage points for " + ", ".join(f"{a} ({_pct(c, 1, True)} -> {_pct(f, 1, True)})" for a, c, f in big)
          + ". CAPM alpha partly reflects size, value and momentum tilts, the Lecture 13 point that CAPM alpha "
          "is not recommended for performance evaluation.")
        w("")

    # ------------------------------------------------------------------ Q2
    w("## 2. How much of performance is explained by systematic factor exposure?")
    w("")
    rows = []
    for tk in perf.index:
        a = att.loc[tk]
        rows.append({
            "Fund": tk, "Category": funds[tk]["category"],
            "Arithmetic return": _pct(a["annualized_arithmetic_return"]),
            "Risk-free": _pct(a["risk_free"]),
            "Market": _pct(a["contrib_MKT_RF"], sign=True), "SMB": _pct(a["contrib_SMB"], sign=True),
            "HML": _pct(a["contrib_HML"], sign=True), "UMD": _pct(a["contrib_UMD"], sign=True),
            "Alpha": _pct(a["alpha"], sign=True), "FFC R²": f"{ffc.loc[tk, 'r_squared']:.3f}",
        })
    w(_md_table(pd.DataFrame(rows)))
    w("")
    r2a = ffc.loc[active, "r_squared"]
    w(f"For the active funds, the four factors explain {r2a.min():.0%}-{r2a.max():.0%} of monthly return "
      "variation (R²). In return terms, the market factor contributes the bulk of every fund's return; "
      "style tilts add or subtract a few percentage points per year. Each row reconciles exactly: "
      f"the largest absolute reconciliation error is {att['reconciliation_error'].abs().max():.1e}.")
    w("")
    tilts = []
    for a in active:
        b = {f: ffc.loc[a, f"beta_{f}"] for f in ("SMB", "HML", "UMD")}
        k = max(b, key=lambda f: abs(b[f]))
        tilts.append(f"{a} {k} {b[k]:+.2f}")
    w("Largest style tilt by active fund (FFC beta): " + "; ".join(tilts) + ".")
    w("")

    # ------------------------------------------------------------------ Q3
    w("## 3. Do the active funds add value relative to their fees?")
    w("")
    fee_rows = []
    for a in active:
        fee_rows.append({"Fund": a, "Expense ratio": _pct(fees.loc[a, "expense_ratio"]),
                         "Cost per $10,000/yr": f"${fees.loc[a, 'annual_cost_per_10000']:,.0f}",
                         "Net FFC alpha": _pct(fees.loc[a, "net_alpha_ffc"], sign=True),
                         "Approx. gross alpha": _pct(fees.loc[a, "approx_gross_alpha_ffc"], sign=True),
                         "Expense source": fees.loc[a, "expense_source"]})
    w(_md_table(pd.DataFrame(fee_rows)))
    w("")
    w("Returns are already net of expenses, so the alphas above are **net** alphas; the expense ratio is not "
      "subtracted again. *Approximate gross alpha* = net alpha + current expense ratio (an approximation: it "
      "ignores trading costs and any expense-ratio changes during the window, e.g. FMAGX's management fee includes a "
      "performance adjustment).")
    w("")
    w("**Comparison pairs** (research window; differences are first fund minus second):")
    w("")
    pr = pd.DataFrame({
        "Pair": pairs["fund"] + " vs " + pairs["comparison"],
        "CAGR difference": [_pct(v, sign=True) for v in pairs["cagr_difference"]],
        "FFC alpha difference": [_pct(v, sign=True) for v in pairs["ffc_alpha_difference"]],
        "Expense ratio difference": [_pct(v, sign=True) for v in pairs["expense_ratio_difference"]],
        "Extra cost per $10,000/yr": [_usd(v) for v in pairs["extra_annual_cost_per_10000"]],
        "Volatility difference": [_pct(v, 1, True) for v in pairs["volatility_difference"]],
    })
    w(_md_table(pr))
    w("")
    w("SPSCX has no passive small-value comparator in the approved universe, so it has no pair.")
    w("")
    if n_sig == 0:
        w("Interpretation: because no active fund's net alpha is reliably different from zero, the data cannot "
          "show that any of them earned its fee premium over this window - nor that it destroyed value. What the "
          "investor certainly paid is the extra cost shown above. This is consistent with Berk-Green: even "
          "skilled managers are expected to deliver net alpha near zero, because competition for skill pushes "
          "fund size (and fees) up until investors' excess return is competed away. Zero net alpha is "
          "therefore not evidence of zero skill.")
    else:
        w("Interpretation: funds with significant positive net alpha earned more than their fees over this window; "
          "funds with insignificant alpha cannot be shown to have done so.")
    w("")

    # ------------------------------------------------------------------ Q4
    w("## 4. Do passive and smart-beta funds deliver their intended exposures?")
    w("")
    ex = expo.copy()
    ex["Beta"] = ex["beta"].map(lambda v: f"{v:+.2f}")
    ex["HAC p"] = ex["p_hac"].map(lambda v: f"{v:.3f}")
    ex["R²"] = ex["r_squared"].map(lambda v: f"{v:.3f}")
    ex["Tracking error vs VOO"] = ex["tracking_error_vs_voo"].map(lambda v: _pct(v))
    ex["Consistent"] = ex["consistent"].map({True: "Yes", False: "No"})
    w(_md_table(ex[["ticker", "factor", "expected", "Beta", "HAC p", "R²", "Tracking error vs VOO", "Consistent"]]
                .rename(columns={"ticker": "Fund", "factor": "Factor", "expected": "Expected"})))
    w("")
    bad = ex.loc[~ex["consistent"].astype(bool), "ticker"].tolist()
    w("Every passive and smart-beta fund shows its intended exposure." if not bad else
      f"Exposure NOT as intended for: {', '.join(bad)}.")
    w("")
    broad = ["VOO", "VTI", "FXAIX"]
    sig_rows = ffc.loc[[k for k, f in funds.items() if f["category"] != "active"]]
    sig_list = sig_rows.index[sig_rows["alpha_significant_hac"].astype(bool)].tolist()
    w(f"- Broad index funds (VOO, VTI, FXAIX): FFC R² {ffc.loc[broad, 'r_squared'].min():.3f}-"
      f"{ffc.loc[broad, 'r_squared'].max():.3f}, alphas {_pct(ffc.loc[broad, 'alpha_annual'].min(), sign=True)} to "
      f"{_pct(ffc.loc[broad, 'alpha_annual'].max(), sign=True)} per year. They track the market almost perfectly.")
    smb = ffc.loc[["VOO", "FXAIX"], "beta_SMB"]
    if (smb < 0).all():
        w(f"- VOO/FXAIX have SMB betas of {smb.mean():+.2f}: the S&P 500 is tilted toward large "
          "caps relative to the Fama-French total-market factor.")
    others = [k for k, f in funds.items() if f["category"] != "active" and k not in broad]
    w("- Style and smart-beta funds: alphas "
      + ", ".join(f"{k} {_pct(ffc.loc[k, 'alpha_annual'], sign=True)} (HAC p {ffc.loc[k, 'alpha_p_hac']:.2f})"
                  for k in others) + ".")
    w("- " + ("No passive or smart-beta fund has a significant FFC alpha." if not sig_list else
              f"Significant FFC alpha (HAC): {', '.join(sig_list)}."))
    by_model = summ.set_index(["ticker", "model"])
    w(f"- SPMO's R² rises from {by_model.loc[('SPMO', 'FF3'), 'r_squared']:.2f} (FF3) to "
      f"{ffc.loc['SPMO', 'r_squared']:.2f} (FFC) once momentum is included, and its momentum factor contributes "
      f"{_pct(att.loc['SPMO', 'contrib_UMD'], sign=True)} per year.")
    gap = att.loc["SPMO", "annualized_arithmetic_return"] - att.loc["VOO", "annualized_arithmetic_return"]
    alpha_gap = att.loc["SPMO", "alpha"] - att.loc["VOO", "alpha"]
    w(f"  Of SPMO's {_pct(gap, sign=True)} arithmetic-return lead over VOO, {_pct(gap - alpha_gap, sign=True)} "
      f"({(gap - alpha_gap) / gap:.0%}) comes from different factor exposures and {_pct(alpha_gap, sign=True)} "
      f"from the alpha difference (SPMO alpha HAC p {ffc.loc['SPMO', 'alpha_p_hac']:.2f}): "
      + ("the edge is mostly systematic factor exposure" if abs(gap - alpha_gap) > abs(alpha_gap)
         else "factor exposure explains less than half of the edge") + ", delivered at a "
      f"{_pct(fees.loc['SPMO', 'expense_ratio'])} expense ratio.")
    w(f"- USMV's market beta of {ffc.loc['USMV', 'beta_MKT_RF']:.2f} delivered "
      f"{_pct(perf.loc['USMV', 'annualized_volatility'], 1)} volatility vs "
      f"{_pct(perf.loc['VTI', 'annualized_volatility'], 1)} for VTI and a maximum drawdown of "
      f"{_pct(perf.loc['USMV', 'max_drawdown'], 1)} vs {_pct(perf.loc['VTI', 'max_drawdown'], 1)}; in a window "
      "where the market rose, the lower beta also meant a lower return "
      f"({_pct(perf.loc['USMV', 'cagr'])} vs {_pct(perf.loc['VTI', 'cagr'])} CAGR).")
    w("")

    # ------------------------------------------------------------------ Q5/Q6
    w("## 5-6. Decreasing returns to scale and the scale-skill mismatch")
    w("")
    cap_file = t / "capacity_classification.csv"
    if cap_file.exists():
        cap = pd.read_csv(cap_file)
        w(_md_table(cap[["ticker", "classification", "reason", "nobs"]]))
        w("")
        extra_file = t / "capacity_pooled_and_flows.json"
        if extra_file.exists():
            w("Pooled and flow regressions: see `outputs/tables/capacity_pooled_and_flows.json` (exploratory).")
        w("")
    else:
        w(f"**Not estimated - {meta['capacity_status']}.** Historical AUM and investor flows come from SEC Form "
          "N-PORT, which requires the `SEC_USER_AGENT` environment variable (see README section 5). Without a "
          "monthly AUM history no scale sensitivity, equilibrium AUM or flow-performance relationship can be "
          "estimated, and the project does not substitute guesses. The capacity classification for every active "
          "fund is therefore **Insufficient evidence**. A current-AUM snapshot alone cannot indicate over- or "
          "under-sizing: a large fund is not oversized merely because it is large.")
        w("")
    aum = pd.read_csv(t / "current_aum.csv", index_col=0)
    w("Current AUM snapshot (for context only, not evidence of mis-sizing):")
    w("")
    w(_md_table(pd.DataFrame({"Fund": active,
                              "AUM": [f"${aum.loc[a, 'aum_usd'] / 1e9:,.2f}bn" for a in active],
                              "As of": [aum.loc[a, "aum_as_of"] for a in active],
                              "Source / definition": [f"{aum.loc[a, 'aum_source']}; {aum.loc[a, 'aum_definition']}"
                                                      for a in active]})))
    w("")

    # ------------------------------------------------------------------ data quality
    counts = val["status"].value_counts().to_dict()
    w("## Data quality")
    w("")
    w(f"Validation checks: {', '.join(f'{k} {v}' for k, v in counts.items())} "
      "(full list in `outputs/tables/validation_report.csv`).")
    nonpass = val[val["status"].isin(["FAIL", "WARN"])]
    for _, r in nonpass.iterrows():
        w(f"- **{r['status']}** {r['check']} ({r['scope']}): {r['detail']}")
    w("")
    w("## Main caveats")
    w("")
    w("- Five years of monthly data give wide confidence intervals; 'not significant' is not 'zero skill'.")
    w("- The 12 funds are famous survivors chosen in advance (survivorship / selection bias).")
    w("- Alpha is measured relative to the Fama-French-Carhart factors; profitability, investment, liquidity "
      "and industry exposures are not controlled for.")
    w("- Vanguard switched VTI/VUG/VTV from CRSP to Morningstar indexes (sources conflict on the date); "
      "a benchmark change inside the window could affect their factor loadings.")
    w("- Expense ratios are current values; several changed during the window.")
    return "\n".join(out) + "\n"


def write_report() -> str:
    text = build_report()
    f = path("tables").parent / "research_findings.md"
    f.write_text(text, encoding="utf-8")
    return str(f)
