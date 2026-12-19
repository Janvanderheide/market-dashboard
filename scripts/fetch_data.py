#!/usr/bin/env python3
"""Fetch market data and write site/data.json.

Runs on GitHub Actions every 15 minutes. Uses only free sources that need no API key:
  - CNBC quote and chart feeds: S&P 500, AEX, VIX, gold, SpaceX, US 10y yield (about 15 min delayed)
  - Kraken: Bitcoin daily history
  - alternative.me: Bitcoin Fear & Greed index
  - New York Fed: fed funds target range and effective rate
  - ECB data portal: ECB deposit rate, Dutch mortgage rates, Dutch 10y bond yield

If one source fails, the value from the currently published data.json is kept,
so a single outage never blanks the dashboard.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
import http.cookiejar
from datetime import date, datetime, timedelta, timezone

OUT = os.path.join(os.path.dirname(__file__), "..", "site", "data.json")
PREV_URL = os.environ.get("PREVIOUS_DATA_URL", "")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# Assets shown on the dashboard. "kind" decides how signals are worded.
ASSETS = {
    "sp500": {"cnbc": ".SPX", "name": "S&P 500", "unit": "pts"},
    "aex": {"cnbc": ".AEX", "name": "AEX", "unit": "pts"},
    "spacex": {"cnbc": "SPCX", "name": "SpaceX", "unit": "USD", "listed_only": True},
    "gold": {"cnbc": "@GC.1", "name": "Gold", "unit": "USD/oz"},
    "bitcoin": {"cnbc": "BTC.CM=", "kraken": "XBTUSD", "name": "Bitcoin", "unit": "USD"},
    "vix": {"cnbc": ".VIX", "name": "VIX", "unit": "pts"},
    "us10y": {"cnbc": "US10Y", "name": "US 10y Treasury", "unit": "%"},
}

# Fed meeting dates (second day = decision day). Source: federalreserve.gov FOMC calendar.
FOMC_DECISIONS = [
    "2026-12-09",
    "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09",
    "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17",
]


_JAR = http.cookiejar.CookieJar()
_OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_JAR))
_YAHOO_CRUMB = None


def http_get(url: str, timeout: int = 20) -> bytes:
    last = None
    for attempt in range(2):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with _OPENER.open(req, timeout=timeout) as r:
                body = r.read()
            print(f"  ok   {time.time() - t0:5.1f}s {url[:110]}", flush=True)
            return body
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  FAIL {time.time() - t0:5.1f}s {url[:110]}: {e}", flush=True)
            time.sleep(2)
    raise RuntimeError(f"GET failed: {last}")


# ---------- sources ----------

def _cnbc_bars(symbol: str, rng: str) -> list:
    url = f"https://ts-api.cnbc.com/harmony/app/charts/{rng}.json?symbol={urllib.parse.quote(symbol)}"
    bars = json.loads(http_get(url))["barData"]["priceBars"] or []
    out = []
    for b in bars:
        d = b["tradeTime"][:8]
        out.append([f"{d[:4]}-{d[4:6]}-{d[6:8]}", round(float(b["close"]), 4), b.get("volume") or 0])
    return out


def cnbc_quote(symbols: list) -> dict:
    url = (
        "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols="
        + urllib.parse.quote("|".join(symbols), safe="|")
        + "&requestMethod=itv&noform=0&partnerId=2&fund=1&exthrs=1&output=json"
    )
    rows = json.loads(http_get(url))["FormattedQuoteResult"]["FormattedQuote"]
    f = lambda v: float(str(v).replace(",", "").replace("%", "")) if v not in (None, "", "UNCH") else None  # noqa: E731
    out = {}
    for r in rows:
        try:
            out[r["symbol"]] = {"price": f(r.get("last")), "previousClose": f(r.get("previous_day_closing")),
                                 "time": r.get("last_time"), "currency": r.get("currencyCode"),
                                 "exchange": r.get("exchange")}
        except Exception:  # noqa: BLE001
            pass
    return out


def cnbc_history(symbol: str, listed_only: bool = False) -> list:
    """Daily closes for the last year, weekly closes before that (5 years)."""
    daily = _cnbc_bars(symbol, "1Y")
    if listed_only:  # drop placeholder bars from before the first real trade (e.g. pre-IPO)
        first = next((i for i, b in enumerate(daily) if b[2]), None)
        daily = daily[first:] if first is not None else daily
    try:
        weekly = _cnbc_bars(symbol, "5Y")
    except Exception:  # noqa: BLE001
        weekly = []
    start = daily[0][0] if daily else "9999"
    series = [[d, v] for d, v, vol in weekly if d < start and (vol or not listed_only)]
    series += [[d, v] for d, v, _ in daily]
    return series


def kraken_daily(pair: str) -> list:
    j = json.loads(http_get(f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440"))
    if j.get("error"):
        raise RuntimeError(f"kraken: {j['error']}")
    rows = next(iter(j["result"].values()))
    return [[datetime.fromtimestamp(r[0], tz=timezone.utc).strftime("%Y-%m-%d"), round(float(r[4]), 2)] for r in rows]


def fear_greed() -> dict:
    j = json.loads(http_get("https://api.alternative.me/fng/?limit=365&format=json"))
    rows = j["data"]
    series = [
        [datetime.fromtimestamp(int(r["timestamp"]), tz=timezone.utc).strftime("%Y-%m-%d"), int(r["value"])]
        for r in rows
    ]
    series.sort()
    latest = rows[0]
    return {
        "value": int(latest["value"]),
        "label": latest["value_classification"],
        "updated": series[-1][0],
        "nextUpdateSeconds": int(latest.get("time_until_update") or 0) or None,
        "series": series,
    }


def nyfed_effr(start: str) -> dict:
    """Effective fed funds rate plus the Fed's target range, daily, from the New York Fed."""
    url = f"https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={start}&endDate={date.today().isoformat()}"
    rows = json.loads(http_get(url))["refRates"]
    rows.sort(key=lambda r: r["effectiveDate"])
    eff = [[r["effectiveDate"], float(r["percentRate"])] for r in rows if r.get("percentRate") is not None]
    up = [[r["effectiveDate"], float(r["targetRateTo"])] for r in rows if r.get("targetRateTo") is not None]
    lo = [[r["effectiveDate"], float(r["targetRateFrom"])] for r in rows if r.get("targetRateFrom") is not None]
    if not eff:
        raise RuntimeError("NY Fed: no data")
    return {"fedEffective": eff, "fedUpper": up, "fedLower": lo}


