"""Interactive dashboard: python -m streamlit run app.py

Reads processed data and analysis outputs only (no network access on page load). The sidebar
"Refresh data" button re-runs the full pipeline. It is hidden in the hosted read-only copy.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
import streamlit as st

from src import factor_models as fm
from src import performance as pf
from src import return_attribution as ra
from src import visualizations as viz
from src.config import ROOT, load_funds, path

st.set_page_config(page_title="Fund Factor Performance Research", layout="wide")

TABLES = path("tables")
# Streamlit Community Cloud runs apps from /mount/src/<repo>. There the app is read-only: a refresh
# would run without the SEC contact setting on a temporary server. FPR_READ_ONLY=1/0 overrides.
_env = os.environ.get("FPR_READ_ONLY")
READ_ONLY = (_env == "1") if _env in ("0", "1") else ROOT.as_posix().startswith("/mount/src/")
CATS = {f["ticker"]: f["category"] for f in load_funds()}
CAT_LABEL = viz.CATEGORY_LABELS


# ============================================================================= data loading
@st.cache_data(show_spinner=False)
def load_table(name: str, index_col: int | None = 0) -> pd.DataFrame:
    f = TABLES / f"{name}.csv"
    return pd.read_csv(f, index_col=index_col) if f.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def load_json(name: str) -> dict:
    f = TABLES / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


@st.cache_data(show_spinner=False)
def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame]:
    return pf.load_fund_returns(), pf.load_factors()


@st.cache_data(show_spinner="Estimating regressions for the selected period...")
def regressions_for(start: str, end: str, tickers: tuple[str, ...]):
    returns, factors = load_inputs()
    s, e = pd.Period(start, "M"), pd.Period(end, "M")
    res = fm.run_all_models(returns, factors, s, e, list(tickers))
    summary = fm.model_summary_table(res)
    coefs = fm.coefficients_table(res)
    attribution = ra.attribution_table(res, factors["RF"], "FFC")
    perf_window = pf.ResearchWindow(start=s, end=e, months=(e - s).n + 1)
    perf = pf.performance_table(returns[list(tickers)], factors, perf_window,
                                benchmark="VOO" if "VOO" in tickers else tickers[0])
    return summary, coefs, attribution, perf


_chart_counter = {"n": 0}


def show_chart(fig, **kwargs) -> None:
    """st.plotly_chart with a unique, render-order-stable key (avoids duplicate-ID errors)."""
    _chart_counter["n"] += 1
    st.plotly_chart(fig, key=f"chart_{_chart_counter['n']}", **kwargs)


def table_view(df: pd.DataFrame, label: str = "Table view", fmt: dict | None = None) -> None:
    with st.expander(label):
        st.dataframe(df.style.format(fmt or {}, na_rep="-") if fmt else df, width="stretch")


def pct(x: float, d: int = 2) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{d}%}"


def ui_mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


MODE = ui_mode()
meta = load_json("analysis_metadata")
if not meta:
    st.error("No analysis outputs found. Run `python run_pipeline.py all` first, then reload.")
    st.stop()

returns, factors = load_inputs()
all_months = [str(m) for m in returns.index if m <= pd.Period(meta["factors_last_month"], "M")]

# ============================================================================= sidebar filters
with st.sidebar:
    st.header("Filters")
    cat_choice = st.multiselect("Fund category", list(CAT_LABEL), default=list(CAT_LABEL),
                                format_func=lambda c: CAT_LABEL[c])
    available = [t for t, c in CATS.items() if c in cat_choice]
    tickers = st.multiselect("Funds", available, default=available)
    start_default = all_months.index(meta["window_start"]) if meta["window_start"] in all_months else 0
    date_range = st.select_slider("Date range (month)", options=all_months,
                                  value=(meta["window_start"], meta["window_end"]))
    model = st.radio("Regression model", ["CAPM", "FF3", "FFC"], index=2, horizontal=True)
    use_hac = st.toggle("Newey-West (HAC) standard errors", value=True,
                        help="Off = classical OLS standard errors (baseline).")
    amount = st.number_input("Hypothetical investment ($)", min_value=1000, max_value=10_000_000,
                             value=10_000, step=1000)
    st.divider()
    st.caption(f"Last data refresh: {(meta.get('last_refresh') or 'unknown')[:19].replace('T', ' ')} UTC")
    st.caption(f"Analysis run: {meta['analysis_run_at'][:19].replace('T', ' ')} UTC")
    if READ_ONLY:
        st.caption("Read-only hosted copy: results are refreshed by re-running the pipeline locally "
                   "and pushing to GitHub.")
    elif st.button("Refresh data now", help="Re-download stale data (cache-aware) and re-run all analyses."):
        with st.spinner("Refreshing data and re-running the analysis (this can take a few minutes)..."):
            import run_pipeline
            run_pipeline.main(["all"])
        st.cache_data.clear()
        st.rerun()

if not tickers:
    st.warning("Select at least one fund.")
    st.stop()

start, end = date_range
n_months = (pd.Period(end, "M") - pd.Period(start, "M")).n + 1
is_primary = (start, end) == (meta["window_start"], meta["window_end"])
if n_months < 36:
    st.warning(f"The selected range has only {n_months} months: regression estimates will be very noisy "
               "(the primary research window is 60 months).")
missing = [t for t in tickers if returns.loc[pd.Period(start, "M"):pd.Period(end, "M"), t].isna().any()]
if missing:
    st.error(f"No complete return history in this range for: {', '.join(missing)}. Narrow the range "
             "or deselect them - gaps are never filled.")
    st.stop()

summary, coefs, attribution, perf = regressions_for(start, end, tuple(tickers))
se_suffix = "_hac" if use_hac else ""
se_label = "HAC" if use_hac else "classical"

st.title("Do active funds earn their fees? A factor-based performance study")
st.caption(f"Period shown: **{start} to {end}** ({n_months} months)"
           + (" - primary research window" if is_primary else " - custom range (results differ from the report)")
           + ". Returns are monthly total returns net of fund expenses.")

tabs = st.tabs(["Market overview", "Performance", "Factor analysis", "Fees", "Fund capacity",
                "Fund explorer", "Data quality & sources"])

# ============================================================================= overview
with tabs[0]:
    c = st.columns(4)
    c[0].metric("Funds analysed", len(tickers))
    c[1].metric("Latest factor month", meta["factors_last_month"])
    c[2].metric("Latest fund-return month", meta["returns_last_month"])
    c[3].metric("Validation checks passed",
                f"{meta['validation_counts'].get('PASS', 0)} / {sum(meta['validation_counts'].values())}")
    st.markdown(
        "The research window ends at the latest month for which **all funds and the Fama-French factors** "
        f"have data (factors are published with a lag). Capacity analysis status: *{meta['capacity_status']}*.")
    grp = perf.assign(category=[CAT_LABEL[CATS[t]] for t in perf.index]).groupby("category")
    agg = grp[["cagr", "annualized_volatility", "sharpe_ratio", "max_drawdown"]].mean()
    ffc_s = summary[summary["model"] == "FFC"].set_index("ticker")
    agg["avg_ffc_alpha"] = ffc_s.assign(category=[CAT_LABEL[CATS[t]] for t in ffc_s.index]).groupby("category")["alpha_annual"].mean()
    agg["n_funds"] = grp.size()
    st.subheader("Strategy comparison (equal-weighted averages within each category)")
    st.dataframe(agg.style.format({"cagr": "{:.2%}", "annualized_volatility": "{:.2%}", "sharpe_ratio": "{:.2f}",
                                   "max_drawdown": "{:.2%}", "avg_ffc_alpha": "{:+.2%}"}), width="stretch")
    uni = load_table("fund_universe")
    if not uni.empty:
        st.subheader("Fund universe")
        st.dataframe(uni.loc[[t for t in uni.index if t in tickers]], width="stretch")

# ============================================================================= performance
with tabs[1]:
    wealth = pf.cumulative_wealth(returns[tickers], pd.Period(start, "M"), pd.Period(end, "M"))
    show_chart(viz.cumulative_returns(wealth, CATS, MODE), theme=None, width="stretch")
    table_view(wealth.set_axis(wealth.index.astype(str)), fmt={t: "{:.3f}" for t in wealth.columns})
    col1, col2 = st.columns(2)
    with col1:
        show_chart(viz.ranked_bars(perf["cagr"], CATS, MODE, "Compound annual growth rate (CAGR)"),
                        theme=None, width="stretch")
    with col2:
        show_chart(viz.risk_return_scatter(perf, CATS, MODE), theme=None, width="stretch")
    if "cagr_minus_benchmark" in perf:
        show_chart(viz.ranked_bars(perf["cagr_minus_benchmark"], CATS, MODE,
                                        "CAGR minus VOO CAGR (percentage points per year)", fmt="+.1%"),
                        theme=None, width="stretch")
    st.caption("Annualized arithmetic return = 12 x average monthly return. CAGR = geometric (compound) growth rate; "
               "it is lower than the arithmetic figure because of volatility drag.")
    table_view(perf, "Performance metrics table", fmt={c: "{:.2%}" for c in perf.columns
                                                       if c not in ("n_months", "sharpe_ratio", "correlation_with_benchmark")}
               | {"sharpe_ratio": "{:.2f}", "correlation_with_benchmark": "{:.3f}"})

# ============================================================================= factors
with tabs[2]:
    show_chart(viz.alpha_comparison(summary, MODE, hac=use_hac), theme=None, width="stretch")
    st.caption("A filled marker means alpha is statistically different from zero at the 5% level. A positive but "
               "insignificant alpha is **not** evidence of skill.")
    c1, c2 = st.columns([3, 2])
    with c1:
        show_chart(viz.beta_small_multiples(summary, CATS, model, MODE, coefs), theme=None, width="stretch")
    with c2:
        show_chart(viz.beta_heatmap(summary, model, MODE), theme=None, width="stretch")
    sm_view = summary[summary["model"] == model].set_index("ticker")[
        ["alpha_annual", f"alpha_ci_low_annual{se_suffix}", f"alpha_ci_high_annual{se_suffix}",
         "alpha_t" if not use_hac else "alpha_t_hac", f"alpha_p{se_suffix}", "interpretation",
         "beta_MKT_RF", "beta_SMB", "beta_HML", "beta_UMD", "r_squared", "adj_r_squared", "nobs"]]
    st.subheader(f"{model} regression results ({se_label} standard errors)")
    st.dataframe(sm_view.style.format({c: "{:+.2%}" for c in sm_view.columns if c.startswith("alpha_") and "annual" in c}
                                      | {c: "{:.3f}" for c in ("beta_MKT_RF", "beta_SMB", "beta_HML", "beta_UMD",
                                                               "r_squared", "adj_r_squared", f"alpha_p{se_suffix}")}
                                      | {"alpha_t": "{:.2f}", "alpha_t_hac": "{:.2f}"}, na_rep="-"), width="stretch")
    table_view(coefs[coefs["model"] == model], "All coefficients with standard errors, t, p and 95% CIs")
    st.subheader("Return attribution (FFC)")
    pick = st.selectbox("Fund", tickers, key="wf_fund")
    show_chart(viz.attribution_waterfall(attribution.loc[pick], pick, MODE), theme=None, width="stretch")
    st.caption(f"Reconciliation error (return - factors - alpha): {attribution.loc[pick, 'reconciliation_error']:.1e}. "
               "Each factor contribution = beta x average factor return x 12.")
    table_view(attribution, "Attribution table", fmt={c: "{:+.2%}" for c in attribution.columns
                                                      if c not in ("model", "reconciliation_error")})

# ============================================================================= fees
with tabs[3]:
    expenses = load_table("expenses")
    if expenses.empty:
        st.info("Expense data unavailable.")
    else:
        ex = expenses.loc[[t for t in tickers if t in expenses.index]].copy()
        ffc = summary[summary["model"] == "FFC"].set_index("ticker")
        ex["annual_cost"] = ex["expense_ratio"] * amount
        ex["net_ffc_alpha"] = ffc["alpha_annual"]
        ex["approx_gross_alpha"] = ex["net_ffc_alpha"] + ex["expense_ratio"]
        c1, c2 = st.columns(2)
        with c1:
            show_chart(viz.ranked_bars(ex["expense_ratio"], CATS, MODE, "Expense ratio", fmt=".2%"),
                            theme=None, width="stretch")
        with c2:
            show_chart(viz.ranked_bars(ex["annual_cost"], CATS, MODE,
                                            f"Estimated annual expenses on ${amount:,.0f}", fmt="$,.0f"),
                            theme=None, width="stretch")
        st.markdown("Returns are already **net of expenses**, so the estimated alpha is net alpha. "
                    "*Approximate gross alpha = net alpha + expense ratio* (ignores trading costs and fee changes).")
        st.dataframe(ex[["category", "expense_ratio", "annual_cost", "net_ffc_alpha", "approx_gross_alpha",
                         "management_fee", "turnover", "expense_source", "expense_as_of"]]
                     .style.format({"expense_ratio": "{:.2%}", "annual_cost": "${:,.0f}", "net_ffc_alpha": "{:+.2%}",
                                    "approx_gross_alpha": "{:+.2%}", "management_fee": "{:.2%}", "turnover": "{:.0%}"},
                                   na_rep="-"), width="stretch")
        st.subheader("Active vs passive comparisons")
        from src.fee_analysis import pair_comparison
        pairs = pair_comparison(perf, summary, expenses, amount=float(amount))
        if pairs.empty:
            st.info("Select both funds of a pair to see the comparison.")
        else:
            st.dataframe(pairs.style.format({c: "{:+.2%}" for c in pairs.columns if "difference" in c and "cost" not in c}
                                            | {c: "{:.2%}" for c in pairs.columns if c.startswith(("cagr_f", "cagr_c", "ffc_alpha_f", "ffc_alpha_c", "expense_ratio_f", "expense_ratio_c"))}
                                            | {f"extra_annual_cost_per_{int(amount)}": "${:,.0f}", "ffc_alpha_p_hac_fund": "{:.3f}"},
                                            na_rep="-"), width="stretch")
            st.caption("SPSCX has no passive small-cap value comparator in the approved universe.")

# ============================================================================= capacity
with tabs[4]:
    st.markdown("**Theory (Berk & Green; Song 2020):** gross alpha = skill - scale sensitivity x AUM; net alpha = "
                "gross alpha - fees; equilibrium AUM is where expected net alpha = 0. Passive funds are excluded.")
    cap = load_table("capacity_classification", index_col=None)
    panel = load_table("capacity_panel")
    if cap.empty or panel.empty:
        st.warning(f"Capacity analysis unavailable: {meta['capacity_status']}")
    else:
        panel.index = pd.PeriodIndex(panel.index.astype(str), freq="M")
        act = [t for t in tickers if CATS[t] == "active" and t in set(panel["ticker"])]
        if act:
            show_chart(viz.aum_small_multiples(panel[panel["ticker"].isin(act)], MODE), theme=None, width="stretch")
        show = cap[cap["ticker"].isin(act)] if act else cap
        cols = [c for c in ["ticker", "classification", "reason", "nobs", "period", "net_intercept_annual",
                            "scale_sensitivity_annual_per_bn", "scale_p_hac", "current_aum_usd",
                            "equilibrium_aum_usd", "equilibrium_ci_low_usd", "equilibrium_ci_high_usd",
                            "expected_net_alpha_at_current_aum_annual"] if c in show.columns]
        st.dataframe(show[cols].style.format({"net_intercept_annual": "{:+.2%}", "scale_sensitivity_annual_per_bn": "{:+.4%}",
                                              "scale_p_hac": "{:.3f}", "current_aum_usd": "${:,.0f}",
                                              "equilibrium_aum_usd": "${:,.0f}", "equilibrium_ci_low_usd": "${:,.0f}",
                                              "equilibrium_ci_high_usd": "${:,.0f}",
                                              "expected_net_alpha_at_current_aum_annual": "{:+.2%}"}, na_rep="-"),
                     width="stretch")
        st.caption(cap["caveats"].iloc[0])
        growth = load_table("aum_growth", index_col=None)
        if not growth.empty:
            table_view(growth, "AUM growth decomposition (market return vs net new money)")
        pick = st.selectbox("Fund", act or list(cap["ticker"]), key="cap_fund")
        c1, c2 = st.columns(2)
        with c1:
            show_chart(viz.aum_vs_abnormal(panel, pick, MODE), theme=None, width="stretch")
        with c2:
            roll = load_table("rolling_alpha_ffc_36m")
            if not roll.empty:
                r = roll[roll["ticker"] == pick].drop(columns="ticker")
                r.index = pd.PeriodIndex(r.index.astype(str), freq="M")
                show_chart(viz.rolling_alpha_chart(r, pick, MODE), theme=None, width="stretch")
        extra = load_json("capacity_pooled_and_flows")
        if extra:
            with st.expander("Pooled scale regression and investor-flow tests (exploratory)"):
                st.json(extra)

# ============================================================================= explorer
with tabs[5]:
    pick = st.selectbox("Select a fund", tickers, key="explorer")
    uni = load_table("fund_universe")
    info = uni.loc[pick] if not uni.empty and pick in uni.index else pd.Series(dtype=object)
    st.subheader(f"{pick} - {info.get('name', '')}")
    p = perf.loc[pick]
    c = st.columns(5)
    c[0].metric("CAGR", pct(p["cagr"]))
    c[1].metric("Arithmetic return", pct(p["annualized_arithmetic_return"]))
    c[2].metric("Volatility", pct(p["annualized_volatility"]))
    c[3].metric("Sharpe", f"{p['sharpe_ratio']:.2f}")
    c[4].metric("Max drawdown", pct(p["max_drawdown"]))
    res_m = summary[(summary["ticker"] == pick) & (summary["model"] == model)].iloc[0]
    ex_all = load_table("expenses")
    er = ex_all.loc[pick, "expense_ratio"] if pick in ex_all.index else np.nan
    aum_tbl = load_table("current_aum")
    # ---- generated interpretation (rule-based, from the numbers above)
    lines = [f"Over {start} to {end}, {pick} returned {pct(p['cagr'])} per year (CAGR) versus "
             f"{pct(perf.loc['VOO', 'cagr']) if 'VOO' in perf.index else 'n/a'} for VOO."]
    lines.append(f"Its {model} alpha is {res_m['alpha_annual']:+.2%} per year ({se_label} p = "
                 f"{res_m['alpha_p' + se_suffix]:.3f}): {res_m['interpretation'].lower()}.")
    if model != "CAPM":
        bet = {f: res_m[f"beta_{f}"] for f in fm.MODELS[model]}
        tilt = max((f for f in bet if f != "MKT_RF"), key=lambda f: abs(bet[f]))
        lines.append(f"Market beta {bet['MKT_RF']:.2f}; the largest style tilt is {viz.FACTOR_LABELS[tilt]} "
                     f"({bet[tilt]:+.2f}). R-squared {res_m['r_squared']:.2f} means {res_m['r_squared']:.0%} of monthly "
                     "return variation is explained by the factors.")
    if CATS[pick] == "active" and not np.isnan(er):
        lines.append(f"With an expense ratio of {er:.2%}, the approximate gross alpha is "
                     f"{res_m['alpha_annual'] + er:+.2%} (approximation).")
    st.info(" ".join(lines))
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Fund facts**")
        # object dtype so text, numbers and dates can share the one 'value' column
        facts = info.astype(object).to_frame("value") if not info.empty else pd.DataFrame(columns=["value"], dtype=object)
        if pick in aum_tbl.index:
            for k, v in aum_tbl.loc[pick].items():
                facts.loc[k] = [f"${v:,.0f}" if k == "aum_usd" and pd.notna(v) else v]
        if pick in ex_all.index:
            for k in ("expense_ratio", "management_fee", "turnover", "expense_source", "expense_as_of"):
                facts.loc[k] = [ex_all.loc[pick, k]]
        st.dataframe(facts.astype(str), width="stretch")
    with c2:
        st.markdown(f"**{model} coefficients**")
        cf = coefs[(coefs["ticker"] == pick) & (coefs["model"] == model)].set_index("term")
        st.dataframe(cf[["coef", "se" + se_suffix, "t" + se_suffix, "p" + se_suffix,
                         "ci_low" + se_suffix, "ci_high" + se_suffix]].style.format("{:.4f}"), width="stretch")
        st.caption("Alpha rows are annualized; betas are unitless.")
    show_chart(viz.attribution_waterfall(attribution.loc[pick], pick, MODE), theme=None, width="stretch")
    roll = load_table("rolling_alpha_ffc_36m")
    if not roll.empty and pick in set(roll["ticker"]):
        r = roll[roll["ticker"] == pick].drop(columns="ticker")
        r.index = pd.PeriodIndex(r.index.astype(str), freq="M")
        show_chart(viz.rolling_alpha_chart(r, pick, MODE), theme=None, width="stretch")
    panel = load_table("capacity_panel")
    if not panel.empty and pick in set(panel["ticker"]):
        g = panel[panel["ticker"] == pick]
        g.index = pd.PeriodIndex(g.index.astype(str), freq="M")
        show_chart(viz.aum_small_multiples(g, MODE), theme=None, width="stretch")

# ============================================================================= data quality
with tabs[6]:
    val = load_table("validation_report", index_col=None)
    if not val.empty:
        counts = val["status"].value_counts()
        st.write(" | ".join(f"**{k}**: {v}" for k, v in counts.items()))
        status_filter = st.multiselect("Show status", ["FAIL", "WARN", "INFO", "PASS"], default=["FAIL", "WARN", "INFO"])
        st.dataframe(val[val["status"].isin(status_filter)], width="stretch", hide_index=True)
    off = load_table("official_return_reconciliation", index_col=None)
    if not off.empty:
        st.subheader("Yahoo-derived vs fund-reported (N-PORT) monthly returns")
        st.dataframe(off, width="stretch", hide_index=True)
    st.subheader("Data provenance manifest")
    man_file = path("manifest")
    if man_file.exists():
        man = pd.DataFrame.from_dict(json.loads(man_file.read_text(encoding="utf-8")), orient="index")
        keep = [c for c in ["description", "source_url", "retrieved_at", "period_start", "period_end", "frequency",
                            "units", "transformation", "local_path"] if c in man.columns]
        man = man[keep]
        hide_filings = st.checkbox("Hide individual EDGAR filings", value=True)
        if hide_filings:
            man = man[~man.index.str.startswith(("nport_", "prosp_", "index_", "browse_"))]
        st.dataframe(man, width="stretch")
    st.caption(f"Project folder: {ROOT}")
