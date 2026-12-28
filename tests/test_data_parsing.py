import numpy as np
import pandas as pd
import pytest

from src import data_collection as dc
from src import data_validation as dv

FRENCH_SNIPPET = """This file was created using the 202610 CRSP database.
The 1-month TBill rate data ...

,Mkt-RF,SMB,HML,RF
202608,   2.91,   0.17,  -3.07,   0.29
202609,  -0.95,  -2.92,  -1.76,   0.31
202610,  -1.37, -99.99,   3.78,   0.36

 Annual Factors: January-December
,Mkt-RF,SMB,HML,RF
  2024,  19.85, -12.08,  -7.59,   5.26
"""

NPORT_SNIPPET = b"""<?xml version="1.0" encoding="UTF-8"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport">
 <headerData><genInfo><seriesClassInfo><seriesId>S000000001</seriesId></seriesClassInfo></genInfo></headerData>
 <formData>
  <genInfo><seriesId>S000000001</seriesId><repPdEnd>2026-12-31</repPdEnd><repPdDate>2026-09-30</repPdDate></genInfo>
  <fundInfo>
   <totAssets>1100000000</totAssets><totLiabs>100000000</totLiabs><netAssets>1000000000</netAssets>
   <returnInfo><monthlyTotReturns>
     <monthlyTotReturn classId="C000000001" rtn1="1.5" rtn2="-2.0" rtn3="0.25"/>
     <monthlyTotReturn classId="C000000002" rtn1="1.4" rtn2="-2.1" rtn3="0.20"/>
   </monthlyTotReturns></returnInfo>
   <mon1Flow redemption="30000000" reinvestment="1000000" sales="20000000"/>
   <mon2Flow redemption="10000000" reinvestment="0" sales="15000000"/>
   <mon3Flow redemption="5000000" reinvestment="0" sales="5000000"/>
  </fundInfo>
  <invstOrSecs><invstOrSec><name>HUGE HOLDINGS LIST</name></invstOrSec></invstOrSecs>
 </formData>
</edgarSubmission>"""


def test_french_parser_monthly_block_only_and_decimal():
    df = dc.parse_french_monthly(FRENCH_SNIPPET)
    assert list(df.columns) == ["Mkt-RF", "SMB", "HML", "RF"]
    assert len(df) == 3  # annual block ignored
    assert str(df.index[-1]) == "2026-10"
    assert df.loc[pd.Period("2026-08", "M"), "Mkt-RF"] == pytest.approx(0.0291)
    assert np.isnan(df.loc[pd.Period("2026-10", "M"), "SMB"])  # -99.99 missing code


def test_nport_parser_full_and_truncated():
    full = dc.parse_nport_fund_info(NPORT_SNIPPET)
    truncated = NPORT_SNIPPET[: NPORT_SNIPPET.index(b"</fundInfo>") + len(b"</fundInfo>")]
    part = dc.parse_nport_fund_info(truncated)
    for rec in (full, part):
        assert rec["series_id"] == "S000000001"
        assert rec["net_assets"] == 1e9
        assert rec["report_date"] == "2026-09-30"
        assert len(rec["class_returns"]) == 2
        assert rec["flows"][0]["sales"] == 2e7


def test_nport_month_mapping_and_units():
    rec = dc.parse_nport_fund_info(NPORT_SNIPPET)
    rec["accession"] = "0000000000-26-000001"
    assets, monthly = dc.nport_records_to_frames([rec], "C000000002")
    assert list(monthly.index.astype(str)) == ["2026-07", "2026-08", "2026-09"]
    assert monthly["nport_class_return"].tolist() == pytest.approx([0.014, -0.021, 0.002])
    assert assets.loc[pd.Period("2026-09", "M"), "net_assets"] == 1e9


def test_prospectus_fee_parser_class_context():
    html = b"""<html><body>
    <ix:header><ix:resources>
      <xbrli:context id="c1"><xbrli:entity><xbrli:segment>
        <xbrldi:explicitMember dimension="dei:LegalEntityAxis">abc:S000000001Member</xbrldi:explicitMember>
        <xbrldi:explicitMember dimension="oef:ClassAxis">abc:C000000002Member</xbrldi:explicitMember>
      </xbrli:segment></xbrli:entity></xbrli:context>
      <xbrli:context id="c2"><xbrli:entity><xbrli:segment>
        <xbrldi:explicitMember dimension="oef:ClassAxis">abc:C000000009Member</xbrldi:explicitMember>
      </xbrli:segment></xbrli:entity></xbrli:context>
    </ix:resources></ix:header>
    <ix:nonFraction name="oef:ExpensesOverAssets" contextRef="c2" scale="-2">0.99</ix:nonFraction>
    <ix:nonFraction name="oef:ExpensesOverAssets" contextRef="c1" scale="-2">0.74</ix:nonFraction>
    <ix:nonFraction name="oef:ManagementFeesOverAssets" contextRef="c1" scale="-2">0.50</ix:nonFraction>
    </body></html>"""
    fees = dc.parse_prospectus_fees(html, "C000000002", "S000000001")
    assert fees["expense_ratio_gross"] == pytest.approx(0.0074)
    assert fees["expense_ratio_net"] == pytest.approx(0.0074)
    assert fees["management_fee"] == pytest.approx(0.005)


def test_sec_user_agent_missing_degrades(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(dc, "sec_user_agent", lambda: None)
    with pytest.raises(dc.DataUnavailable):
        dc.EdgarClient(manifest=None)


def test_validation_detects_duplicates_and_percent_units(synthetic_factors):
    rep = dv.ValidationReport()
    idx = pd.to_datetime(["2026-01-02", "2026-01-02", "2026-01-05"])
    hist = pd.DataFrame({"Close": [10, 10, 10.1], "Adj Close": [10, 10, 10.1], "Dividends": 0.0,
                         "Capital Gains": 0.0}, index=idx)
    dv.check_daily_history(rep, "DUP", hist, pd.Timestamp("2026-01-06"))
    f = rep.frame()
    assert f.loc[f["check"] == "duplicate dates", "status"].item() == "FAIL"

    rep2 = dv.ValidationReport()
    rets = pd.DataFrame({"PCT": synthetic_factors["MKT_RF"] * 100}, index=synthetic_factors.index)
    dv.check_monthly_returns(rep2, rets, rets, synthetic_factors.index[-60], synthetic_factors.index[-1])
    f2 = rep2.frame()
    assert f2.loc[f2["check"] == "return units", "status"].item() == "FAIL"


def test_validation_detects_gap_in_window(synthetic_factors):
    rep = dv.ValidationReport()
    rets = pd.DataFrame({"GAP": 0.01}, index=synthetic_factors.index)
    rets.iloc[-5, 0] = np.nan
    dv.check_monthly_returns(rep, rets, rets, synthetic_factors.index[-60], synthetic_factors.index[-1])
    f = rep.frame()
    assert f.loc[f["check"] == "missing observations", "status"].item() == "FAIL"