def ecb(flow_key: str, start: str) -> list:
    url = f"https://data-api.ecb.europa.eu/service/data/{flow_key}?format=csvdata&startPeriod={start}"
    text = http_get(url).decode()
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        d, v = row.get("TIME_PERIOD"), row.get("OBS_VALUE")
        if not d or v in (None, ""):
            continue
        out.append([d, round(float(v), 4)])
    out.sort()
    if not out:
        raise RuntimeError(f"ECB {flow_key}: no data")
    return out


# ---------- analytics ----------

def sma(vals: list, n: int):
    return sum(vals[-n:]) / n if len(vals) >= n else None


def rsi(vals: list, n: int = 14):
    if len(vals) < n + 1:
        return None
    gains, losses = 0.0, 0.0
    for i in range(1, n + 1):
        ch = vals[i] - vals[i - 1]
        gains += max(ch, 0)
        losses += max(-ch, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(vals)):
        ch = vals[i] - vals[i - 1]
        ag = (ag * (n - 1) + max(ch, 0)) / n
        al = (al * (n - 1) + max(-ch, 0)) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def pct(a, b):
    return None if a is None or b in (None, 0) else (a / b - 1) * 100


def value_at_or_before(series: list, d: str):
    for sd, v in reversed(series):
        if sd <= d:
            return v
    return None


def ma200_series(series: list) -> list:
    """200-day moving average, only where the last 200 points are daily (not weekly) bars."""
    out, total = [], 0.0
    for i, (d, v) in enumerate(series):
        total += v
        if i >= 200:
            total -= series[i - 200][1]
        ok = i >= 199 and (date.fromisoformat(d) - date.fromisoformat(series[i - 199][0])).days <= 320
        out.append(round(total / 200, 4) if ok else None)
    return out


def asset_stats(series: list) -> dict:
    vals = [v for _, v in series]
    if not vals:
        return {}
    last = vals[-1]
    last_date = date.fromisoformat(series[-1][0])
    year_ago = (last_date - timedelta(days=365)).isoformat()
    window = [v for d, v in series if d >= year_ago]
    hi = max(window) if window else None
    lo = min(window) if window else None
    ma200 = sma(vals, 200)
    ma50 = sma(vals, 50)
    ytd_base = value_at_or_before(series, f"{last_date.year - 1}-12-31")
    return {
        "last": last,
        "ma50": ma50,
        "ma200": ma200,
        "vsMa200": pct(last, ma200),
        "high52w": hi,
        "low52w": lo,
        "fromHigh": pct(last, hi),
        "fromLow": pct(last, lo),
        "rsi14": rsi(vals[-250:]),
        "chg1m": pct(last, value_at_or_before(series, (last_date - timedelta(days=30)).isoformat())),
        "chg1y": pct(last, value_at_or_before(series, year_ago)),
        "chgYtd": pct(last, ytd_base),
        "days": len(vals),
    }


