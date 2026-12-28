"""Chart builders shared by the Streamlit dashboard (Plotly) and static export (matplotlib).

Design rules (from the project's data-viz method):
* Identity color = fund CATEGORY (active / passive / smart beta), fixed across every chart.
  Three categorical slots are used because 12 funds exceed the 8 safe hues; tickers are shown
  as direct labels or in hover. Colors never follow rank, so filtering never repaints a fund.
* Different scales -> small multiples, never a dual axis.
* Diverging scales: blue (positive) <-> red (negative) with a neutral gray midpoint.
* Thin marks, hairline solid grid, text in text inks (never series colors).
* Palette: reference palette (slots 1-3 blue/orange/aqua), documented to pass all-pairs CVD
  checks in light and dark mode. Every chart in the dashboard also has a table view.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

CATEGORY_LABELS = {"active": "Active", "passive": "Passive index", "smart_beta": "Smart beta"}
FACTOR_LABELS = {"MKT_RF": "Market", "SMB": "Size (SMB)", "HML": "Value (HML)", "UMD": "Momentum (UMD)"}

THEMES: dict[str, dict[str, Any]] = {
    "light": {
        "surface": "#ffffff", "text": "#191919", "text2": "#666666", "grid": "#e7e7e7", "axis": "#c2c2c2",
        "cat": {"active": "#257de0", "passive": "#f47230", "smart_beta": "#00b894"},
        "pos": "#257de0", "neg": "#ec4647", "mid": "#efefef", "band": "rgba(37,125,224,0.15)",
        "total": "#666666",
    },
    "dark": {
        "surface": "#191919", "text": "#efefef", "text2": "#9c9c9c", "grid": "#303030", "axis": "#474747",
        "cat": {"active": "#338ced", "passive": "#e76624", "smart_beta": "#00a888"},
        "pos": "#338ced", "neg": "#eb6263", "mid": "#383838", "band": "rgba(51,140,237,0.22)",
        "total": "#9c9c9c",
    },
}
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"


def theme(mode: str = "light") -> dict[str, Any]:
    return THEMES["dark" if mode == "dark" else "light"]


def _layout(fig: go.Figure, mode: str, title: str = "", height: int = 420, **kw) -> go.Figure:
    th = theme(mode)
    fig.update_layout(
        title={"text": title, "font": {"size": 16, "color": th["text"]}, "x": 0, "xanchor": "left"},
        paper_bgcolor=th["surface"], plot_bgcolor=th["surface"],
        font={"family": FONT, "color": th["text2"], "size": 12},
        height=height, margin={"l": 60, "r": 30, "t": 60, "b": 50},
        hoverlabel={"font": {"family": FONT}},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "font": {"color": th["text2"]}},
        **kw,
    )
    fig.update_xaxes(showgrid=False, linecolor=th["axis"], tickcolor=th["axis"], zeroline=False)
    fig.update_yaxes(gridcolor=th["grid"], gridwidth=1, linecolor=th["axis"], zeroline=False)
    return fig


def spread_labels(values: dict[str, float], min_gap: float) -> dict[str, float]:
    """Nudge end-of-line label positions apart so no two are closer than ``min_gap``.

    Labels keep their vertical order: each crowded label is pushed up just far enough.
    """
    items = sorted(values.items(), key=lambda kv: kv[1])
    pos = [v for _, v in items]
    for i in range(1, len(pos)):
        if pos[i] - pos[i - 1] < min_gap:
            pos[i] = pos[i - 1] + min_gap
    return {k: p for (k, _), p in zip(items, pos)}


def _cat_color(category: str, mode: str) -> str:
    return theme(mode)["cat"].get(category, theme(mode)["text2"])


# ============================================================================= performance
def cumulative_returns(wealth: pd.DataFrame, categories: dict[str, str], mode: str = "light",
                       title: str = "Growth of $1 (total return, distributions reinvested)") -> go.Figure:
    th = theme(mode)
    fig = go.Figure()
    x = [str(p) for p in wealth.index]
    shown_cats: set[str] = set()
    label_ends = len(wealth.columns) <= 12
    ends = {t: float(wealth[t].dropna().iloc[-1]) for t in wealth.columns if wealth[t].notna().any()}
    span = (np.nanmax(wealth.values) - np.nanmin(wealth.values)) if wealth.size else 1.0
    label_y = spread_labels(ends, 0.035 * span) if ends else {}
    for t in wealth.columns:
        cat = categories.get(t, "")
        fig.add_trace(go.Scatter(
            x=x, y=wealth[t], mode="lines", name=CATEGORY_LABELS.get(cat, cat),
            legendgroup=cat, showlegend=cat not in shown_cats,
            line={"color": _cat_color(cat, mode), "width": 2},
            hovertemplate=f"<b>{t}</b> %{{x}}<br>$%{{y:.3f}}<extra></extra>",
        ))
        shown_cats.add(cat)
        if t in label_y and label_ends:
            fig.add_annotation(x=x[-1], y=label_y[t], text=t, showarrow=False,
                               xanchor="left", xshift=8, font={"color": th["text"], "size": 11})
    fig.add_hline(y=1.0, line={"color": th["axis"], "width": 1})
    fig = _layout(fig, mode, title, hovermode="closest")
    fig.update_yaxes(title="Value of $1", tickprefix="$")
    if label_ends:
        fig.update_layout(margin={"r": 70})
    return fig


def ranked_bars(values: pd.Series, categories: dict[str, str], mode: str = "light", title: str = "",
                fmt: str = ".1%", axis_title: str = "") -> go.Figure:
    """Horizontal ranked bars (one color per category, ticker on the axis)."""
    th = theme(mode)
    v = values.dropna().sort_values()
    fig = go.Figure(go.Bar(
        x=v.values, y=list(v.index), orientation="h",
        marker={"color": [_cat_color(categories.get(t, ""), mode) for t in v.index],
                "line": {"color": th["surface"], "width": 2}},
        customdata=[CATEGORY_LABELS.get(categories.get(t, ""), "") for t in v.index],
        hovertemplate="<b>%{y}</b> (%{customdata})<br>%{x:" + fmt + "}<extra></extra>",
    ))
    _category_legend(fig, categories, list(v.index), mode)
    fig = _layout(fig, mode, title, height=max(320, 28 * len(v) + 120), bargap=0.35)
    fig.update_xaxes(tickformat=fmt, title=axis_title, showgrid=True, gridcolor=th["grid"],
                     zeroline=True, zerolinecolor=th["axis"])
    fig.update_yaxes(showgrid=False)
    return fig


def _category_legend(fig: go.Figure, categories: dict[str, str], tickers: list[str], mode: str) -> None:
    """Legend-only dummy traces so bar charts show the category key."""
    for cat in dict.fromkeys(categories.get(t, "") for t in tickers):
        fig.add_trace(go.Bar(x=[None], y=[None], name=CATEGORY_LABELS.get(cat, cat),
                             marker={"color": _cat_color(cat, mode)}, showlegend=True, hoverinfo="skip",
                             orientation="h"))


def scatter_label_layout(x: pd.Series, y: pd.Series, merge_tol: float = 0.0025,
                         crowd_dx: float = 0.015, crowd_dy: float = 0.01) -> dict[str, tuple[str, str]]:
    """Label text and placement ('top'/'bottom') per point to avoid collisions.

    Points closer than ``merge_tol`` on both axes share one combined label (e.g. "FXAIX / VOO");
    a label whose space above-right is taken by a nearby point is placed below the marker.
    """
    out: dict[str, tuple[str, str]] = {}
    done: set[str] = set()
    for t in x.index:
        if t in done:
            continue
        twins = [u for u in x.index if u != t and u not in done
                 and abs(x[u] - x[t]) < merge_tol and abs(y[u] - y[t]) < merge_tol]
        crowded = any(0 <= x[u] - x[t] < crowd_dx and 0 < y[u] - y[t] < crowd_dy
                      for u in x.index if u != t and u not in twins)
        out[t] = (" / ".join([t] + twins), "bottom" if crowded else "top")
        for u in twins:
            out[u] = ("", "top")
            done.add(u)
        done.add(t)
    return out


def risk_return_scatter(perf: pd.DataFrame, categories: dict[str, str], mode: str = "light",
                        title: str = "Risk vs return (research window)") -> go.Figure:
    th = theme(mode)
    fig = go.Figure()
    labels = scatter_label_layout(perf["annualized_volatility"], perf["annualized_arithmetic_return"])
    for cat in dict.fromkeys(categories.get(t, "") for t in perf.index):
        sub = perf[[categories.get(t, "") == cat for t in perf.index]]
        fig.add_trace(go.Scatter(
            x=sub["annualized_volatility"], y=sub["annualized_arithmetic_return"], mode="markers+text",
            name=CATEGORY_LABELS.get(cat, cat), text=[labels[t][0] for t in sub.index],
            textposition=[f"{labels[t][1]} right" for t in sub.index],
            textfont={"color": th["text"], "size": 11},
            marker={"size": 11, "color": _cat_color(cat, mode), "line": {"color": th["surface"], "width": 2}},
            customdata=np.stack([sub["cagr"], sub["sharpe_ratio"], np.array(sub.index, dtype=object)], axis=1),
            hovertemplate=("<b>%{customdata[2]}</b><br>Volatility %{x:.1%}<br>Arithmetic return %{y:.1%}"
                           "<br>CAGR %{customdata[0]:.1%}<br>Sharpe %{customdata[1]:.2f}<extra></extra>"),
        ))
    fig = _layout(fig, mode, title, height=460)
    fig.update_xaxes(title="Annualized volatility", tickformat=".0%", showgrid=True, gridcolor=th["grid"])
    fig.update_yaxes(title="Annualized arithmetic return", tickformat=".0%")
    return fig


# ============================================================================= factors
def beta_small_multiples(summary: pd.DataFrame, categories: dict[str, str], model: str = "FFC",
                         mode: str = "light", coefs: pd.DataFrame | None = None) -> go.Figure:
    """One panel per factor; bars = funds colored by category; whiskers = 95% CI (classical)."""
    th = theme(mode)
    from .factor_models import MODELS
    facs = MODELS[model]
    s = summary[summary["model"] == model].set_index("ticker")
    fig = make_subplots(rows=1, cols=len(facs), shared_yaxes=True,
                        subplot_titles=[FACTOR_LABELS[f] for f in facs], horizontal_spacing=0.03)
    tickers = list(s.index)
    for i, f in enumerate(facs, start=1):
        err = None
        if coefs is not None:
            c = coefs[(coefs["model"] == model) & (coefs["term"] == f)].set_index("ticker").reindex(tickers)
            err = {"type": "data", "symmetric": False, "array": (c["ci_high"] - c["coef"]).values,
                   "arrayminus": (c["coef"] - c["ci_low"]).values, "color": th["text2"], "thickness": 1, "width": 3}
        fig.add_trace(go.Bar(
            x=s[f"beta_{f}"], y=tickers, orientation="h", showlegend=False, error_x=err,
            marker={"color": [_cat_color(categories.get(t, ""), mode) for t in tickers],
                    "line": {"color": th["surface"], "width": 1}},
            hovertemplate=f"<b>%{{y}}</b><br>{FACTOR_LABELS[f]} beta %{{x:.2f}}<extra></extra>",
        ), row=1, col=i)
        fig.add_vline(x=0, line={"color": th["axis"], "width": 1}, row=1, col=i)
        if f == "MKT_RF":
            fig.add_vline(x=1, line={"color": th["grid"], "width": 1}, row=1, col=i)
    _category_legend(fig, categories, tickers, mode)
    fig = _layout(fig, mode, f"Factor loadings ({model}); whiskers = 95% CI", height=max(380, 30 * len(tickers) + 140),
                  bargap=0.3)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=True, gridcolor=th["grid"])
    for ann in fig.layout.annotations:
        ann.font = {"color": th["text"], "size": 12}
    return fig


def beta_heatmap(summary: pd.DataFrame, model: str = "FFC", mode: str = "light") -> go.Figure:
    th = theme(mode)
    from .factor_models import MODELS
    facs = MODELS[model]
    s = summary[summary["model"] == model].set_index("ticker")
    z = s[[f"beta_{f}" for f in facs]].values
    lim = float(np.nanmax(np.abs(z))) if z.size else 1.0
    fig = go.Figure(go.Heatmap(
        z=z, x=[FACTOR_LABELS[f] for f in facs], y=list(s.index), zmid=0, zmin=-lim, zmax=lim,
        colorscale=[[0, th["neg"]], [0.5, th["mid"]], [1, th["pos"]]],
        text=np.round(z, 2), texttemplate="%{text:.2f}", textfont={"size": 11},
        xgap=2, ygap=2, colorbar={"title": "Beta", "outlinewidth": 0},
        hovertemplate="<b>%{y}</b> %{x}: %{z:.2f}<extra></extra>",
    ))
    fig = _layout(fig, mode, f"Factor exposure heatmap ({model})", height=max(380, 30 * len(s) + 140))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def alpha_comparison(summary: pd.DataFrame, mode: str = "light", hac: bool = True) -> go.Figure:
    """Annualized alpha with 95% CI, one panel per model; filled marker = significant (5%)."""
    th = theme(mode)
    models = ["CAPM", "FF3", "FFC"]
    fig = make_subplots(rows=1, cols=3, shared_yaxes=True, subplot_titles=models, horizontal_spacing=0.03)
    suffix = "_hac" if hac else ""
    for i, m in enumerate(models, start=1):
        s = summary[summary["model"] == m].set_index("ticker")
        sig = s[f"alpha_significant{suffix}"].astype(bool)
        lo, hi = s[f"alpha_ci_low_annual{suffix}"], s[f"alpha_ci_high_annual{suffix}"]
        fig.add_trace(go.Scatter(
            x=s["alpha_annual"], y=list(s.index), mode="markers", showlegend=(i == 1),
            name="Alpha (filled = significant at 5%)",
            error_x={"type": "data", "symmetric": False, "array": hi - s["alpha_annual"],
                     "arrayminus": s["alpha_annual"] - lo, "color": th["text2"], "thickness": 1, "width": 0},
            marker={"size": 10, "color": [th["pos"] if g else th["surface"] for g in sig],
                    "line": {"color": th["pos"], "width": 2}, "symbol": "circle"},
            customdata=np.stack([lo, hi, s[f"alpha_p{suffix}"]], axis=1),
            hovertemplate=("<b>%{y}</b> " + m + "<br>alpha %{x:.2%}/yr<br>95% CI %{customdata[0]:.2%} to "
                           "%{customdata[1]:.2%}<br>p = %{customdata[2]:.3f}<extra></extra>"),
        ), row=1, col=i)
        fig.add_vline(x=0, line={"color": th["axis"], "width": 1}, row=1, col=i)
    se = "Newey-West HAC" if hac else "classical OLS"
    fig = _layout(fig, mode, f"Annualized alpha with 95% CI ({se} standard errors)",
                  height=max(380, 30 * summary["ticker"].nunique() + 140))
    fig.update_xaxes(tickformat=".0%", showgrid=True, gridcolor=th["grid"])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    for ann in fig.layout.annotations:
        ann.font = {"color": th["text"], "size": 12}
    return fig


def attribution_waterfall(row: pd.Series, ticker: str, mode: str = "light") -> go.Figure:
    th = theme(mode)
    labels = ["Risk-free", "Market", "Size (SMB)", "Value (HML)", "Momentum (UMD)", "Net alpha", "Total return"]
    vals = [row["risk_free"], row["contrib_MKT_RF"], row["contrib_SMB"], row["contrib_HML"],
            row["contrib_UMD"], row["alpha"], row["annualized_arithmetic_return"]]
    fig = go.Figure(go.Waterfall(
        x=labels, y=vals, measure=["relative"] * 6 + ["total"],
        increasing={"marker": {"color": th["pos"]}}, decreasing={"marker": {"color": th["neg"]}},
        totals={"marker": {"color": th["total"]}},
        connector={"line": {"color": th["axis"], "width": 1}},
        text=[f"{v:+.2%}" if i < 6 else f"{v:.2%}" for i, v in enumerate(vals)], textposition="outside",
        textfont={"color": th["text"]},
        hovertemplate="%{x}: %{y:.2%}<extra></extra>",
    ))
    fig = _layout(fig, mode, f"{ticker}: annualized arithmetic return attribution (FFC)", height=430)
    fig.update_yaxes(tickformat=".0%", title="Contribution per year")
    return fig


def rolling_alpha_chart(df: pd.DataFrame, ticker: str, mode: str = "light") -> go.Figure:
    th = theme(mode)
    x = [str(p) for p in df.index]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x + x[::-1], y=list(df["ci_high"]) + list(df["ci_low"])[::-1], fill="toself",
                             fillcolor=th["band"], line={"width": 0}, hoverinfo="skip", name="95% CI"))
    fig.add_trace(go.Scatter(x=x, y=df["alpha_annual"], mode="lines", line={"color": th["pos"], "width": 2},
                             name="36-month FFC alpha", hovertemplate="%{x}: %{y:.2%}/yr<extra></extra>"))
    fig.add_hline(y=0, line={"color": th["axis"], "width": 1})
    fig = _layout(fig, mode, f"{ticker}: rolling 36-month Fama-French-Carhart alpha (annualized)",
                  hovermode="x unified")
    fig.update_yaxes(tickformat=".0%")
    return fig


# ============================================================================= fees & capacity
def aum_small_multiples(panel: pd.DataFrame, mode: str = "light") -> go.Figure:
    """Series-level AUM per active fund, independent y-axes (small multiples, not dual axis)."""
    th = theme(mode)
    tickers = list(dict.fromkeys(panel["ticker"]))
    n = len(tickers)
    fig = make_subplots(rows=n, cols=1, shared_xaxes=True, subplot_titles=tickers, vertical_spacing=0.06)
    for i, t in enumerate(tickers, start=1):
        g = panel[panel["ticker"] == t]
        x = [str(p) for p in g.index]
        fig.add_trace(go.Scatter(x=x, y=g["tna"] / 1e9, mode="lines", line={"color": th["pos"], "width": 2},
                                 showlegend=False, customdata=g["tna_source"],
                                 hovertemplate=f"<b>{t}</b> %{{x}}<br>$%{{y:,.2f}}bn (%{{customdata}})<extra></extra>"),
                      row=i, col=1)
        rep = g[g["tna_source"] == "reported"]
        fig.add_trace(go.Scatter(x=[str(p) for p in rep.index], y=rep["tna"] / 1e9, mode="markers",
                                 marker={"size": 8, "color": th["pos"], "line": {"color": th["surface"], "width": 2}},
                                 showlegend=(i == 1), name="Reported quarter-end (N-PORT)", hoverinfo="skip"),
                      row=i, col=1)
        fig.update_yaxes(tickprefix="$", ticksuffix="bn", row=i, col=1)
    fig = _layout(fig, mode, "Series net assets (AUM) - reported quarter-ends and reconstructed months",
                  height=170 * n + 80)
    for ann in fig.layout.annotations:
        ann.font = {"color": th["text"], "size": 12}
    return fig


def aum_vs_abnormal(panel: pd.DataFrame, ticker: str, mode: str = "light") -> go.Figure:
    """Lagged AUM vs that month's FFC-adjusted return (exploratory)."""
    th = theme(mode)
    from .factor_models import MODELS
    import statsmodels.api as sm
    g = panel[panel["ticker"] == ticker].dropna(subset=["excess", "tna_lag"] + MODELS["FFC"])
    if len(g) < 12:
        return _layout(go.Figure(), mode, f"{ticker}: not enough AUM history")
    X = sm.add_constant(g[MODELS["FFC"]])
    fit = sm.OLS(g["excess"], X).fit()
    abn = fit.resid + fit.params["const"]
    fig = go.Figure(go.Scatter(
        x=g["tna_lag"] / 1e9, y=abn, mode="markers",
        marker={"size": 8, "color": th["pos"], "line": {"color": th["surface"], "width": 2}},
        text=[str(p) for p in g.index],
        hovertemplate="%{text}<br>AUM(t-1) $%{x:,.2f}bn<br>abnormal return %{y:.2%}<extra></extra>",
        name="Month"))
    b = np.polyfit(g["tna_lag"] / 1e9, abn, 1)
    xs = np.linspace((g["tna_lag"] / 1e9).min(), (g["tna_lag"] / 1e9).max(), 20)
    fig.add_trace(go.Scatter(x=xs, y=np.polyval(b, xs), mode="lines", line={"color": th["text2"], "width": 2},
                             name="Least-squares line (descriptive)", hoverinfo="skip"))
    fig.add_hline(y=0, line={"color": th["axis"], "width": 1})
    fig = _layout(fig, mode, f"{ticker}: lagged AUM vs monthly FFC abnormal return (exploratory)")
    fig.update_xaxes(title="AUM at start of month ($bn)", showgrid=True, gridcolor=th["grid"])
    fig.update_yaxes(title="Abnormal return (alpha + residual)", tickformat=".1%")
    return fig


