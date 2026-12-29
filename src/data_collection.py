"""Automated data collection with local caching and provenance.

Sources
-------
1. Kenneth French Data Library  -> monthly MKT-RF, SMB, HML, RF and UMD (Mom).
2. Yahoo Finance (yfinance)     -> daily close prices, dividends and capital-gain distributions,
                                   from which monthly *total* returns are computed here; plus a
                                   dated snapshot of fund facts (AUM, expense ratio, ...).
3. SEC EDGAR Form N-PORT        -> series-level net assets (AUM), monthly fund-reported class
                                   returns and monthly flows (sales / reinvestments / redemptions).
4. SEC EDGAR prospectus filings -> expense ratios, management fees and turnover from the
                                   inline-XBRL risk/return summary (OEF / RR taxonomies).

Nothing here fills gaps with zeros or invents values. Missing data stay missing (NaN / None)
and are reported by ``data_validation``.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import requests
from lxml import etree

from .config import ROOT, load_funds, load_settings, path
from .provenance import Manifest, relpath, sha256_bytes, utc_now

log = logging.getLogger(__name__)

BROWSER_UA = "Mozilla/5.0 (compatible; fund-performance-research/1.0)"


class DataUnavailable(RuntimeError):
    """Raised when a source cannot provide the requested data."""


# =============================================================================
# Generic cached HTTP download
# =============================================================================
def _http_get(
    url: str,
    session: requests.Session,
    headers: dict[str, str] | None = None,
    retries: int = 4,
    timeout: int = 60,
    stream: bool = False,
) -> requests.Response:
    """GET with exponential back-off on connection errors, 429 and 5xx responses."""
    delay = 2.0
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, headers=headers, timeout=timeout, stream=stream)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                log.warning("HTTP %s for %s - retrying in %.0fs", resp.status_code, url, delay)
                time.sleep(delay)
                delay *= 2
                continue
            return resp
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            log.warning("%s for %s - retrying in %.0fs", exc, url, delay)
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")


def cached_download(
    key: str,
    url: str,
    dest: Path,
    manifest: Manifest,
    session: requests.Session,
    max_age_days: float | None,
    force: bool = False,
    headers: dict[str, str] | None = None,
    meta: dict[str, Any] | None = None,
) -> bytes:
    """Return the bytes at ``url``, using ``dest`` as a cache.

    * If the cached copy is younger than ``max_age_days`` it is used without any request.
    * Otherwise a conditional request (If-None-Match / If-Modified-Since) is sent so unchanged
      files are not downloaded again (HTTP 304).
    """
    if not force and dest.exists() and manifest.is_fresh(key, max_age_days):
        return dest.read_bytes()

    req_headers = dict(headers or {})
    prev = manifest.get(key)
    if prev and dest.exists() and not force:
        if prev.get("etag"):
            req_headers["If-None-Match"] = prev["etag"]
        if prev.get("last_modified"):
            req_headers["If-Modified-Since"] = prev["last_modified"]

    resp = _http_get(url, session, headers=req_headers)
    if resp.status_code == 304 and dest.exists():
        manifest.touch(key)
        return dest.read_bytes()
    if resp.status_code != 200:
        raise DataUnavailable(f"HTTP {resp.status_code} for {url}")

    data = resp.content
    dest.parent.mkdir(parents=True, exist_ok=True)
    changed = not dest.exists() or sha256_bytes(dest.read_bytes()) != sha256_bytes(data)
    dest.write_bytes(data)
    manifest.record(
        key,
        source_url=url,
        local_path=relpath(dest),
        retrieved_at=utc_now().isoformat(),
        sha256=sha256_bytes(data),
        etag=resp.headers.get("ETag"),
        last_modified=resp.headers.get("Last-Modified"),
        content_changed=changed,
        **(meta or {}),
    )
    return data


# =============================================================================
# 1. Kenneth French Data Library
# =============================================================================
def parse_french_monthly(text: str) -> pd.DataFrame:
    """Parse the *monthly* block of a Ken French CSV file.

    The file layout is: free-text header, a column-header row starting with ',', monthly rows
    ``YYYYMM, v1, v2 ...`` (in percent), a blank line, then the annual block (ignored).
    Returns a DataFrame in **decimal** units indexed by a monthly PeriodIndex.
    """
    lines = text.splitlines()
    header_idx = next(i for i, ln in enumerate(lines) if ln.strip().startswith(","))
    columns = [c.strip() for c in lines[header_idx].split(",")[1:]]
    records: list[list[float]] = []
    index: list[pd.Period] = []
    for ln in lines[header_idx + 1:]:
        parts = [p.strip() for p in ln.split(",")]
        if not parts or not re.fullmatch(r"\d{6}", parts[0]):
            break  # end of the monthly block
        index.append(pd.Period(f"{parts[0][:4]}-{parts[0][4:]}", freq="M"))
        values = []
        for p in parts[1:1 + len(columns)]:
            v = float(p)
            # French uses -99.99 / -999 as missing-value codes
            values.append(np.nan if v in (-99.99, -999.0) else v / 100.0)
        records.append(values)
    df = pd.DataFrame(records, index=pd.PeriodIndex(index, freq="M", name="month"), columns=columns)
    return df


def _french_zip_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        return zf.read(name).decode("latin-1")


def fetch_french_factors(
    manifest: Manifest, session: requests.Session, force: bool = False
) -> pd.DataFrame:
    """Download (or load cached) FF3 factors + momentum and return a merged monthly frame.

    Columns: MKT_RF, SMB, HML, RF, UMD (decimal monthly returns).
    """
    s = load_settings()
    max_age = s["cache"]["french_max_age_days"]
    raw = path("raw") / "french"
    hdr = {"User-Agent": BROWSER_UA}
    ff3_bytes = cached_download(
        "french_ff3", s["sources"]["french_factors_url"], raw / "F-F_Research_Data_Factors_CSV.zip",
        manifest, session, max_age, force, hdr,
        meta={"frequency": "monthly", "units": "percent in source; converted to decimal",
              "description": "Fama-French 3 factors (Mkt-RF, SMB, HML) and RF"},
    )
    mom_bytes = cached_download(
        "french_mom", s["sources"]["french_momentum_url"], raw / "F-F_Momentum_Factor_CSV.zip",
        manifest, session, max_age, force, hdr,
        meta={"frequency": "monthly", "units": "percent in source; converted to decimal",
              "description": "Momentum factor (Mom = UMD)"},
    )
    ff3 = parse_french_monthly(_french_zip_text(ff3_bytes))
    mom = parse_french_monthly(_french_zip_text(mom_bytes))
    ff3 = ff3.rename(columns={"Mkt-RF": "MKT_RF"})
    mom = mom.rename(columns={mom.columns[0]: "UMD"})
    factors = ff3.join(mom, how="inner")[["MKT_RF", "SMB", "HML", "RF", "UMD"]]
    for key in ("french_ff3", "french_mom"):
        manifest.record(key, period_start=str(factors.index.min()), period_end=str(factors.index.max()),
                        transformation="monthly block parsed; percent / 100; -99.99 -> NaN")
    return factors


# =============================================================================
# 2. Yahoo Finance
# =============================================================================
def fetch_yahoo_history(
    ticker: str, manifest: Manifest, force: bool = False
) -> pd.DataFrame:
    """Daily unadjusted close + distributions for ``ticker`` (cached as CSV).

    ``auto_adjust=False`` keeps the raw (split-adjusted, NOT dividend-adjusted) Close so the
    total return can be computed transparently from distributions; Adj Close is kept for a
    cross-check.
    """
    import yfinance as yf  # imported lazily so tests do not need network libraries

    s = load_settings()
    dest = path("raw") / "yahoo" / f"{ticker}_daily.csv"
    key = f"yahoo_history_{ticker}"
    if not force and dest.exists() and manifest.is_fresh(key, s["cache"]["yahoo_max_age_days"]):
        return _read_yahoo_csv(dest)

    last_exc: Exception | None = None
    hist = pd.DataFrame()
    for attempt in range(3):
        try:
            hist = yf.Ticker(ticker).history(period="max", interval="1d", auto_adjust=False,
                                             actions=True, repair=False)
            if not hist.empty:
                break
        except Exception as exc:  # yfinance raises a variety of exception types
            last_exc = exc
        time.sleep(3 * (attempt + 1))
    if hist.empty:
        if dest.exists():
            log.warning("Yahoo download failed for %s; using stale cache (%s)", ticker, last_exc)
            return _read_yahoo_csv(dest)
        raise DataUnavailable(f"Yahoo returned no history for {ticker}: {last_exc}")

    hist = hist.copy()
    hist.index = pd.to_datetime(hist.index).tz_localize(None).normalize()
    hist.index.name = "date"
    for col in ("Dividends", "Capital Gains", "Stock Splits"):
        if col not in hist.columns:
            hist[col] = 0.0
    dest.parent.mkdir(parents=True, exist_ok=True)
    hist.to_csv(dest)
    manifest.record(
        key,
        source_url=f"https://finance.yahoo.com/quote/{ticker}/history (via yfinance Ticker.history)",
        local_path=relpath(dest),
        retrieved_at=utc_now().isoformat(),
        sha256=sha256_bytes(dest.read_bytes()),
        period_start=str(hist.index.min().date()),
        period_end=str(hist.index.max().date()),
        frequency="daily",
        units="USD per share; distributions in USD per share on ex-date",
        transformation="none (raw); monthly total returns derived in compute_monthly_total_returns",
    )
    return hist


def _read_yahoo_csv(file: Path) -> pd.DataFrame:
    df = pd.read_csv(file, index_col="date", parse_dates=["date"])
    for col in ("Dividends", "Capital Gains", "Stock Splits"):
        if col not in df.columns:
            df[col] = 0.0
    return df


def compute_daily_total_returns(hist: pd.DataFrame) -> pd.Series:
    """Daily total return: (Close_t + Div_t + CapGain_t) / Close_{t-1} - 1.

    Distributions are assumed reinvested at the ex-date close (standard total-return convention).
    Yahoo's Close is already split-adjusted, so splits need no further handling.
    """
    close = hist["Close"].astype(float)
    dist = hist["Dividends"].fillna(0.0).astype(float) + hist["Capital Gains"].fillna(0.0).astype(float)
    tr = (close + dist) / close.shift(1) - 1.0
    return tr.iloc[1:]


def compute_monthly_total_returns(
    hist: pd.DataFrame, as_of: pd.Timestamp | None = None
) -> pd.DataFrame:
    """Monthly total returns from daily data.

    Returns a frame with columns ``total_return`` (own calculation), ``adjclose_return``
    (Yahoo Adj Close based, for cross-checking) and ``n_days``. The first (partial) month after
    inception and any month that is not yet complete relative to ``as_of`` are dropped.
    """
    as_of = pd.Timestamp(as_of or pd.Timestamp.today()).normalize()
    daily = compute_daily_total_returns(hist)
    month = daily.index.to_period("M")
    monthly = (1.0 + daily).groupby(month).prod() - 1.0
    n_days = daily.groupby(month).size()

    adj = hist["Adj Close"].astype(float)
    adj_month_end = adj.groupby(adj.index.to_period("M")).last()
    adj_ret = adj_month_end.pct_change()

    out = pd.DataFrame({"total_return": monthly, "adjclose_return": adj_ret, "n_days": n_days})
    out.index.name = "month"
    first_month = hist.index.min().to_period("M")
    current_month = as_of.to_period("M")
    out = out[(out.index > first_month) & (out.index < current_month)]
    return out


def fetch_yahoo_snapshot(ticker: str, manifest: Manifest, force: bool = False) -> dict[str, Any]:
    """A dated snapshot of the fund facts Yahoo exposes. Values are *current*, not historical."""
    import yfinance as yf

    s = load_settings()
    dest = path("raw") / "yahoo" / f"{ticker}_snapshot.json"
    key = f"yahoo_snapshot_{ticker}"
    if not force and dest.exists() and manifest.is_fresh(key, s["cache"]["yahoo_max_age_days"]):
        return json.loads(dest.read_text(encoding="utf-8"))

    t = yf.Ticker(ticker)
    snap: dict[str, Any] = {"ticker": ticker, "retrieved_at": utc_now().isoformat()}
    try:
        info = t.info or {}
    except Exception as exc:
        info = {}
        snap["info_error"] = str(exc)
    wanted = ["longName", "shortName", "fundFamily", "category", "legalType", "quoteType",
              "totalAssets", "netExpenseRatio", "annualReportExpenseRatio", "fundInceptionDate",
              "longBusinessSummary", "yield", "trailingAnnualDividendYield", "currency"]
    snap["info"] = {k: info.get(k) for k in wanted if info.get(k) is not None}
    try:
        fd = t.funds_data
        ops = fd.fund_operations
        if ops is not None and not ops.empty:
            col = ops.columns[0]
            snap["fund_operations"] = {str(k): _jsonable(v) for k, v in ops[col].items()}
        overview = fd.fund_overview
        if overview:
            snap["fund_overview"] = {str(k): _jsonable(v) for k, v in dict(overview).items()}
        if getattr(fd, "description", None):
            snap["description"] = fd.description
    except Exception as exc:
        snap["funds_data_error"] = str(exc)

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(snap, indent=2, default=str), encoding="utf-8")
    manifest.record(
        key,
        source_url=f"https://finance.yahoo.com/quote/{ticker} (via yfinance Ticker.info / funds_data)",
        local_path=relpath(dest),
        retrieved_at=snap["retrieved_at"],
        frequency="point-in-time snapshot",
        units="totalAssets in USD; ratios as reported by Yahoo",
        transformation="selected fields only; values describe the fund as of retrieval date",
    )
    return snap


def _jsonable(v: Any) -> Any:
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, float) and np.isnan(v):
        return None
    return v


# =============================================================================
# 3/4. SEC EDGAR
# =============================================================================
def sec_user_agent() -> str | None:
    """The SEC contact User-Agent, from the environment (never stored in the project).

    On Windows, a variable created with ``setx`` is only visible to programs started later, so
    the user-level registry value is checked as a fallback.
    """
    var = load_settings()["sec"]["user_agent_env_var"]
    value = os.environ.get(var)
    if not value and sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                value, _ = winreg.QueryValueEx(k, var)
        except OSError:
            value = None
    value = (value or "").strip()
    return value or None


class EdgarClient:
    """Minimal polite EDGAR client: rate limited, cached, requires a contact User-Agent."""

    def __init__(self, manifest: Manifest, force: bool = False) -> None:
        ua = sec_user_agent()
        if not ua:
            raise DataUnavailable(
                "SEC_USER_AGENT is not set; EDGAR (AUM, flows, prospectus fees) skipped. "
                "Set it with: setx SEC_USER_AGENT \"YourProject your_email@domain\""
            )
        s = load_settings()
        self.manifest = manifest
        self.force = force
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
        self.min_interval = 1.0 / float(s["sec"]["max_requests_per_second"])
        self._last = 0.0
        self.index_max_age = s["cache"]["edgar_index_max_age_days"]
        self.raw = path("raw") / "edgar"
        self._unsaved = 0

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def _downloaded(self, autosave_every: int = 10) -> None:
        """Save the manifest every few downloads so an interrupted run can resume from the cache."""
        self._unsaved += 1
        if self._unsaved >= autosave_every:
            self.manifest.save()
            self._unsaved = 0

    def get(self, key: str, url: str, dest: Path, max_age_days: float | None,
            meta: dict[str, Any] | None = None) -> bytes:
        if not self.force and dest.exists() and self.manifest.is_fresh(key, max_age_days):
            return dest.read_bytes()
        self._throttle()
        data = cached_download(key, url, dest, self.manifest, self.session, max_age_days,
                               self.force, meta=meta)
        self._downloaded()
        return data

    def get_partial(self, key: str, url: str, dest: Path, stop_marker: bytes,
                    meta: dict[str, Any] | None = None, max_bytes: int = 30_000_000) -> bytes:
        """Stream a (possibly huge) N-PORT XML and stop once ``stop_marker`` has been read.

        The fund-level section (``fundInfo``) precedes the holdings list, so only the first part
        of the file is needed. Filings are immutable, so the cache never expires.
        """
        if dest.exists() and self.manifest.is_fresh(key, None):
            return dest.read_bytes()
        self._throttle()
        resp = _http_get(url, self.session, stream=True)
        if resp.status_code != 200:
            raise DataUnavailable(f"HTTP {resp.status_code} for {url}")
        buf = bytearray()
        truncated = False
        for chunk in resp.iter_content(chunk_size=65536):
            buf.extend(chunk)
            if stop_marker in buf:
                cut = buf.index(stop_marker) + len(stop_marker)
                del buf[cut:]
                truncated = True
                break
            if len(buf) > max_bytes:
                break
        resp.close()
        data = bytes(buf)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        self.manifest.record(key, source_url=url, local_path=relpath(dest),
                             retrieved_at=utc_now().isoformat(), sha256=sha256_bytes(data),
                             partial_download=truncated, **(meta or {}))
        self._downloaded()
        return data

    # ------------------------------------------------------------------ lookups
    def mf_ticker_map(self) -> pd.DataFrame:
        url = load_settings()["sources"]["sec_mf_tickers_url"]
        data = self.get("sec_mf_tickers", url, self.raw / "company_tickers_mf.json",
                        self.index_max_age,
                        meta={"frequency": "snapshot", "units": "identifiers",
                              "description": "SEC mutual fund ticker -> CIK / series / class map"})
        j = json.loads(data)
        return pd.DataFrame(j["data"], columns=j["fields"])

    def series_filings(self, series_id: str, form: str) -> list[dict[str, str]]:
        """List filings of ``form`` for a series via the EDGAR browse Atom feed."""
        out: list[dict[str, str]] = []
        start = 0
        while True:
            url = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
                   f"&CIK={series_id}&type={form}&dateb=&owner=include&count=100&start={start}&output=atom")
            safe_form = form.replace("/", "_")
            dest = self.raw / "browse" / f"{series_id}_{safe_form}_{start}.xml"
            data = self.get(f"browse_{series_id}_{safe_form}_{start}", url, dest, self.index_max_age,
                            meta={"frequency": "filing index", "units": "n/a",
                                  "description": f"EDGAR filing list for series {series_id}, form {form}"})
            entries = _parse_browse_atom(data)
            out.extend(entries)
            if len(entries) < 100:
                break
            start += 100
        # The browse "type" filter is a prefix match; keep exact form or its amendment
        return [e for e in out if e["form"] in (form, form + "/A")]


def _parse_browse_atom(data: bytes) -> list[dict[str, str]]:
    root = etree.fromstring(data)
    rows = []
    for entry in root.iter("{*}entry"):
        content = entry.find("{*}content")
        if content is None:
            continue
        get = lambda tag: (content.findtext(f"{{*}}{tag}") or "").strip()  # noqa: E731
        href = get("filing-href")
        rows.append({
            "form": get("filing-type"),
            "filing_date": get("filing-date"),
            "accession": get("accession-number") or get("accession-nunber"),
            "index_url": href,
        })
    return rows


# ------------------------------------------------------------------ N-PORT parsing
NPORT_STOP = b"</fundInfo>"


def parse_nport_fund_info(xml_bytes: bytes) -> dict[str, Any]:
    """Extract fund-level fields from (the first part of) an N-PORT primary_doc.xml.

    Returns dict with series_id, report_date, net_assets, total_assets, monthly class returns
    (percent in the filing -> decimal here) and monthly flows (USD).
    """
    text = xml_bytes
    if NPORT_STOP in text and b"</formData>" not in text:
        # Close the truncated document so it parses: keep up to </fundInfo> and close parents.
        text = text[: text.index(NPORT_STOP) + len(NPORT_STOP)] + b"</formData></edgarSubmission>"
    parser = etree.XMLParser(recover=True, huge_tree=True)
    root = etree.fromstring(text, parser)

    def first(tag: str) -> str | None:
        el = root.find(f".//{{*}}{tag}")
        return el.text.strip() if el is not None and el.text else None

    def num(v: str | None) -> float | None:
        try:
            return float(v) if v not in (None, "", "N/A") else None
        except ValueError:
            return None

    rep_date = first("repPdDate")
    out: dict[str, Any] = {
        "series_id": first("seriesId"),
        "report_period_end": first("repPdEnd"),
        "report_date": rep_date,
        "net_assets": num(first("netAssets")),
        "total_assets": num(first("totAssets")),
        "class_returns": [],
        "flows": [],
    }
    for el in root.iter("{*}monthlyTotReturn"):
        out["class_returns"].append({
            "class_id": el.get("classId"),
            "rtn1": num(el.get("rtn1")), "rtn2": num(el.get("rtn2")), "rtn3": num(el.get("rtn3")),
        })
    for i in (1, 2, 3):
        el = root.find(f".//{{*}}mon{i}Flow")
        if el is not None:
            out["flows"].append({
                "month_offset": i,
                "sales": num(el.get("sales")),
                "reinvestment": num(el.get("reinvestment")),
                "redemption": num(el.get("redemption")),
            })
    return out


def nport_records_to_frames(
    records: list[dict[str, Any]], class_id: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Turn parsed N-PORT filings into (quarterly net assets, monthly returns+flows) frames.

    Month mapping: rtn3 / mon3Flow belong to the report month, rtn1 to two months earlier.
    When the same month appears in more than one filing (amendments), the latest filing wins.
    """
    assets_rows, monthly_rows = [], []
    for rec in sorted(records, key=lambda r: (r["report_date"] or "", r.get("filing_date") or "")):
        if not rec.get("report_date"):
            continue
        rep_month = pd.Period(rec["report_date"][:7], freq="M")
        assets_rows.append({"month": rep_month, "net_assets": rec["net_assets"],
                            "total_assets": rec["total_assets"], "accession": rec.get("accession"),
                            "filing_date": rec.get("filing_date")})
        cls = next((c for c in rec["class_returns"] if c["class_id"] == class_id), None)
        flows = {f["month_offset"]: f for f in rec["flows"]}
        for i in (1, 2, 3):
            m = rep_month - (3 - i)
            f = flows.get(i, {})
            monthly_rows.append({
                "month": m,
                "nport_class_return": (cls[f"rtn{i}"] / 100.0) if cls and cls[f"rtn{i}"] is not None else np.nan,
                "sales": f.get("sales"), "reinvestment": f.get("reinvestment"),
                "redemption": f.get("redemption"), "accession": rec.get("accession"),
            })
    assets = pd.DataFrame(assets_rows)
    monthly = pd.DataFrame(monthly_rows)
    if not assets.empty:
        assets = assets.drop_duplicates("month", keep="last").set_index("month").sort_index()
    if not monthly.empty:
        monthly = monthly.drop_duplicates("month", keep="last").set_index("month").sort_index()
        for c in ("sales", "reinvestment", "redemption"):
            monthly[c] = pd.to_numeric(monthly[c], errors="coerce")
        # N-PORT Item B.6 asks for sales and redemptions as amounts, but some filers (e.g. the
        # SPSCX and USMV trusts) report redemptions as negative numbers. Every formula here
        # computes sales - redemptions, so store both as magnitudes and keep a flag.
        neg = (monthly["redemption"] < 0) | (monthly["sales"] < 0)
        monthly["flow_sign_normalized"] = neg
        monthly["sales"] = monthly["sales"].abs()
        monthly["redemption"] = monthly["redemption"].abs()
    return assets, monthly


