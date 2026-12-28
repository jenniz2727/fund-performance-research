"""Command-line entry point.

    python run_pipeline.py refresh   # download / update data (uses the cache when fresh)
    python run_pipeline.py analyze   # run all analyses on the cached data and write outputs/
    python run_pipeline.py all       # refresh then analyze  (default)
    python run_pipeline.py all --force        # ignore cache freshness and re-download
    python run_pipeline.py refresh --no-edgar # skip SEC EDGAR
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import data_validation as dv
from src import factor_models as fm
from src import fee_analysis as fa
from src import fund_capacity as fc
from src import performance as pf
from src import return_attribution as ra
from src.config import fund_by_ticker, load_funds, path
from src.data_collection import _read_yahoo_csv, refresh_all
from src.provenance import Manifest, utc_now

log = logging.getLogger("pipeline")


def _save(df: pd.DataFrame, name: str, index: bool = True) -> None:
    out = df.copy()
    if isinstance(out.index, pd.PeriodIndex):
        out.index = out.index.astype(str)
    out.to_csv(path("tables") / f"{name}.csv", index=index)


def current_aum() -> pd.DataFrame:
    """Latest AUM per fund: N-PORT series net assets when available, else Yahoo snapshot."""
    rows = []
    nport = fc.load_nport()
    snaps_file = path("processed") / "yahoo_snapshots.json"
    snaps = json.loads(snaps_file.read_text(encoding="utf-8")) if snaps_file.exists() else {}
    for f in load_funds():
        t = f["ticker"]
        row = {"ticker": t, "aum_usd": np.nan, "aum_as_of": None, "aum_source": None, "aum_definition": None}
        if nport is not None:
            a = nport[0][nport[0]["ticker"] == t].dropna(subset=["net_assets"]).sort_values("month")
            if not a.empty:
                last = a.iloc[-1]
                row.update(aum_usd=float(last["net_assets"]), aum_as_of=str(last["month"]),
                           aum_source=f"SEC Form N-PORT {last['accession']}",
                           aum_definition="series net assets (all share classes)")
        if pd.isna(row["aum_usd"]):
            snap = snaps.get(t) or {}
            ta = (snap.get("info") or {}).get("totalAssets")
            if ta:
                row.update(aum_usd=float(ta), aum_as_of=(snap.get("retrieved_at") or "")[:10],
                           aum_source="Yahoo Finance snapshot (fallback)",
                           aum_definition="Yahoo 'totalAssets' (definition not disclosed; may be fund-level)")
        rows.append(row)
    return pd.DataFrame(rows).set_index("ticker")


def universe_table() -> pd.DataFrame:
    snaps_file = path("processed") / "yahoo_snapshots.json"
    snaps = json.loads(snaps_file.read_text(encoding="utf-8")) if snaps_file.exists() else {}
    ids_file = path("processed") / "sec_identifiers.csv"
    ids = pd.read_csv(ids_file).set_index("ticker") if ids_file.exists() else pd.DataFrame()
    rows = []
    for f in load_funds():
        t = f["ticker"]
        info = (snaps.get(t) or {}).get("info", {})
        facts = f.get("facts") or {}
        row = {
            "ticker": t, "category": f["category"], "style": f.get("style"),
            "name": facts.get("official_name") or info.get("longName"),
            "share_class": facts.get("share_class"),
            "fund_family": info.get("fundFamily") or (snaps.get(t) or {}).get("fund_overview", {}).get("family"),
            "vehicle": info.get("quoteType"),
            "benchmark": facts.get("benchmark"),
            "objective": facts.get("objective"),
            "inception_date": facts.get("inception_date"),
            "managers": facts.get("managers"),
            "status": facts.get("status"),
            "facts_source": facts.get("source"),
            "comparison": f.get("comparison"),
        }
        if not ids.empty and t in ids.index:
            row.update(sec_cik=ids.loc[t, "cik"], sec_series_id=ids.loc[t, "series_id"],
                       sec_class_id=ids.loc[t, "class_id"])
        rows.append(row)
    return pd.DataFrame(rows).set_index("ticker")


def analyze() -> dict:
    manifest = Manifest()
    rep = dv.ValidationReport()
    factors = pf.load_factors()
    returns = pf.load_fund_returns()
    adj = pd.read_csv(path("processed") / "fund_returns_adjclose_monthly.csv", index_col=0)
    adj.index = pd.PeriodIndex(adj.index.astype(str), freq="M")
    window = pf.select_window(returns, factors)
    log.info("Research window: %s", window.label())

    # ---------------------------------------------------------------- validation of inputs
    retrieved = pd.Timestamp(utc_now().date())
    for t in returns.columns:
        f = path("raw") / "yahoo" / f"{t}_daily.csv"
        dv.check_daily_history(rep, t, _read_yahoo_csv(f) if f.exists() else pd.DataFrame(), retrieved)
    dv.check_monthly_returns(rep, returns, adj, window.start, window.end)
    dv.check_factor_alignment(rep, factors, window.start, window.end)
    dv.check_cagr_vs_published(rep, returns)

    # ---------------------------------------------------------------- performance
    perf = pf.performance_table(returns, factors, window)
    _save(perf, "performance_metrics")
    wealth = pf.cumulative_wealth(returns, window.start, window.end)
    _save(wealth, "cumulative_wealth_window")

    # ---------------------------------------------------------------- factor models
    results = fm.run_all_models(returns, factors, window.start, window.end)
    coefs = fm.coefficients_table(results)
    summary = fm.model_summary_table(results)
    _save(coefs, "regression_coefficients", index=False)
    _save(summary, "regression_summary", index=False)
    dv.check_regressions(rep, summary)

    # ---------------------------------------------------------------- attribution
    attribution = ra.attribution_table(results, factors["RF"], model="FFC")
    _save(attribution, "return_attribution_ffc")
    dv.check_attribution(rep, attribution)

    # ---------------------------------------------------------------- fees
    expenses = fa.expense_table()
    _save(expenses, "expenses")
    fee_tbl = fa.fee_value_table(expenses, summary)
    _save(fee_tbl, "fee_value")
    pairs = fa.pair_comparison(perf, summary, expenses)
    _save(pairs, "pair_comparisons", index=False)
    expo = fa.exposure_check(summary)
    if not expo.empty:
        pmap = coefs.set_index(["ticker", "model", "term"])
        expo["p_hac"] = [float(pmap.loc[(r.ticker, "FFC", r.factor), "p_hac"]) for r in expo.itertuples()]
        expo["tracking_error_vs_voo"] = [perf.loc[r.ticker, "tracking_error_vs_benchmark"] for r in expo.itertuples()]
    _save(expo, "exposure_check", index=False)

    aum = current_aum()
    _save(aum, "current_aum")
    comp = ra.comparison_table(perf, summary, attribution, expenses, aum["aum_usd"])
    _save(comp, "comparison_table")

    # ---------------------------------------------------------------- capacity & flows
    panel, recon_err = fc.build_fund_panel(returns, factors)
    snaps = json.loads((path("processed") / "yahoo_snapshots.json").read_text(encoding="utf-8"))
    nport = fc.load_nport()
    dv.check_aum(rep, recon_err, snaps, nport[0] if nport else None)
    official = dv.check_official_returns(rep, returns, nport[1] if nport else None, window.start, window.end)
    if not official.empty:
        _save(official, "official_return_reconciliation", index=False)
    capacity_status = "data unavailable: N-PORT AUM data not retrieved (set SEC_USER_AGENT and refresh)"
    if not panel.empty:
        _save(panel, "capacity_panel")
        if not recon_err.empty:
            _save(recon_err, "aum_reconstruction_errors", index=False)
        cap = fc.capacity_table(panel)
        _save(cap, "capacity_classification", index=False)
        _save(fc.aum_growth_table(panel), "aum_growth", index=False)
        pooled = fc.pooled_scale_regression(panel)
        flows = fc.flow_regressions(panel, returns, factors)
        panel_rows = flows.pop("panel_rows", None)
        if panel_rows is not None:
            panel_rows.assign(month=panel_rows["month"].astype(str)).to_csv(
                path("tables") / "flow_panel.csv", index=False)
        (path("tables") / "capacity_pooled_and_flows.json").write_text(
            json.dumps({"pooled_scale_regression": pooled, "flow_regressions": flows}, indent=2, default=str),
            encoding="utf-8")
        capacity_status = f"ok: {cap['ticker'].nunique()} active funds analysed"
    else:
        for name in ("capacity_classification", "aum_growth", "capacity_panel"):
            f = path("tables") / f"{name}.csv"
            if f.exists():
                f.unlink()

    # ---------------------------------------------------------------- rolling alpha (full history)
    roll_frames = []
    for t in returns.columns:
        ra_df = fm.rolling_alpha(returns[t].dropna(), factors, window=36, model="FFC")
        if not ra_df.empty:
            roll_frames.append(ra_df.assign(ticker=t))
    if roll_frames:
        _save(pd.concat(roll_frames), "rolling_alpha_ffc_36m")

    # ---------------------------------------------------------------- universe + metadata
    _save(universe_table(), "fund_universe")
    rep.save()
    meta = {
        "analysis_run_at": utc_now().isoformat(),
        "window_start": str(window.start), "window_end": str(window.end), "window_months": window.months,
        "funds_excluded_from_window": list(window.funds_excluded),
        "factors_last_month": str(factors.dropna().index.max()),
        "returns_last_month": str(returns.dropna(how="all").index.max()),
        "last_refresh": (manifest.get("last_refresh") or {}).get("retrieved_at"),
        "edgar_status": (manifest.get("last_refresh") or {}).get("edgar"),
        "capacity_status": capacity_status,
        "validation_counts": rep.frame()["status"].value_counts().to_dict(),
    }
    (path("tables") / "analysis_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    try:
        from src.visualizations import export_static_charts
        export_static_charts()
    except Exception as exc:  # charts are a convenience; never block the analysis
        log.warning("Static chart export failed: %s", exc)
    from src.report import write_report
    log.info("Findings report written to %s", write_report())
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="all", choices=["refresh", "analyze", "all"])
    parser.add_argument("--force", action="store_true", help="ignore cache freshness")
    parser.add_argument("--no-edgar", action="store_true", help="skip SEC EDGAR downloads")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.command in ("refresh", "all"):
        status = refresh_all(force=args.force, include_edgar=not args.no_edgar)
        print(json.dumps({k: v for k, v in status.items()}, indent=2))
    if args.command in ("analyze", "all"):
        meta = analyze()
        print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
