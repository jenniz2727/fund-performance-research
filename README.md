# Factor-Based Performance Analysis of Active Mutual Funds and ETFs

Do actively managed mutual funds earn risk-adjusted returns that justify their fees, or can their
performance be replicated with cheap factor exposure? This project answers that for 12 real funds
using the CAPM, the Fama-French three-factor model, the Fama-French-Carhart four-factor model,
return attribution, fee analysis and a Berk-Green / Song (2020) fund-capacity framework. Everything
is reproducible from public data, with full provenance.

> **Results:** see [`outputs/research_findings.md`](outputs/research_findings.md) (generated from the
> validated output tables) and the interactive dashboard (`python -m streamlit run app.py`).

---

## 1. Research questions

1. Do active mutual funds generate statistically significant risk-adjusted abnormal returns (alpha)?
2. How much of each fund's return is explained by systematic factor exposure (market, size, value, momentum)?
3. Do active funds generate enough value to cover their expenses?
4. Do passive and smart-beta ETFs deliver their intended factor exposures?
5. Do active funds show decreasing returns to scale?
6. Is there evidence of a mismatch between fund size and managerial skill?

## 2. Fund universe (`config/funds.yaml`)

| Ticker | Fund | Category | Comparison fund (fees) |
|---|---|---|---|
| FCNTX | Fidelity Contrafund | Active | VOO |
| FMAGX | Fidelity Magellan Fund | Active | VOO |
| FBGRX | Fidelity Blue Chip Growth Fund | Active | VUG |
| VWNDX | Vanguard Windsor Fund (Investor) | Active | VTV |
| SPSCX | Sterling Capital Behavioral Small Cap Value Equity (Institutional) | Active | - (no passive small-value fund in universe) |
| FXAIX | Fidelity 500 Index Fund | Passive | VOO |
| VOO | Vanguard S&P 500 ETF | Passive | - |
| VTI | Vanguard Total Stock Market ETF (now "Vanguard Morningstar US Total Market"*) | Passive | - |
| VUG | Vanguard Growth ETF (now "Vanguard Morningstar US Growth"*) | Passive | - |
| VTV | Vanguard Value ETF (now "Vanguard Morningstar US Value"*) | Passive | - |
| SPMO | Invesco S&P 500 Momentum ETF | Smart beta | VOO |
| USMV | iShares MSCI USA Min Vol Factor ETF | Smart beta | VTI |

\* Vanguard renamed these ETFs and moved them from CRSP to Morningstar indexes; the tickers are
unchanged. Sources disagree on the switch date, so `funds.yaml` records the index change without one.

Each fund's `facts` block in `funds.yaml` holds its official name, share class, inception date,
benchmark, objective, managers and expense ratio. Every value comes from the sponsor's own fund page
or prospectus, with a source URL and an as-of date. Unverified facts are `null`; nothing is guessed.

Funds are added by appending an entry to `config/funds.yaml`; every analysis picks them up.

## 3. Theory in one page

**CAPM** (Lecture 13 notation):
`r_i,t − r_f,t = α_i + β_i (r_M,t − r_f,t) + ε_i,t`

**Fama-French three-factor (FF3):**
`r_i,t − r_f,t = α_i + b_i MKT_t + s_i SMB_t + h_i HML_t + ε_i,t`

**Fama-French-Carhart four-factor (FFC):** FF3 plus `k_i UMD_t` (momentum, up-minus-down).

Alpha is the return *not* explained by factor exposures. CAPM alpha can be manufactured by size or
value tilts, which is why the multi-factor alphas are the preferred skill measures. Beta can be
bought cheaply through index funds, so investors should pay for alpha, not beta.

**Decreasing returns to scale (Berk & Green 2004).** A skilled manager's gross alpha falls as assets
grow (`gross α = a − b·AUM`). Investors chase performance, money flows in until expected net alpha
is zero, and the manager captures the skill through fees (`salary = fee × AUM`). So a lack of
performance persistence does not prove a lack of skill.

**Scale-skill mismatch (Song 2020, *Journal of Finance*).** If investors cannot tell skill from
factor-driven returns, they reward funds for factor-related performance. Such funds become oversized,
which predicts negative future alpha, while overlooked skilled funds stay undersized.

## 4. Data sources and provenance