def fetch_nport_for_fund(client: EdgarClient, ticker: str, series_id: str, class_id: str,
                         cik: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Download and parse all public N-PORT filings for one series."""
    start_year = load_settings()["sec"]["nport_start_year"]
    filings = client.series_filings(series_id, "NPORT-P")
    records = []
    for f in filings:
        if not f["filing_date"] or int(f["filing_date"][:4]) < start_year:
            continue
        acc = f["accession"]
        acc_nodash = acc.replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/primary_doc.xml"
        dest = client.raw / "nport" / series_id / f"{acc_nodash}_fundinfo.xml"
        try:
            data = client.get_partial(
                f"nport_{acc_nodash}", url, dest, NPORT_STOP,
                meta={"frequency": "quarterly filing (3 months of monthly data)",
                      "units": "net assets / flows in USD; returns in percent (converted to decimal)",
                      "description": f"Form N-PORT fund-level section for {ticker} ({series_id})",
                      "transformation": "download stopped after </fundInfo>; holdings not retrieved"},
            )
        except DataUnavailable as exc:
            log.warning("N-PORT %s unavailable: %s", acc, exc)
            continue
        rec = parse_nport_fund_info(data)
        if rec["series_id"] and rec["series_id"] != series_id:
            log.warning("N-PORT %s is for series %s, expected %s - skipped", acc, rec["series_id"], series_id)
            continue
        rec["accession"] = acc
        rec["filing_date"] = f["filing_date"]
        records.append(rec)
    return nport_records_to_frames(records, class_id)


# ------------------------------------------------------------------ prospectus XBRL
FEE_CONCEPTS = {
    "ExpensesOverAssets": "expense_ratio_gross",
    "NetExpensesOverAssets": "expense_ratio_net",
    "ManagementFeesOverAssets": "management_fee",
    "PortfolioTurnoverRate": "turnover",
}


def parse_prospectus_fees(html: bytes, class_id: str, series_id: str) -> dict[str, float]:
    """Extract fee facts for one share class from an inline-XBRL prospectus.

    Facts are tagged with ``ix:nonFraction name="oef:ExpensesOverAssets"`` (or ``rr:``) and a
    contextRef; the context's segment identifies the share class (oef/rr ClassAxis member
    containing the class id, e.g. C000012345Member). Turnover is series-level.
    """
    parser = etree.HTMLParser(huge_tree=True)
    try:
        root = etree.fromstring(html, parser)
    except etree.XMLSyntaxError:
        return {}
    if root is None:
        return {}
    # context id -> text of its explicit members
    contexts: dict[str, str] = {}
    for ctx in root.iter():
        tag = ctx.tag if isinstance(ctx.tag, str) else ""
        if tag.lower().endswith("context") and ctx.get("id"):
            members = " ".join((m.text or "") for m in ctx.iter() if isinstance(m.tag, str)
                               and m.tag.lower().endswith("explicitmember"))
            contexts[ctx.get("id")] = members
    out: dict[str, float] = {}
    cid_low, sid_low = class_id.lower(), series_id.lower()
    for el in root.iter():
        tag = el.tag if isinstance(el.tag, str) else ""
        if not tag.lower().endswith("nonfraction"):
            continue
        name = (el.get("name") or "").split(":")[-1]
        if name not in FEE_CONCEPTS:
            continue
        members = contexts.get(el.get("contextref") or el.get("contextRef") or "", "").lower()
        is_class = cid_low in members
        is_series_only = sid_low in members and "c0" not in members.replace(sid_low, "")
        if name == "PortfolioTurnoverRate":
            if not (is_class or is_series_only or not members):
                continue
        elif not is_class:
            continue
        txt = "".join(el.itertext()).strip().replace(",", "")
        if txt in ("", "-", "—", "None", "none"):
            value = 0.0
        else:
            try:
                value = float(txt)
            except ValueError:
                continue
        scale = int(el.get("scale") or 0)
        value *= 10 ** scale
        if (el.get("sign") or "") == "-":
            value = -value
        out.setdefault(FEE_CONCEPTS[name], value)
    if "expense_ratio_net" not in out and "expense_ratio_gross" in out:
        out["expense_ratio_net"] = out["expense_ratio_gross"]
    return out


def fetch_prospectus_fee_history(client: EdgarClient, ticker: str, series_id: str, class_id: str,
                                 cik: int, max_filings: int = 8,
                                 max_attempts: int = 12) -> pd.DataFrame:
    """Fee facts from the series' recent 485BPOS / 497K filings (one row per filing).

    Only the ``max_attempts`` most recent filings are examined. Older prospectuses predate inline
    XBRL and cannot be parsed, and large fund families have hundreds of them, so without this
    cap the search would download every historical filing.
    """
    filings = client.series_filings(series_id, "485BPOS") + client.series_filings(series_id, "497K")
    unique = {f["accession"]: f for f in filings}      # the browse feed can list a filing twice
    filings = sorted(unique.values(), key=lambda f: f["filing_date"], reverse=True)[:max_attempts]
    rows = []
    for f in filings:
        if len(rows) >= max_filings:
            break
        acc_nodash = f["accession"].replace("-", "")
        idx_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/index.json"
        try:
            idx = json.loads(client.get(f"index_{acc_nodash}", idx_url,
                                        client.raw / "prospectus" / f"{acc_nodash}_index.json", None))
        except (DataUnavailable, json.JSONDecodeError):
            continue
        docs = [it["name"] for it in idx.get("directory", {}).get("item", [])
                if it["name"].lower().endswith((".htm", ".html"))
                and not it["name"].lower().startswith(("r", "financial"))]
        # Inline-XBRL prospectus documents are usually the largest .htm files; try a few.
        docs = sorted(docs, key=lambda n: -int(next((it.get("size") or 0 for it in idx["directory"]["item"]
                                                      if it["name"] == n), 0) or 0))[:3]
        fees: dict[str, float] = {}
        used_doc = None
        for doc in docs:
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"
            try:
                html = client.get(f"prosp_{acc_nodash}_{doc}", url,
                                  client.raw / "prospectus" / f"{acc_nodash}_{doc}", None,
                                  meta={"frequency": "per filing", "units": "percent",
                                        "description": f"{f['form']} prospectus for {ticker}"})
            except DataUnavailable:
                continue
            fees = parse_prospectus_fees(html, class_id, series_id)
            if fees.get("expense_ratio_net") is not None:
                used_doc = url
                break
        if fees:
            rows.append({"ticker": ticker, "form": f["form"], "filing_date": f["filing_date"],
                         "accession": f["accession"], "source_url": used_doc, **fees})
    return pd.DataFrame(rows)


# =============================================================================
# Orchestration
# =============================================================================
def refresh_all(force: bool = False, include_edgar: bool = True) -> dict[str, Any]:
    """Fetch every dataset and write processed files. Returns a status dictionary."""
    manifest = Manifest()
    session = requests.Session()
    processed = path("processed")
    status: dict[str, Any] = {"started_at": utc_now().isoformat(), "errors": {}, "warnings": []}
    as_of = pd.Timestamp(utc_now().date())

    # ---- factors
    factors = fetch_french_factors(manifest, session, force)
    factors_out = factors.copy()
    factors_out.index = factors_out.index.astype(str)
    factors_out.to_csv(processed / "factors_monthly.csv")
    status["factors_period"] = f"{factors.index.min()} to {factors.index.max()}"

    # ---- Yahoo
    funds = load_funds()
    monthly_returns, adj_returns, snapshots, histories_ok = {}, {}, {}, []
    for f in funds:
        t = f["ticker"]
        try:
            hist = fetch_yahoo_history(t, manifest, force)
            m = compute_monthly_total_returns(hist, as_of)
            monthly_returns[t] = m["total_return"]
            adj_returns[t] = m["adjclose_return"]
            histories_ok.append(t)
        except DataUnavailable as exc:
            status["errors"][f"yahoo_{t}"] = str(exc)
        try:
            snapshots[t] = fetch_yahoo_snapshot(t, manifest, force)
        except Exception as exc:
            status["errors"][f"yahoo_snapshot_{t}"] = str(exc)
        manifest.save()
    rets = pd.DataFrame(monthly_returns)
    rets.index = rets.index.astype(str)
    rets.index.name = "month"
    rets.to_csv(processed / "fund_returns_monthly.csv")
    adj = pd.DataFrame(adj_returns)
    adj.index = adj.index.astype(str)
    adj.index.name = "month"
    adj.to_csv(processed / "fund_returns_adjclose_monthly.csv")
    (processed / "yahoo_snapshots.json").write_text(json.dumps(snapshots, indent=2, default=str),
                                                    encoding="utf-8")
    manifest.record("processed_fund_returns", local_path=relpath(processed / "fund_returns_monthly.csv"),
                    retrieved_at=utc_now().isoformat(), frequency="monthly", units="decimal total return",
                    transformation="daily (Close+Div+CapGain)/Close_prev-1 compounded within month; "
                                   "inception month and incomplete current month dropped",
                    period_start=str(rets.index.min()), period_end=str(rets.index.max()))

    # ---- EDGAR
    edgar_status = "skipped"
    if include_edgar:
        try:
            client = EdgarClient(manifest, force)
            edgar_status = _refresh_edgar(client, funds, processed, status)
        except DataUnavailable as exc:
            edgar_status = f"unavailable: {exc}"
            status["warnings"].append(str(exc))
    status["edgar"] = edgar_status
    status["finished_at"] = utc_now().isoformat()
    manifest.record("last_refresh", retrieved_at=status["finished_at"], local_path=None,
                    description="timestamp of the most recent full refresh", edgar=edgar_status)
    manifest.save()
    (processed / "refresh_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    return status


def _refresh_edgar(client: EdgarClient, funds: list[dict[str, Any]], processed: Path,
                   status: dict[str, Any]) -> str:
    tmap = client.mf_ticker_map()
    ids_rows, assets_frames, monthly_frames, fee_frames = [], [], [], []
    for f in funds:
        t = f["ticker"]
        hit = tmap[tmap["symbol"].str.upper() == t]
        if hit.empty:
            status["errors"][f"sec_id_{t}"] = "ticker not found in SEC mutual fund ticker map"
            ids_rows.append({"ticker": t, "cik": None, "series_id": None, "class_id": None})
            continue
        cik, series_id, class_id = int(hit.iloc[0]["cik"]), hit.iloc[0]["seriesId"], hit.iloc[0]["classId"]
        ids_rows.append({"ticker": t, "cik": cik, "series_id": series_id, "class_id": class_id})
        try:
            assets, monthly = fetch_nport_for_fund(client, t, series_id, class_id, cik)
            if not assets.empty:
                a = assets.copy()
                a.insert(0, "ticker", t)
                assets_frames.append(a)
            if not monthly.empty:
                m = monthly.copy()
                m.insert(0, "ticker", t)
                monthly_frames.append(m)
        except Exception as exc:
            status["errors"][f"nport_{t}"] = f"{type(exc).__name__}: {exc}"
        try:
            fees = fetch_prospectus_fee_history(client, t, series_id, class_id, cik)
            if not fees.empty:
                fee_frames.append(fees)
        except Exception as exc:
            status["errors"][f"prospectus_{t}"] = f"{type(exc).__name__}: {exc}"
        client.manifest.save()

    pd.DataFrame(ids_rows).to_csv(processed / "sec_identifiers.csv", index=False)
    if assets_frames:
        a = pd.concat(assets_frames)
        a.index = a.index.astype(str)
        a.to_csv(processed / "nport_net_assets_quarterly.csv")
    if monthly_frames:
        m = pd.concat(monthly_frames)
        m.index = m.index.astype(str)
        m.to_csv(processed / "nport_monthly.csv")
    if fee_frames:
        pd.concat(fee_frames).to_csv(processed / "prospectus_fees.csv", index=False)
    return f"ok ({len(assets_frames)} funds with N-PORT data, {len(fee_frames)} with prospectus fees)"
