# Research findings

*Generated automatically from `outputs/tables/` on 2026-12-29. Research window: **2021-11 to 2026-10 (60 months)**, the latest 60 months for which all 12 funds and the Fama-French factors are available (factors published through 2026-10). Returns are monthly total returns, net of fund expenses.*

All results are estimates from a single 5-year sample of 12 hand-picked funds. 'Significant' means p < 0.05 using Newey-West (HAC) standard errors unless stated otherwise.

## 1. Do the active funds generate genuine risk-adjusted abnormal returns?

| Fund | CAGR | CAPM alpha | FF3 alpha | FFC alpha | FFC 95% CI (HAC) | HAC p | Verdict |
|---|---|---|---|---|---|---|---|
| FCNTX | 13.02% | +2.07% | +2.71% | +2.59% | -1.9% to +7.0% | 0.25 | Not statistically distinguishable from zero |
| FMAGX | 6.86% | -4.01% | -2.78% | -2.98% | -8.2% to +2.2% | 0.25 | Not statistically distinguishable from zero |
| FBGRX | 11.93% | -0.31% | +4.03% | +3.93% | -2.5% to +10.3% | 0.22 | Not statistically distinguishable from zero |
| VWNDX | 10.63% | +1.30% | -2.32% | -1.98% | -5.9% to +2.0% | 0.32 | Not statistically distinguishable from zero |
| SPSCX | 10.48% | +0.38% | +0.13% | +0.21% | -3.9% to +4.3% | 0.92 | Not statistically distinguishable from zero |

**None of the 5 active funds has a Fama-French-Carhart alpha that is statistically distinguishable from zero** (HAC; 0 under classical standard errors). Point estimates range from -2.98% to +3.93% per year, but the HAC 95% confidence intervals extend on average +/-4.8% around the estimate, so 60 months cannot separate skill from luck. Positive point estimates are **not** evidence of skill.

**Model choice matters.** Moving from CAPM to the four-factor model changes alpha by more than 2 percentage points for FBGRX (-0.3% -> +3.9%), VWNDX (+1.3% -> -2.0%). CAPM alpha partly reflects size, value and momentum tilts, the Lecture 13 point that CAPM alpha is not recommended for performance evaluation.

## 2. How much of performance is explained by systematic factor exposure?

| Fund | Category | Arithmetic return | Risk-free | Market | SMB | HML | UMD | Alpha | FFC R² |
|---|---|---|---|---|---|---|---|---|---|
| FCNTX | active | 13.73% | 3.72% | +7.91% | +0.90% | -1.62% | +0.23% | +2.59% | 0.930 |
| FMAGX | active | 8.27% | 3.72% | +8.43% | +0.34% | -1.63% | +0.38% | -2.98% | 0.932 |
| FBGRX | active | 13.88% | 3.72% | +9.76% | -0.28% | -3.44% | +0.20% | +3.93% | 0.929 |
| VWNDX | active | 11.30% | 3.72% | +6.78% | -0.16% | +3.61% | -0.66% | -1.98% | 0.928 |
| SPSCX | active | 11.88% | 3.72% | +7.65% | -3.86% | +4.32% | -0.16% | +0.21% | 0.950 |
| FXAIX | passive | 12.60% | 3.72% | +7.88% | +0.72% | +0.11% | -0.05% | +0.23% | 0.995 |
| VOO | passive | 12.59% | 3.72% | +7.89% | +0.73% | +0.11% | -0.06% | +0.21% | 0.995 |
| VTI | passive | 11.66% | 3.72% | +7.91% | +0.03% | +0.17% | -0.04% | -0.14% | 0.998 |
| VUG | passive | 12.32% | 3.72% | +9.12% | +0.92% | -2.95% | -0.08% | +1.59% | 0.962 |
| VTV | passive | 12.75% | 3.72% | +6.34% | +0.11% | +3.33% | -0.12% | -0.62% | 0.869 |
| SPMO | smart_beta | 18.24% | 3.72% | +9.46% | +0.65% | +0.30% | +1.93% | +2.19% | 0.871 |
| USMV | smart_beta | 8.05% | 3.72% | +5.13% | +1.09% | +1.32% | -0.33% | -2.87% | 0.651 |