def signal(stats: dict, fng: int | None = None) -> dict:
    """Score: negative = looks cheap, positive = looks expensive. Every point has a reason."""
    score, reasons = 0, []
    v = stats.get("vsMa200")
    if v is not None:
        if v <= -10:
            score -= 2; reasons.append(f"{v:.0f}% below its 200-day average")
        elif v <= -3:
            score -= 1; reasons.append(f"{v:.0f}% below its 200-day average")
        elif v >= 20:
            score += 2; reasons.append(f"+{v:.0f}% above its 200-day average")
        elif v >= 10:
            score += 1; reasons.append(f"+{v:.0f}% above its 200-day average")
        else:
            reasons.append(f"{v:+.0f}% vs its 200-day average (normal range)")
    else:
        reasons.append("less than 200 days of history, so trend signal is limited")
    fh = stats.get("fromHigh")
    if fh is not None:
        if fh <= -25:
            score -= 2; reasons.append(f"{fh:.0f}% below its 1-year high")
        elif fh <= -10:
            score -= 1; reasons.append(f"{fh:.0f}% below its 1-year high")
        elif fh >= -2:
            score += 1; reasons.append("at or near its 1-year high")
    r = stats.get("rsi14")
    if r is not None:
        if r < 30:
            score -= 1; reasons.append(f"RSI {r:.0f}: oversold")
        elif r > 70:
            score += 1; reasons.append(f"RSI {r:.0f}: overbought")
    if fng is not None:
        if fng <= 25:
            score -= 2; reasons.append(f"Fear & Greed {fng}: extreme fear")
        elif fng <= 45:
            score -= 1; reasons.append(f"Fear & Greed {fng}: fear")
        elif fng >= 75:
            score += 2; reasons.append(f"Fear & Greed {fng}: extreme greed")
        elif fng >= 55:
            score += 1; reasons.append(f"Fear & Greed {fng}: greed")
    if score <= -3:
        level, label = "cheap", "Looks cheap"
    elif score <= -1:
        level, label = "cheapish", "Leaning cheap"
    elif score >= 3:
        level, label = "expensive", "Looks expensive"
    elif score >= 1:
        level, label = "pricey", "Leaning expensive"
    else:
        level, label = "fair", "Fair / neutral"
    return {"score": score, "level": level, "label": label, "reasons": reasons}


def trend(series: list, months: int = 3) -> dict:
    """Direction of a rate over the last few months (dates are YYYY-MM-DD or YYYY-MM)."""
    if not series:
        return {}
    last_d, last_v = series[-1]
    if len(last_d) == 7:
        y, m = int(last_d[:4]), int(last_d[5:]) - months
        while m <= 0:
            m += 12
            y -= 1
        ref_d = f"{y:04d}-{m:02d}"
    else:
        ref_d = (date.fromisoformat(last_d) - timedelta(days=months * 30)).isoformat()
    ref = value_at_or_before(series, ref_d)
    if ref is None:
        return {"last": last_v, "date": last_d}
    diff = last_v - ref
    direction = "up" if diff > 0.1 else "down" if diff < -0.1 else "flat"
    return {"last": last_v, "date": last_d, "change3m": round(diff, 3), "direction": direction}


# ---------- main ----------

def load_previous() -> dict:
    if not PREV_URL:
        return {}
    try:
        return json.loads(http_get(PREV_URL, timeout=15))
    except Exception as e:  # noqa: BLE001
        print(f"note: no previous data ({e})", file=sys.stderr)
        return {}