| Data | Source | Frequency | Notes |
|---|---|---|---|
| MKT-RF, SMB, HML, RF | [Ken French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), `F-F_Research_Data_Factors_CSV.zip` | Monthly | Percent → decimal; monthly block only |
| UMD (Mom) | Ken French, `F-F_Momentum_Factor_CSV.zip` | Monthly | |
| Prices, dividends, capital-gain distributions | Yahoo Finance via `yfinance` (`auto_adjust=False`) | Daily | Monthly total returns computed in this project |
| Current AUM / expense ratio fallback | Yahoo Finance snapshot | Point-in-time | Always labelled with retrieval date |
| Series net assets (AUM), monthly class returns, monthly flows | SEC EDGAR Form **N-PORT** (`primary_doc.xml`, fund-level section only) | Quarterly filing, 3 months of monthly data | Requires `SEC_USER_AGENT` |
| Expense ratio, management fee, turnover | SEC EDGAR 485BPOS / 497K **inline XBRL** risk/return summary | Per filing | Requires `SEC_USER_AGENT` |
| Ticker → CIK / series / class IDs | [SEC company_tickers_mf.json](https://www.sec.gov/files/company_tickers_mf.json) | Snapshot | |

`data/raw/manifest.json` records, for **every** download: source URL, UTC retrieval timestamp,
observation period, frequency, units, transformation and SHA-256. The dashboard's *Data quality &
sources* tab displays it.

Missing data are never filled with zeros, and historical figures are never shown as current. If a
source is unavailable the affected analysis reports "data unavailable" and the rest still runs.

## 5. Installation

Requires Python 3.12+ (developed on 3.14, Windows 11).

```powershell
cd fund-performance-research
py -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt   # runtime + tests/notebook; requirements.txt = runtime only
```

**SEC EDGAR contact (needed for AUM, flows and prospectus fees).** The SEC requires automated
clients to identify themselves with a contact email in the User-Agent. The project reads it from an
environment variable and never stores it in a file:

```powershell
setx SEC_USER_AGENT "FundPerformanceResearch your_email@example.edu"   # then open a new terminal
```

Without it the pipeline still runs and skips EDGAR; the capacity and flow analyses then report
"data unavailable".

## 6. Running and refreshing

```powershell
python run_pipeline.py all          # refresh data (cache-aware) + run every analysis
python run_pipeline.py refresh      # data only
python run_pipeline.py analyze      # analyses only, on cached data
python run_pipeline.py all --force  # ignore cache freshness, re-download everything
python -m streamlit run app.py      # dashboard (http://localhost:8501)
python -m pytest -q                 # tests
```

**Hosted dashboard (Streamlit Community Cloud).** The repository includes `data/processed/`, the
output tables and the provenance manifest, so the dashboard runs straight from GitHub with no
downloads. The hosted copy is read-only: the refresh button is hidden, and it is updated by running
`python run_pipeline.py all` locally and pushing to GitHub. Set `FPR_READ_ONLY=1` or `0` to override
the automatic detection.

**Caching** (`config/settings.yaml`):
- French files are re-checked after 7 days with a conditional request, so unchanged files return HTTP 304 and are not downloaded again.
- Yahoo data are refreshed after 1 day.
- The EDGAR filing index is refreshed after 7 days.
- Individual EDGAR filings are immutable and never downloaded twice.
- For N-PORT, only the fund-level section is streamed; the download stops at `</fundInfo>`, so large holdings lists are never fetched.

The dashboard reads only local outputs; its sidebar *Refresh data now* button re-runs the pipeline.

## 7. Methodology

### 7.1 Returns
- **Daily total return** = (Close_t + Dividend_t + CapitalGain_t) / Close_{t−1} − 1. Distributions are reinvested on the ex-date. Yahoo's Close is split-adjusted but not dividend-adjusted.
- **Monthly return** = product of (1 + daily return) within the month, minus 1. The inception month and the current incomplete month are dropped.
- Cross-checks: Yahoo Adj Close returns, and the **fund-reported monthly returns in Form N-PORT**.

### 7.2 Research window
The window covers the latest **60 completed months for which every fund has a return and the French factors are
published**. The end month is set by the data, not hardcoded. French factors lag by about two months,
so the window usually ends before the latest fund-return month.

### 7.3 Performance metrics (monthly decimal returns r, risk-free rf, n months)

| Metric | Formula |
|---|---|
| Annualized arithmetic return | 12 · mean(r) |
| CAGR (geometric) | (∏(1 + r))^(12/n) − 1 |
| Cumulative return | ∏(1 + r) − 1 |
| Annualized volatility | std(r) · √12 (sample std) |
| Sharpe ratio | 12 · mean(r − rf) / (std(r − rf) · √12) |
| Maximum drawdown | min_t (W_t / max_{s≤t} W_s − 1), W = growth of $1 |
| Relative to VOO | CAGR difference, arithmetic-return difference, tracking error = std(r − r_VOO)·√12 |

Arithmetic return ≥ CAGR always. The gap (≈ σ²/2) is volatility drag, and the project reports both.

### 7.4 Regressions
- OLS on monthly excess returns with `statsmodels`, for CAPM, FF3 and FFC.
- **Baseline:** classical OLS standard errors.
- **Robustness:** Newey-West HAC standard errors with lags = ⌊4(T/100)^(2/9)⌋ = 3 for T = 60, small-sample corrected.
- Reported per fund and model: monthly and annualized alpha (×12), betas, standard errors, t-statistics, p-values, 95% confidence intervals, R², adjusted R², N, condition number.
- Rank deficiency raises an error.
- **Significance:** alpha is "significant" if p < 0.05. A result significant under only one standard-error type is labelled *fragile*. Insignificant alpha is labelled *not statistically distinguishable from zero* and is never presented as skill.
- 36-month rolling FFC alphas use the full available history.

### 7.5 Return attribution
`12·mean(r) = 12·mean(rf) + Σ_k β_k · 12·mean(f_k) + 12·α`

This holds exactly for OLS with an intercept, because the residuals average to zero. The code asserts
a reconciliation error below 1e-10 (observed ≈ 1e-16). Factor-implied return = risk-free plus all
factor contributions.

### 7.6 Fees
- Fund returns are **net of operating expenses**, so the estimated alpha is net alpha and the expense ratio is not subtracted again.
- **Approximate gross alpha** = net alpha + expense ratio. It is labelled an approximation because it ignores trading costs and changes in the expense ratio over time.
- **Expense source priority:**
  1. latest prospectus inline XBRL on EDGAR;
  2. a curated value with a citation in `funds.yaml`;
  3. the Yahoo snapshot, labelled as a fallback.
- **Cost measures:** first-year cost = ER × amount. Cumulative fee drag = A(1+g)^N − A(1+g−ER)^N, with the prospectus convention g = 5% and N = 10 years.

### 7.7 Capacity and decreasing returns to scale (active funds only)
1. **Monthly series-level AUM.** Start from N-PORT quarter-end net assets and roll forward between quarter ends with the reported monthly class return and new money: `TNA_m = TNA_{m−1}(1+r_m) + sales_m − redemptions_m`. Each roll-forward is checked against the next reported quarter end.
2. **Per-fund regression:** `r − rf = a + β'f − b·AUM_{t−1}($bn) + e`, with HAC standard errors.
3. **Equilibrium AUM** = a / b, with a delta-method 95% confidence interval. It is reported **only if** b > 0 is significant under both classical and HAC standard errors and a > 0.
4. **Classification:** current AUM above the CI → *consistent with potential oversizing*; below → *potential undersizing*; inside → *near estimated equilibrium*. Otherwise → **insufficient evidence**. A fund is never classified by its size alone or by the sign of its historical alpha.
5. **Robustness:** a pooled regression of excess returns on log lagged AUM, with fund-specific factor loadings, fund fixed effects and Driscoll-Kraay standard errors.
6. **Flows (Song 2020, exploratory).** New-money flow = (sales − redemptions) / TNA_{t−1}. Two pooled fixed-effects regressions with Driscoll-Kraay standard errors (12 lags):
   - flow_{t+1} on trailing-12-month *abnormal* return, trailing-12-month *factor-related* return (betas estimated on the 36 months before the measurement window, so there is no look-ahead) and log TNA;
   - forward-12-month abnormal return on log TNA and flow.

Passive funds are evaluated separately on tracking quality, expenses and whether they deliver their intended exposures:
- VUG: HML < 0
- VTV: HML > 0
- SPMO: UMD > 0
- USMV: market beta < 1
- VOO, VTI, FXAIX: market beta ≈ 1

## 8. Data validation (`outputs/tables/validation_report.csv`)
- invalid or empty tickers
- duplicate and weekend dates
- stale data
- non-positive prices
- daily total returns beyond ±25% (suspicious adjustments)
- missing months in the window and insufficient coverage
- percent-vs-decimal units for returns, factors and RF
- fund/factor date alignment
- own total return vs Yahoo Adj Close
- **Yahoo-derived vs fund-reported N-PORT monthly returns.** Mutual funds: every month within 0.10 pp. ETFs: Yahoo uses the market price and N-PORT uses NAV, so single months differ by the change in the premium/discount. ETFs therefore pass if the average gap is below 0.02 pp a month and the cumulative gap stays within 1%. In the current data the largest cumulative gap is 0.41% (SPMO), and the month-to-month gaps reverse (autocorrelation about −0.4).
- AUM definition (series vs share class; Yahoo vs N-PORT) and quarter-end reconstruction error. Median errors are below 0.1%. The few larger quarters (FMAGX 2021-06, SPSCX 2022-09) may reflect events N-PORT does not report as sales or redemptions, such as a fund merger or an in-kind transfer. This has not been verified.
- *(manual, 2026-12-28; not part of the automated report)* prospectus expense ratios from SEC inline XBRL vs the hand-checked sponsor values in `funds.yaml`: all 12 agreed.
- regression rank and conditioning
- attribution reconciliation
- calendar-year returns vs published figures, when added to `funds.yaml`

## 9. Assumptions, biases and limitations
- **Short window.** 60 monthly observations give wide alpha confidence intervals: a fund needs roughly ±4–5% annual alpha to be statistically significant. Failing to reject zero alpha is not proof of zero skill.
- **Survivorship and selection.** The 12 funds are famous survivors chosen in advance, so they are not a random sample of active funds.
- **Factor model choice.** Alpha is relative to the chosen factors. Profitability and investment factors (FF5), liquidity and industry tilts are not included.
- **Net-of-fee returns.** Gross alpha is approximate, and trading costs are inside returns.
- **Share class vs series.** Returns are for the specified share class. AUM is series-level, which is the right "strategy size" for capacity, but strategy assets held in other vehicles are missed.
- **Capacity regressions** are exploratory:
  - AUM is persistent and mechanically linked to past returns, which causes Stambaugh small-sample bias;
  - AUM is endogenous to performance;
  - manager changes and market regimes are not modelled;
  - only ~7 years of public N-PORT data are available.
- **Yahoo Finance** is an unofficial data source. Its returns are therefore validated against fund-reported N-PORT returns, and its fund facts are used only as labelled fallbacks.
- **N-PORT flow signs.** Filers do not all use the same sign for redemptions: the SPSCX and USMV trusts report them as negative numbers. The pipeline stores sales and redemptions as magnitudes and flags the affected months (`flow_sign_normalized`).
- **Index changes.** VTI, VUG and VTV switched from CRSP to Morningstar benchmarks, possibly inside the research window, which could shift their factor loadings.
- **Expense ratios are current values.** Several changed during the window; FMAGX's management fee, for example, includes a performance adjustment. Gross alpha uses today's ratio.
- **Synthetic data** appear only in `tests/` to check the software and are never presented as results.

## 10. Project structure
```
app.py                 Streamlit dashboard (Plotly)
run_pipeline.py        CLI: refresh / analyze / all
config/                funds.yaml (universe), settings.yaml (parameters, cache rules, sources)
src/
  config.py            configuration loading
  provenance.py        manifest of every dataset (URL, timestamp, period, units, transform, hash)
  data_collection.py   French / Yahoo / EDGAR collectors with caching
  data_validation.py   automated data-quality and calculation checks
  performance.py       window selection and performance metrics
  factor_models.py     CAPM / FF3 / FFC with classical + HAC inference, rolling alpha
  return_attribution.py  exact return decomposition and comparison table
  fee_analysis.py      expenses, cost projections, gross-alpha approximation, pair comparisons
  fund_capacity.py     AUM reconstruction, scale regressions, equilibrium AUM, flow tests
  visualizations.py    Plotly + matplotlib chart builders
  report.py            builds outputs/research_findings.md from the output tables (rule-based text)
data/raw, data/processed   downloaded and derived data (git-ignored; rebuilt by the pipeline)
outputs/tables, outputs/charts   analysis results (CSV/JSON) and static PNG charts
notebooks/exploratory_analysis.ipynb   guided walk-through of the results
tests/                 pytest suite (synthetic fixtures only)
```

**Charts:**
- Fund category carries the color (blue active, orange passive, aqua smart beta), so a fund keeps its color under every filter.
- Different scales are shown as small multiples, never on a dual axis.
- Significance is shown by filled vs hollow markers, so it never relies on color alone.
- Every dashboard chart has a table view.
- The palette is a reference palette whose first three slots are documented to pass all-pairs color-vision-deficiency checks in light and dark mode.

## 11. Future research
- Expand the universe (with approval) to a broad, survivorship-bias-free sample (e.g., the CRSP mutual fund database) so the Berk-Green and Song tests have real power.
- Add the FF5 factors (RMW, CMA) and a liquidity factor; use characteristic-based benchmarks.
- Use holdings (N-PORT) to separate stock selection from style drift.
- Use recursive demeaning (Pástor, Stambaugh & Taylor 2015) to remove the small-sample bias in scale regressions.
- Measure Berk-van Binsbergen value added (gross alpha × AUM, in dollars).

## References
- Berk, J., & Green, R. (2004). Mutual fund flows and performance in rational markets. *Journal of Political Economy*.
- Carhart, M. (1997). On persistence in mutual fund performance. *Journal of Finance*.
- Fama, E., & French, K. (1993). Common risk factors in the returns on stocks and bonds. *Journal of Financial Economics*.
- Newey, W., & West, K. (1987, 1994). HAC covariance estimation and automatic lag selection.
- Pástor, Ľ., Stambaugh, R., & Taylor, L. (2015). Scale and skill in active management. *Journal of Financial Economics*.
- Song, Y. (2020). The mismatch between mutual fund scale and skill. *Journal of Finance*.
