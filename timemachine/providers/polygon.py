"""US stocks/ETFs + options via Polygon.io (also served as api.massive.com).

Uses REAL recorded 1-minute aggregates:
  GET /v2/aggs/ticker/{ticker}/range/1/minute/{date}/{date}
  GET /v3/reference/options/contracts?underlying_ticker=...&as_of=...
A free key is limited to ~5 requests/minute, so option bars are fetched on
demand, cached on disk, and throttled here.
"""
from __future__ import annotations

import threading
import time as _time
from datetime import date, timedelta

import requests

from .base import Bar, Contract, Provider, ProviderError, US_MARKET


class _RateLimiter:
    def __init__(self, per_minute: float):
        self.interval = 60.0 / max(per_minute, 0.1)
        self.lock = threading.Lock()
        self.next_ok = 0.0

    def wait(self):
        with self.lock:
            now = _time.monotonic()
            delay = self.next_ok - now
            self.next_ok = max(now, self.next_ok) + self.interval
        if delay > 0:
            _time.sleep(delay)


class PolygonProvider(Provider):
    key = "polygon"
    title = "US market — Polygon.io / Massive (real data, API key)"
    market = US_MARKET
    real_data = True
    option_volume_is_quantity = False

    def __init__(self, settings: dict):
        super().__init__(settings)
        self.api_key = (settings.get("polygon_api_key") or "").strip()
        self.base = (settings.get("polygon_base_url") or "https://api.polygon.io").rstrip("/")
        self.limiter = _RateLimiter(float(settings.get("polygon_calls_per_minute") or 5))
        self.expiry_days = int(settings.get("polygon_expiry_days") or 30)
        self.strike_band = float(settings.get("polygon_strike_band_pct") or 8) / 100.0
        if not self.api_key:
            raise ProviderError("Polygon API key missing. Add it in Settings (free key at polygon.io).")

    def _get(self, url: str, params: dict | None = None) -> dict:
        params = dict(params or {})
        params["apiKey"] = self.api_key
        for attempt in range(6):
            self.limiter.wait()
            try:
                resp = requests.get(url, params=params, timeout=30)
            except requests.RequestException as e:
                if attempt == 5:
                    raise ProviderError(f"Network error talking to Polygon: {e}")
                _time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code == 429:
                self.status = "Polygon rate limit hit — waiting…"
                _time.sleep(15)
                continue
            if resp.status_code in (401, 403):
                raise ProviderError(f"Polygon refused the request ({resp.status_code}): "
                                    f"{resp.text[:200]}. Your plan may not include this data.")
            if resp.status_code >= 400:
                raise ProviderError(f"Polygon error {resp.status_code}: {resp.text[:200]}")
            return resp.json()
        raise ProviderError("Polygon kept rate-limiting; try again in a minute.")

    def _aggs(self, ticker: str, d: date) -> list[Bar]:
        url = f"{self.base}/v2/aggs/ticker/{ticker}/range/1/minute/{d.isoformat()}/{d.isoformat()}"
        data = self._get(url, {"adjusted": "true", "sort": "asc", "limit": 50000})
        bars = [Bar(int(r["t"] // 1000), r["o"], r["h"], r["l"], r["c"], r.get("v", 0) or 0)
                for r in data.get("results") or []]
        return self.filter_session(bars, d)

    def underlying_bars(self, symbol: str, d: date) -> list[Bar]:
        symbol = symbol.upper()
        self.status = f"Loading {symbol} minute bars for {d}…"
        return self.cached_bars(d, f"und_{symbol}", lambda: self._aggs(symbol, d))

    def contracts(self, symbol: str, d: date, ref_price: float) -> list[Contract]:
        symbol = symbol.upper()
        name = f"contracts_{symbol}_{self.expiry_days}_{self.strike_band}"
        hit = self.cache_get(d, name)
        if hit is not None:
            return [Contract(**c) for c in hit]
        params = {
            "underlying_ticker": symbol[2:] if symbol.startswith("I:") else symbol,
            "as_of": d.isoformat(),
            "expiration_date.gte": d.isoformat(),
            "expiration_date.lte": (d + timedelta(days=self.expiry_days)).isoformat(),
            "strike_price.gte": round(ref_price * (1 - self.strike_band), 2),
            "strike_price.lte": round(ref_price * (1 + self.strike_band), 2),
            "limit": 1000,
            "sort": "expiration_date",
            "order": "asc",
        }
        url = f"{self.base}/v3/reference/options/contracts"
        out: list[Contract] = []
        page = 0
        while url:
            page += 1
            self.status = f"Loading {symbol} option contracts (page {page})…"
            data = self._get(url, params)
            for r in data.get("results") or []:
                right = "C" if r.get("contract_type") == "call" else "P"
                k = float(r["strike_price"])
                out.append(Contract(r["ticker"], symbol, r["expiration_date"], k, right,
                                    float(r.get("shares_per_contract") or 100),
                                    f"{symbol} {r['expiration_date']} {k:g}{right}"))
            url = data.get("next_url")
            params = None  # next_url already carries the query (apiKey re-added in _get)
        self.cache_put(d, name, [c.__dict__ for c in out])
        return out

    def underlying_tradable_for(self, symbol: str) -> bool:
        return not symbol.upper().startswith("I:")  # indices (I:SPX) are not tradable

    def option_bars(self, c: Contract, d: date) -> list[Bar]:
        return self.cached_bars(d, f"opt_{c.id}", lambda: self._aggs(c.id, d))