def main() -> int:
    prev = load_previous()
    errors = []
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "assets": {}, "rates": {}}

    def keep_prev(path: list):
        node = prev
        for p in path:
            node = node.get(p, {}) if isinstance(node, dict) else {}
        return node or None

    # Fear & Greed
    try:
        out["fearGreed"] = fear_greed()
    except Exception as e:  # noqa: BLE001
        errors.append(f"fearGreed: {e}")
        out["fearGreed"] = keep_prev(["fearGreed"])
    fng_val = (out.get("fearGreed") or {}).get("value")

    # Assets: one quote call for the latest prices, then history per asset
    try:
        quotes = cnbc_quote([c["cnbc"] for c in ASSETS.values()])
    except Exception as e:  # noqa: BLE001
        errors.append(f"quotes: {e}")
        quotes = {}
    for key, cfg in ASSETS.items():
        try:
            if cfg.get("kraken"):
                series = kraken_daily(cfg["kraken"])  # daily bars, ~2 years
            else:
                series = cnbc_history(cfg["cnbc"], cfg.get("listed_only", False))
            if not series:
                raise RuntimeError("no history")
            q = quotes.get(cfg["cnbc"], {})
            price = q.get("price") or series[-1][1]
            today = date.today().isoformat()
            if q.get("price") is not None:
                if series[-1][0] == today or (q.get("time") or "")[:10] == series[-1][0]:
                    series[-1][1] = price
                elif (q.get("time") or "")[:10] > series[-1][0]:
                    series.append([(q.get("time") or today)[:10], price])
            prev_close = q.get("previousClose") or (series[-2][1] if len(series) > 1 else None)
            a = {"symbol": cfg["cnbc"], "name": cfg["name"], "unit": cfg["unit"], "price": price,
                 "previousClose": prev_close, "currency": q.get("currency"), "exchange": q.get("exchange"),
                 "series": series}
            a["stats"] = asset_stats(series)
            a["ma200"] = ma200_series(series)
            if key not in ("vix", "us10y"):
                a["signal"] = signal(a["stats"], fng_val if key == "bitcoin" else None)
            out["assets"][key] = a
        except Exception as e:  # noqa: BLE001
            errors.append(f"{key}: {e}")
            p = keep_prev(["assets", key])
            if p:
                p["stale"] = True
                out["assets"][key] = p

    # Interest rates
    five_years_ago = (date.today() - timedelta(days=5 * 365)).isoformat()
    rate_sources = {
        "ecbDeposit": lambda: ecb("FM/D.U2.EUR.4F.KR.DFR.LEV", five_years_ago),
        # Dutch mortgage rates on new loans (MFI interest rate statistics), monthly
        "nlMortgageTotal": lambda: ecb("MIR/M.NL.B.A2C.AM.R.A.2250.EUR.N", five_years_ago[:7]),
        "nlMortgage10yPlus": lambda: ecb("MIR/M.NL.B.A2C.P.R.A.2250.EUR.N", five_years_ago[:7]),
        "nlMortgage5to10y": lambda: ecb("MIR/M.NL.B.A2C.O.R.A.2250.EUR.N", five_years_ago[:7]),
        "nlMortgageVariable": lambda: ecb("MIR/M.NL.B.A2C.F.R.A.2250.EUR.N", five_years_ago[:7]),
        # Dutch 10y government bond (monthly) and euro-area AAA 10y yield (daily, early signal)
        "nl10y": lambda: ecb("IRS/M.NL.L.L40.CI.0000.EUR.N.Z", five_years_ago[:7]),
        "euro10yDaily": lambda: ecb("YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y", five_years_ago),
    }
    for key, fn in rate_sources.items():
        try:
            s = fn()
            out["rates"][key] = {"series": s, **trend(s)}
        except Exception as e:  # noqa: BLE001
            errors.append(f"rates.{key}: {e}")
            p = keep_prev(["rates", key])
            if p:
                p["stale"] = True
                out["rates"][key] = p
    try:
        for key, ser in nyfed_effr(five_years_ago).items():
            out["rates"][key] = {"series": ser, **trend(ser)}
    except Exception as e:  # noqa: BLE001
        errors.append(f"rates.fed: {e}")
        for key in ("fedEffective", "fedUpper", "fedLower"):
            p = keep_prev(["rates", key])
            if p:
                p["stale"] = True
                out["rates"][key] = p
    us10 = out["assets"].get("us10y")
    if us10 and us10.get("series"):
        out["rates"]["us10y"] = {"series": us10["series"], **trend(us10["series"])}

    today = date.today().isoformat()
    out["nextFomc"] = next((d for d in FOMC_DECISIONS if d >= today), None)
    out["errors"] = errors

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"wrote {OUT}: {len(out['assets'])} assets, {len(out['rates'])} rate series, {len(errors)} errors")
    for k, a in out["assets"].items():
        sig = (a.get("signal") or {}).get("label", "")
        st = a.get("stats") or {}
        print(f"  {k:8} price={a.get('price')} prev={a.get('previousClose')} points={len(a.get('series') or [])} "
              f"first={a['series'][0][0] if a.get('series') else None} last={a['series'][-1] if a.get('series') else None} "
              f"vsMa200={st.get('vsMa200')} rsi={st.get('rsi14')} signal={sig}")
    for k, r in out["rates"].items():
        print(f"  {k:18} last={r.get('last')} date={r.get('date')} dir={r.get('direction')} points={len(r.get('series') or [])}")
    fg = out.get("fearGreed") or {}
    print(f"  fearGreed {fg.get('value')} {fg.get('label')} {fg.get('updated')}; next FOMC {out.get('nextFomc')}")
    for e in errors:
        print("  error:", e)
    # Fail only if nothing worked, so the live site is not replaced with an empty page.
    return 1 if not out["assets"] and not out["rates"] else 0


if __name__ == "__main__":
    sys.exit(main())
