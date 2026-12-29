"""Automated data-quality and calculation checks.

Every check appends a row to a ValidationReport with status:
  PASS  - check satisfied
  WARN  - anomaly that is documented but does not invalidate the analysis
  FAIL  - problem that invalidates the affected result (shown prominently)
  INFO  - context (e.g. definitions) rather than a test
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import load_funds, load_settings, path


@dataclass
class ValidationReport:
    rows: list[dict] = field(default_factory=list)

    def add(self, check: str, scope: str, status: str, detail: str) -> None:
        self.rows.append({"check": check, "scope": scope, "status": status, "detail": detail})

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["check", "scope", "status", "detail"])

    def failures(self) -> pd.DataFrame:
        df = self.frame()
        return df[df["status"] == "FAIL"]

    def save(self) -> None:
        self.frame().to_csv(path("tables") / "validation_report.csv", index=False)


# ----------------------------------------------------------------------------- daily data
def check_daily_history(rep: ValidationReport, ticker: str, hist: pd.DataFrame,
                        retrieved: pd.Timestamp) -> None:
    if hist is None or hist.empty:
        rep.add("ticker validity", ticker, "FAIL", "no price history returned (invalid or delisted ticker?)")
        return
    rep.add("ticker validity", ticker, "PASS",
            f"{len(hist):,} daily rows {hist.index.min().date()} to {hist.index.max().date()}")
    dups = int(hist.index.duplicated().sum())
    rep.add("duplicate dates", ticker, "FAIL" if dups else "PASS", f"{dups} duplicated daily dates")
    weekend = int((hist.index.day_of_week >= 5).sum())
    if weekend:
        rep.add("weekend dates", ticker, "WARN", f"{weekend} daily rows dated on a weekend")
    stale_days = (retrieved.normalize() - hist.index.max()).days
    rep.add("data freshness", ticker, "WARN" if stale_days > 7 else "PASS",
            f"last observation {hist.index.max().date()} ({stale_days} days before retrieval)")
    close = hist["Close"].astype(float)
    if (close <= 0).any():
        rep.add("price sanity", ticker, "FAIL", "non-positive close prices present")
    dist = hist["Dividends"].fillna(0) + hist["Capital Gains"].fillna(0)
    tr = (close + dist) / close.shift(1) - 1
    jumps = tr[(tr.abs() > 0.25)]
    recent = jumps[jumps.index >= hist.index.max() - pd.DateOffset(years=7)]
    if len(recent):
        rep.add("suspicious price adjustments", ticker, "WARN",
                f"{len(recent)} daily total returns beyond +/-25% in last 7 years: "
                + ", ".join(f"{d.date()} ({v:+.1%})" for d, v in recent.head(5).items()))
    else:
        rep.add("suspicious price adjustments", ticker, "PASS", "no daily total return beyond +/-25% (last 7y)")


# ----------------------------------------------------------------------------- monthly data
def check_monthly_returns(rep: ValidationReport, returns: pd.DataFrame, adj_returns: pd.DataFrame,
                          window_start: pd.Period, window_end: pd.Period) -> None:
    n_req = load_settings()["analysis"]["window_months"]
    w = returns.loc[window_start:window_end]
    for t in returns.columns:
        r = w[t]
        missing = int(r.isna().sum())
        rep.add("missing observations", t, "FAIL" if missing else "PASS",
                f"{missing} missing months in research window {window_start}-{window_end}")
        rep.add("historical coverage", t, "PASS" if r.notna().sum() >= n_req else "FAIL",
                f"{int(r.notna().sum())} of {n_req} required months; full history starts {returns[t].first_valid_index()}")
        full = returns[t].dropna()
        if (full.abs() > 1).any():
            rep.add("return units", t, "FAIL", "monthly return magnitude > 100%: percent not converted?")
        elif full.abs().median() > 0.2:
            rep.add("return units", t, "FAIL", "median |monthly return| > 20%: units look like percent")
        else:
            rep.add("return units", t, "PASS", f"decimal units (median |r| = {full.abs().median():.4f})")
        if t in adj_returns:
            diff = (w[t] - adj_returns.loc[window_start:window_end, t]).abs()
            worst = diff.max()
            status = "PASS" if worst < 0.005 else "WARN"
            rep.add("total return vs Yahoo Adj Close", t, status,
                    f"mean |diff| {diff.mean()*100:.4f} pp, max {worst*100:.3f} pp ({diff.idxmax()})")


def check_factor_alignment(rep: ValidationReport, factors: pd.DataFrame, start: pd.Period, end: pd.Period) -> None:
    f = factors.loc[start:end]
    expected = pd.period_range(start, end, freq="M")
    missing = expected.difference(f.dropna().index)
    rep.add("fund/factor date alignment", "factors", "FAIL" if len(missing) else "PASS",
            f"{len(expected) - len(missing)} of {len(expected)} window months have all factors"
            + (f"; missing {list(map(str, missing))}" if len(missing) else ""))
    rf = f["RF"]
    ok = rf.between(-0.001, 0.02).all()
    rep.add("risk-free rate units", "factors", "PASS" if ok else "FAIL",
            f"monthly RF range {rf.min():.4f} to {rf.max():.4f} (decimal)")
    big = (f.drop(columns="RF").abs() > 0.5).any().any()
    rep.add("factor units", "factors", "FAIL" if big else "PASS",
            "factor returns in decimal units" if not big else "factor magnitude > 50%: percent not converted?")


# ----------------------------------------------------------------------------- official returns
def check_official_returns(rep: ValidationReport, returns: pd.DataFrame, nport_monthly: pd.DataFrame | None,
                           start: pd.Period, end: pd.Period) -> pd.DataFrame:
    """Compare our Yahoo-derived monthly returns to fund-reported N-PORT class returns."""
    cfg = load_settings()["analysis"]
    tol = cfg["official_return_tolerance"]
    vehicle = {f["ticker"]: f.get("vehicle", "mutual_fund") for f in load_funds()}
    rows = []
    if nport_monthly is None or nport_monthly.empty:
        rep.add("official return reconciliation", "all", "WARN",
                "N-PORT returns not available (SEC_USER_AGENT not set or EDGAR unreachable)")
        return pd.DataFrame()
    for t in returns.columns:
        n = nport_monthly[nport_monthly["ticker"] == t].set_index("month")["nport_class_return"].dropna()
        if n.empty:
            rep.add("official return reconciliation", t, "WARN", "no N-PORT class returns for this ticker")
            continue
        both = pd.concat([returns[t].rename("yahoo"), n.rename("nport")], axis=1, join="inner").dropna()
        both_w = both.loc[start:end]
        if both_w.empty:
            both_w = both
        signed = both_w["yahoo"] - both_w["nport"]
        diff = signed.abs()
        n_out = int((diff > tol).sum())
        cum_gap = ((1 + both_w["yahoo"]).cumprod() / (1 + both_w["nport"]).cumprod() - 1).abs().max()
        detail = (f"{len(diff)} overlapping months; mean |diff| {diff.mean()*100:.3f} pp, "
                  f"max {diff.max()*100:.3f} pp; {n_out} months beyond {tol*100:.2f} pp")
        if vehicle.get(t) == "etf":
            # Market-price vs NAV returns: single months may differ; bias and drift must not.
            ok = abs(signed.mean()) < cfg["etf_mean_diff_tolerance"] and cum_gap < cfg["etf_cumulative_gap_tolerance"]
            status = "PASS" if ok else "FAIL"
            detail = (f"ETF market-price returns vs N-PORT NAV returns. {detail}; mean signed diff "
                      f"{signed.mean()*100:+.4f} pp, max cumulative gap {cum_gap:.2%}, month-to-month "
                      f"autocorrelation {signed.autocorr():+.2f} (negative = premium/discount reverting)")
        else:
            status = "PASS" if n_out == 0 else ("WARN" if n_out <= max(2, 0.1 * len(diff)) else "FAIL")
        rep.add("official return reconciliation", t, status, detail)
        rows.append({"ticker": t, "vehicle": vehicle.get(t), "months_compared": len(diff),
                     "mean_abs_diff": diff.mean(), "mean_signed_diff": signed.mean(),
                     "max_abs_diff": diff.max(), "max_cumulative_gap": cum_gap,
                     "months_beyond_tolerance": n_out, "worst_month": str(diff.idxmax()),
                     "correlation": both_w["yahoo"].corr(both_w["nport"])})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- AUM
def check_aum(rep: ValidationReport, recon_errors: pd.DataFrame, snapshots: dict, nport_assets: pd.DataFrame | None) -> None:
    rep.add("AUM definition", "all", "INFO",
            "Capacity analysis uses SERIES-level net assets from Form N-PORT (all share classes of the "
            "fund). Yahoo 'totalAssets' is shown only as a dated snapshot and may use a different definition.")
    if recon_errors is not None and not recon_errors.empty:
        for t, g in recon_errors.groupby("ticker"):
            worst = g["relative_error"].abs().max()
            status = "PASS" if worst < 0.02 else "WARN"
            rep.add("AUM reconstruction vs reported quarter-end", t, status,
                    f"{len(g)} quarters; median |error| {g['relative_error'].abs().median():.2%}, max {worst:.2%}")
    if nport_assets is not None and not nport_assets.empty:
        for t, g in nport_assets.groupby("ticker"):
            latest = g.sort_values("month").iloc[-1]
            snap = (snapshots.get(t) or {}).get("info", {}).get("totalAssets")
            if snap:
                ratio = snap / latest["net_assets"]
                rep.add("AUM definition consistency", t, "PASS" if 0.8 < ratio < 1.25 else "WARN",
                        f"Yahoo totalAssets / N-PORT net assets ({latest['month']}) = {ratio:.2f}"
                        + ("" if 0.8 < ratio < 1.25 else " - definitions differ (share class vs series?)"))


# ----------------------------------------------------------------------------- regressions / attribution
def check_regressions(rep: ValidationReport, summary: pd.DataFrame) -> None:
    for _, r in summary.iterrows():
        cond = r["condition_number"]
        status = "PASS" if cond < 100 else "WARN"
        rep.add("regression rank / conditioning", f"{r['ticker']} {r['model']}", status,
                f"full rank; condition number {cond:.1f}; N = {r['nobs']}")


def check_attribution(rep: ValidationReport, attribution: pd.DataFrame) -> None:
    tol = load_settings()["analysis"]["attribution_tolerance"]
    for t, r in attribution.iterrows():
        e = r["reconciliation_error"]
        rep.add("return attribution reconciliation", t, "PASS" if abs(e) <= tol else "FAIL",
                f"arithmetic return - (factor-implied + alpha) = {e:.2e}")


def check_cagr_vs_published(rep: ValidationReport, perf_full: pd.DataFrame | None) -> None:
    """Placeholder hook: published-return reconciliation is done via N-PORT monthly returns
    (fund-reported) in check_official_returns; published calendar-year returns can be added to
    config/funds.yaml facts.calendar_year_returns and are compared here when present."""
    from .config import load_funds
    for f in load_funds():
        cy = (f.get("facts") or {}).get("calendar_year_returns")
        if not cy or perf_full is None or f["ticker"] not in perf_full.columns:
            continue
        r = perf_full[f["ticker"]].dropna()
        for year, published in cy.items():
            yr = r[r.index.year == int(year)]
            if len(yr) != 12:
                continue
            ours = float((1 + yr).prod() - 1)
            diff = ours - float(published)
            rep.add("calendar-year return vs published", f"{f['ticker']} {year}",
                    "PASS" if abs(diff) < 0.0025 else "WARN",
                    f"ours {ours:.2%} vs published {float(published):.2%} (diff {diff*100:+.2f} pp)")