# ============================================================================= static export
def export_static_charts() -> list[str]:
    """Write PNG versions of the headline charts to outputs/charts (matplotlib, light mode)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from .config import load_funds, path
    th = theme("light")
    tables, charts = path("tables"), path("charts")
    cats = {f["ticker"]: f["category"] for f in load_funds()}
    written: list[str] = []
    plt.rcParams.update({"font.family": "sans-serif", "axes.edgecolor": th["axis"], "axes.labelcolor": th["text2"],
                         "xtick.color": th["text2"], "ytick.color": th["text2"], "axes.grid": True,
                         "grid.color": th["grid"], "grid.linewidth": 0.8, "axes.spines.top": False,
                         "axes.spines.right": False})

    def legend_handles():
        from matplotlib.patches import Patch
        return [Patch(color=th["cat"][c], label=CATEGORY_LABELS[c]) for c in ("active", "passive", "smart_beta")]

    perf = pd.read_csv(tables / "performance_metrics.csv", index_col=0)
    # 1. CAGR ranking
    v = perf["cagr"].sort_values()
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.barh(v.index, v.values, color=[th["cat"][cats[t]] for t in v.index], height=0.6, edgecolor="white", linewidth=2)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_title("Five-year CAGR (total return)", loc="left", color=th["text"])
    ax.grid(axis="y", visible=False)
    ax.legend(handles=legend_handles(), frameon=False, loc="lower right")
    fig.tight_layout(); fig.savefig(charts / "cagr_ranking.png", dpi=150); plt.close(fig)
    written.append("cagr_ranking.png")

    # 2. Risk/return scatter
    fig, ax = plt.subplots(figsize=(8, 5.5))
    labels = scatter_label_layout(perf["annualized_volatility"], perf["annualized_arithmetic_return"])
    for t, r in perf.iterrows():
        ax.scatter(r["annualized_volatility"], r["annualized_arithmetic_return"], s=70, color=th["cat"][cats[t]],
                   edgecolor="white", linewidth=2, zorder=3)
        text, where = labels[t]
        if text:
            ax.annotate(text, (r["annualized_volatility"], r["annualized_arithmetic_return"]),
                        xytext=(5, 5 if where == "top" else -12), textcoords="offset points", fontsize=9,
                        color=th["text"])
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_xlabel("Annualized volatility"); ax.set_ylabel("Annualized arithmetic return")
    ax.set_title("Risk vs return", loc="left", color=th["text"])
    ax.legend(handles=legend_handles(), frameon=False)
    fig.tight_layout(); fig.savefig(charts / "risk_return.png", dpi=150); plt.close(fig)
    written.append("risk_return.png")

    # 3. FFC alpha with HAC CI
    s = pd.read_csv(tables / "regression_summary.csv")
    s = s[s["model"] == "FFC"].set_index("ticker").iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 5.5))
    y = np.arange(len(s))
    ax.errorbar(s["alpha_annual"], y, xerr=[s["alpha_annual"] - s["alpha_ci_low_annual_hac"],
                                            s["alpha_ci_high_annual_hac"] - s["alpha_annual"]],
                fmt="none", ecolor=th["text2"], elinewidth=1)
    face = [th["pos"] if g else "white" for g in s["alpha_significant_hac"]]
    ax.scatter(s["alpha_annual"], y, s=60, facecolors=face, edgecolors=th["pos"], linewidths=2, zorder=3)
    ax.axvline(0, color=th["axis"], linewidth=1)
    ax.set_yticks(y, s.index); ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_title("Fama-French-Carhart alpha, annualized, 95% CI (HAC)\nfilled = significant at 5%",
                 loc="left", color=th["text"])
    fig.tight_layout(); fig.savefig(charts / "ffc_alpha_ci.png", dpi=150); plt.close(fig)
    written.append("ffc_alpha_ci.png")

    # 4. Beta heatmap
    s = pd.read_csv(tables / "regression_summary.csv")
    s = s[s["model"] == "FFC"].set_index("ticker")
    facs = ["MKT_RF", "SMB", "HML", "UMD"]
    z = s[[f"beta_{f}" for f in facs]].values
    lim = np.nanmax(np.abs(z))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("div", [th["neg"], th["mid"], th["pos"]])
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.imshow(z, cmap=cmap, vmin=-lim, vmax=lim, aspect="auto")
    ax.set_xticks(range(len(facs)), [FACTOR_LABELS[f] for f in facs]); ax.set_yticks(range(len(s)), s.index)
    ax.grid(False)
    for i in range(z.shape[0]):
        for j in range(z.shape[1]):
            ax.text(j, i, f"{z[i, j]:.2f}", ha="center", va="center", fontsize=9, color=th["text"])
    ax.set_title("FFC factor loadings", loc="left", color=th["text"])
    fig.tight_layout(); fig.savefig(charts / "beta_heatmap.png", dpi=150); plt.close(fig)
    written.append("beta_heatmap.png")

    # 5. Cumulative growth
    w = pd.read_csv(tables / "cumulative_wealth_window.csv", index_col=0)
    fig, ax = plt.subplots(figsize=(9, 5.5))
    x = pd.PeriodIndex(w.index, freq="M").to_timestamp(how="end")
    span = float(np.nanmax(w.values) - np.nanmin(w.values))
    label_y = spread_labels({t: float(w[t].iloc[-1]) for t in w.columns}, 0.03 * span)
    for t in w.columns:
        ax.plot(x, w[t], color=th["cat"][cats[t]], linewidth=1.6)
        ax.annotate(t, (x[-1], label_y[t]), xytext=(6, 0), textcoords="offset points", fontsize=8,
                    color=th["text"], va="center", annotation_clip=False)
    ax.axhline(1, color=th["axis"], linewidth=1)
    ax.set_title("Growth of $1 over the research window", loc="left", color=th["text"])
    ax.legend(handles=legend_handles(), frameon=False, loc="upper left")
    fig.tight_layout(); fig.savefig(charts / "cumulative_growth.png", dpi=150); plt.close(fig)
    written.append("cumulative_growth.png")
    return written