For the active funds, the four factors explain 93%-95% of monthly return variation (R²). In return terms, the market factor contributes the bulk of every fund's return; style tilts add or subtract a few percentage points per year. Each row reconciles exactly: the largest absolute reconciliation error is 3.6e-14.

Largest style tilt by active fund (FFC beta): FCNTX HML -0.24; FMAGX HML -0.24; FBGRX HML -0.51; VWNDX HML +0.53; SPSCX SMB +0.71.

## 3. Do the active funds add value relative to their fees?

| Fund | Expense ratio | Cost per $10,000/yr | Net FFC alpha | Approx. gross alpha | Expense source |
|---|---|---|---|---|---|
| FCNTX | 0.74% | $74 | +2.59% | +3.33% | SEC EDGAR 485BPOS filed 2026-02-24 (inline XBRL) |
| FMAGX | 0.64% | $64 | -2.98% | -2.34% | SEC EDGAR 485BPOS filed 2026-05-26 (inline XBRL) |
| FBGRX | 0.72% | $72 | +3.93% | +4.65% | SEC EDGAR 485BPOS filed 2026-09-24 (inline XBRL) |
| VWNDX | 0.29% | $29 | -1.98% | -1.69% | SEC EDGAR 485BPOS filed 2026-02-27 (inline XBRL) |
| SPSCX | 0.84% | $84 | +0.21% | +1.05% | SEC EDGAR 485BPOS filed 2026-01-28 (inline XBRL) |

Returns are already net of expenses, so the alphas above are **net** alphas; the expense ratio is not subtracted again. *Approximate gross alpha* = net alpha + current expense ratio (an approximation: it ignores trading costs and any expense-ratio changes during the window, e.g. FMAGX's management fee includes a performance adjustment).

**Comparison pairs** (research window; differences are first fund minus second):

| Pair | CAGR difference | FFC alpha difference | Expense ratio difference | Extra cost per $10,000/yr | Volatility difference |
|---|---|---|---|---|---|
| FBGRX vs VUG | +1.14% | +2.34% | +0.69% | $69 | +2.5% |
| VWNDX vs VTV | -1.82% | -1.35% | +0.26% | $26 | +1.4% |
| FXAIX vs VOO | +0.01% | +0.02% | -0.01% | -$1 | -0.0% |
| SPMO vs VOO | +5.30% | +1.98% | +0.10% | $10 | +5.6% |
| USMV vs VTI | -3.39% | -2.73% | +0.12% | $12 | -3.5% |

SPSCX has no passive small-value comparator in the approved universe, so it has no pair.

Interpretation: because no active fund's net alpha is reliably different from zero, the data cannot show that any of them earned its fee premium over this window - nor that it destroyed value. What the investor certainly paid is the extra cost shown above. This is consistent with Berk-Green: even skilled managers are expected to deliver net alpha near zero, because competition for skill pushes fund size (and fees) up until investors' excess return is competed away. Zero net alpha is therefore not evidence of zero skill.

## 4. Do passive and smart-beta funds deliver their intended exposures?

| Fund | Factor | Expected | Beta | HAC p | R² | Tracking error vs VOO | Consistent |
|---|---|---|---|---|---|---|---|
| VOO | MKT_RF | approx_one | +0.99 | 0.000 | 0.995 | 0.00% | Yes |
| VTI | MKT_RF | approx_one | +0.99 | 0.000 | 0.998 | 1.39% | Yes |
| FXAIX | MKT_RF | approx_one | +0.99 | 0.000 | 0.995 | 0.20% | Yes |
| VUG | HML | negative | -0.44 | 0.000 | 0.962 | 8.05% | Yes |
| VTV | HML | positive | +0.49 | 0.000 | 0.869 | 9.06% | Yes |
| SPMO | UMD | positive | +0.61 | 0.000 | 0.871 | 12.31% | Yes |
| USMV | MKT_RF | below_one | +0.65 | 0.000 | 0.651 | 9.61% | Yes |

Every passive and smart-beta fund shows its intended exposure.

- Broad index funds (VOO, VTI, FXAIX): FFC R² 0.995-0.998, alphas -0.14% to +0.23% per year. They track the market almost perfectly.
- VOO/FXAIX have SMB betas of -0.13: the S&P 500 is tilted toward large caps relative to the Fama-French total-market factor.
- Style and smart-beta funds: alphas VUG +1.59% (HAC p 0.26), VTV -0.62% (HAC p 0.75), SPMO +2.19% (HAC p 0.60), USMV -2.87% (HAC p 0.34).
- No passive or smart-beta fund has a significant FFC alpha.
- SPMO's R² rises from 0.70 (FF3) to 0.87 (FFC) once momentum is included, and its momentum factor contributes +1.93% per year.
  Of SPMO's +5.64% arithmetic-return lead over VOO, +3.67% (65%) comes from different factor exposures and +1.98% from the alpha difference (SPMO alpha HAC p 0.60): the edge is mostly systematic factor exposure, delivered at a 0.13% expense ratio.
- USMV's market beta of 0.65 delivered 12.3% volatility vs 15.7% for VTI and a maximum drawdown of -17.3% vs -24.8%; in a window where the market rose, the lower beta also meant a lower return (7.56% vs 10.95% CAGR).

## 5-6. Decreasing returns to scale and the scale-skill mismatch

Data: monthly series-level net assets reconstructed from SEC Form N-PORT quarter-end values and reported monthly flows (2019-10 to 2026-09, 84 months per fund). This window is longer than the 60-month performance window because N-PORT starts in 2019.

**How fund size changed.** Growth splits into investment returns and net new money (sales minus redemptions; reinvested distributions excluded):

| Fund | AUM start | AUM end | Total growth | Net new money | New money / start AUM |
|---|---|---|---|---|---|
| FCNTX | $114.77bn (2019-09) | $182.57bn (2026-09) | +59% | -$95.97bn | -84% |
| FMAGX | $16.64bn (2019-09) | $36.49bn (2026-09) | +119% | -$6.27bn | -38% |
| FBGRX | $27.25bn (2019-10) | $97.89bn (2026-10) | +259% | +$0.6M | +0% |
| VWNDX | $19.21bn (2019-10) | $25.38bn (2026-10) | +32% | -$12.33bn | -64% |
| SPSCX | $0.25bn (2019-09) | $0.08bn (2026-09) | -68% | -$245.9M | -100% |

4 of 5 active funds had net outflows (FCNTX, FMAGX, VWNDX, SPSCX); where AUM still grew, it grew through investment returns. Series-level AUM excludes the same strategy run in other vehicles (e.g. collective investment trusts), so part of these outflows may be money moving to a sibling vehicle rather than leaving the strategy.

**Per-fund decreasing-returns-to-scale test.** Regression: excess return = a + factor betas - b x lagged AUM ($bn) + e. Decreasing returns to scale means b > 0. An equilibrium AUM (a/b) is reported only if b > 0 is significant at 0.05 under both classical and HAC standard errors and a > 0.

| Fund | b (alpha change per $1bn, /yr) | HAC 95% CI | Classical p | HAC p | Classification | Reason |
|---|---|---|---|---|---|---|
| FCNTX | +0.0002 | -0.0012 to +0.0016 | 0.73 | 0.74 | Insufficient evidence | no statistically significant decreasing returns to scale (b = +0.0002/yr per $1bn, classical p = 0.73, HAC p = 0.74) |
| FMAGX | +0.0034 | -0.0025 to +0.0093 | 0.19 | 0.26 | Insufficient evidence | no statistically significant decreasing returns to scale (b = +0.0034/yr per $1bn, classical p = 0.19, HAC p = 0.26) |
| FBGRX | +0.0002 | -0.0019 to +0.0023 | 0.85 | 0.84 | Insufficient evidence | no statistically significant decreasing returns to scale (b = +0.0002/yr per $1bn, classical p = 0.85, HAC p = 0.84) |
| VWNDX | +0.0118 | +0.0017 to +0.0220 | 0.10 | 0.02 | Insufficient evidence | decreasing returns to scale significant under HAC standard errors only (fragile; both are required) (b = +0.0118/yr per $1bn, classical p = 0.10, HAC p = 0.02) |
| SPSCX | -0.5328 | -1.5452 to +0.4796 | 0.43 | 0.30 | Insufficient evidence | estimated scale effect has the wrong sign for decreasing returns to scale (b = -0.5328/yr per $1bn, classical p = 0.43, HAC p = 0.30) |

No active fund shows statistically robust decreasing returns to scale, so no equilibrium AUM is reported and no fund can be called over- or under-sized. VWNDX is significant under one standard-error type only, so the evidence is fragile and is not used for classification. With one fund's own history, AUM moves slowly, so the scale coefficient is imprecise and subject to Stambaugh small-sample bias.

**Pooled tests (5 funds, fund fixed effects, Driscoll-Kraay standard errors; exploratory).**

- *Monthly abnormal return on log lagged AUM:* coefficient -2.55% per year for a 2.7x larger fund (p = 0.55). Not significant: no pooled evidence that a fund does worse when it is larger.
- *Next-12-month abnormal return on current log AUM:* coefficient -7.7% over the next 12 months for a 2.7x larger fund (p = 0.013, 363 fund-months). Statistically significant and negative, which is what decreasing returns to scale predict. **Treat with caution:** within a fund, AUM is high after lucky returns, and with fund fixed effects in a short panel the coefficient is biased toward exactly this negative result even without true diminishing returns (Pástor, Stambaugh and Taylor 2015). The 12-month windows also overlap, and the monthly test above does not confirm it.
- In the same regression, recent new-money flow has coefficient +0.041 (p = 0.008). Flows into a fund are followed by higher abnormal returns. This is correlational: it could reflect investors identifying skill, or price pressure from the fund investing the new money.

**Scale-skill mismatch / what investors chase (Song 2020).** Next-month flow regressed on the past 12 months' abnormal return (skill) and factor-related return (beta), with fund fixed effects:

- abnormal return: +0.135 (p = 0.37); factor-related return: +0.021 (p = 0.45); R² = 0.06, 420 fund-months.
- Neither coefficient is significant. With five funds the test has little power, so it cannot tell whether these funds' investors reward skill or factor returns. Song (2020) finds, across thousands of funds, that investors also chase factor-related returns, which lets funds grow beyond the size their skill supports. This sample can neither confirm nor reject that.

All capacity results are exploratory and non-causal: AUM is endogenous to performance, manager changes and market regimes are not modelled, and five funds is a very small cross-section.

Current AUM snapshot (for context only, not evidence of mis-sizing):

| Fund | AUM | As of | Source / definition |
|---|---|---|---|
| FCNTX | $182.57bn | 2026-09 | SEC Form N-PORT 0000035402-26-007494; series net assets (all share classes) |
| FMAGX | $36.49bn | 2026-09 | SEC Form N-PORT 0000035402-26-007593; series net assets (all share classes) |
| FBGRX | $97.89bn | 2026-10 | SEC Form N-PORT 0000035402-26-008289; series net assets (all share classes) |
| VWNDX | $25.38bn | 2026-10 | SEC Form N-PORT 0000107606-26-000113; series net assets (all share classes) |
| SPSCX | $0.08bn | 2026-09 | SEC Form N-PORT 0000910472-26-018379; series net assets (all share classes) |

## Data quality

Validation checks: PASS 172, WARN 4, INFO 1 (full list in `outputs/tables/validation_report.csv`).
- **WARN** AUM reconstruction vs reported quarter-end (FMAGX): 28 quarters; median |error| 0.08%, max 7.14%
- **WARN** AUM reconstruction vs reported quarter-end (SPSCX): 28 quarters; median |error| 0.04%, max 5.73%
- **WARN** AUM definition consistency (VTI): Yahoo totalAssets / N-PORT net assets (2026-09) = 0.76 - definitions differ (share class vs series?)
- **WARN** official return reconciliation (FMAGX): 59 overlapping months; mean |diff| 0.004 pp, max 0.108 pp; 1 months beyond 0.10 pp

## Main caveats

- Five years of monthly data give wide confidence intervals; 'not significant' is not 'zero skill'.
- The 12 funds are famous survivors chosen in advance (survivorship / selection bias).
- Alpha is measured relative to the Fama-French-Carhart factors; profitability, investment, liquidity and industry exposures are not controlled for.
- Vanguard switched VTI/VUG/VTV from CRSP to Morningstar indexes (sources conflict on the date); a benchmark change inside the window could affect their factor loadings.
- Expense ratios are current values; several changed during the window.
