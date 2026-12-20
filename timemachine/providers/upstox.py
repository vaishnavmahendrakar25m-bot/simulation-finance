"""Indian market (NSE indices, stocks and F&O) via the Upstox API — REAL data.

* Instrument list: https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz
  (public, refreshed daily; only contains contracts that are still live).
* 1-minute candles: GET https://api.upstox.com/v3/historical-candle/{key}/minutes/1/{to}/{from}
  -> [timestamp, open, high, low, close, volume, open_interest]
* Contracts that have expired since the replay date (e.g. replaying an expiry
  day) are only available through Upstox's expired-instruments API, which
  needs an access token (and may need a paid Upstox plan). Tried best-effort.
"""
from __future__ import annotations

import gzip
import json
import time as _time
from datetime import date, datetime, timedelta
from urllib.parse import quote

import requests

from .base import Bar, Contract, Provider, ProviderError, IN_MARKET, CACHE_DIR

MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
API = "https://api.upstox.com"


class UpstoxProvider(Provider):
    key = "upstox"
    title = "India (NSE) — Upstox API (real data)"
    market = IN_MARKET
    real_data = True

    def __init__(self, settings: dict):
        super().__init__(settings)
        self.token = (settings.get("upstox_access_token") or "").strip()
        self.expiry_days = int(settings.get("upstox_expiry_days") or 45)
        self.strike_band = float(settings.get("upstox_strike_band_pct") or 10) / 100.0
        # NSE candle volume is reported as quantity (units); we show/cap in lots.
        self.option_volume_is_quantity = str(settings.get("upstox_volume_is_quantity", "true")).lower() != "false"
        self._master: list[dict] | None = None
        self._und_keys: dict[str, str] = {}

    # ------------------------------------------------------------------ http
    def _headers(self) -> dict:
        h = {"Accept": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _get(self, url: str, params: dict | None = None) -> dict:
        for attempt in range(5):
            try:
                resp = requests.get(url, params=params, headers=self._headers(), timeout=30)
            except requests.RequestException as e:
                if attempt == 4:
                    raise ProviderError(f"Network error talking to Upstox: {e}")
                _time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code == 429:
                _time.sleep(2)
                continue
            if resp.status_code in (401, 403):
                raise ProviderError("Upstox refused the request (401/403). Generate a fresh access "
                                    "token (they expire daily) and paste it in Settings.")
            if resp.status_code >= 400:
                raise ProviderError(f"Upstox error {resp.status_code}: {resp.text[:200]}")
            return resp.json()
        raise ProviderError("Upstox kept rate-limiting; try again shortly.")

    # ------------------------------------------------------------- master
    def _load_master(self) -> list[dict]:
        if self._master is not None:
            return self._master
        today = date.today().isoformat()
        path = CACHE_DIR / "upstox" / f"NSE_master_{today}.json.gz"
        if not path.exists():
            self.status = "Downloading NSE instrument list from Upstox…"
            try:
                resp = requests.get(MASTER_URL, timeout=120)
                resp.raise_for_status()
            except requests.RequestException as e:
                raise ProviderError(f"Could not download the Upstox instrument list: {e}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(resp.content)
            for old in path.parent.glob("NSE_master_*.json.gz"):
                if old != path:
                    old.unlink(missing_ok=True)
        with gzip.open(path, "rt", encoding="utf-8") as f:
            rows = json.load(f)
        self._master = [r for r in rows if r.get("segment") in ("NSE_FO", "NSE_EQ", "NSE_INDEX")]
        return self._master

    def _underlying_key(self, symbol: str) -> str:
        symbol = symbol.upper()
        if symbol in self._und_keys:
            return self._und_keys[symbol]
        rows = self._load_master()
        key = None
        for r in rows:
            if r.get("segment") == "NSE_FO" and (r.get("underlying_symbol") or "").upper() == symbol \
                    and r.get("underlying_key"):
                key = r["underlying_key"]
                break
        if key is None:
            for r in rows:
                if r.get("segment") == "NSE_EQ" and (r.get("trading_symbol") or "").upper() == symbol:
                    key = r["instrument_key"]
                    break
        if key is None:
            raise ProviderError(f"'{symbol}' not found on NSE via Upstox. Use the F&O symbol, "
                                f"e.g. NIFTY, BANKNIFTY, FINNIFTY, RELIANCE, HDFCBANK.")
        self._und_keys[symbol] = key
        return key

    def underlying_tradable_for(self, symbol: str) -> bool:
        return not self._underlying_key(symbol).startswith("NSE_INDEX")

    # ------------------------------------------------------------ candles
    @staticmethod
    def _parse_candles(data: dict) -> list[Bar]:
        out = []
        for c in (data.get("data") or {}).get("candles") or []:
            ts = int(datetime.fromisoformat(c[0]).timestamp())
            oi = c[6] if len(c) > 6 else None
            out.append(Bar(ts, float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0),
                           float(oi) if oi is not None else None))
        return out

    def _candles(self, key: str, d: date) -> list[Bar]:
        url = f"{API}/v3/historical-candle/{quote(key, safe='')}/minutes/1/{d.isoformat()}/{d.isoformat()}"
        return self.filter_session(self._parse_candles(self._get(url)), d)

    def _expired_candles(self, key: str, d: date) -> list[Bar]:
        url = f"{API}/v2/expired-instruments/historical-candle/{quote(key, safe='')}/1minute/{d.isoformat()}/{d.isoformat()}"
        return self.filter_session(self._parse_candles(self._get(url)), d)

    def underlying_bars(self, symbol: str, d: date) -> list[Bar]:
        key = self._underlying_key(symbol)
        self.status = f"Loading {symbol.upper()} minute candles for {d}…"
        return self.cached_bars(d, f"und_{key}", lambda: self._candles(key, d))

    def option_bars(self, c: Contract, d: date) -> list[Bar]:
        if c.extra.get("expired"):
            return self.cached_bars(d, f"opt_{c.id}", lambda: self._expired_candles(c.id, d))
        return self.cached_bars(d, f"opt_{c.id}", lambda: self._candles(c.id, d))

    # ---------------------------------------------------------- contracts
    def _label(self, symbol, exp: str, k: float, right: str) -> str:
        return f"{symbol} {datetime.fromisoformat(exp).strftime('%d%b').upper()} {k:g} {'CE' if right == 'C' else 'PE'}"

    def contracts(self, symbol: str, d: date, ref_price: float) -> list[Contract]:
        symbol = symbol.upper()
        und_key = self._underlying_key(symbol)
        lo_k, hi_k = ref_price * (1 - self.strike_band), ref_price * (1 + self.strike_band)
        last_exp = d + timedelta(days=self.expiry_days)
        out: list[Contract] = []
        seen_exp: set[str] = set()
        for r in self._load_master():
            if r.get("segment") != "NSE_FO" or r.get("instrument_type") not in ("CE", "PE"):
                continue
            if (r.get("underlying_symbol") or "").upper() != symbol:
                continue
            exp_ms = r.get("expiry")
            if not exp_ms:
                continue
            exp = datetime.fromtimestamp(exp_ms / 1000, self.market.tz).date()
            k = float(r.get("strike_price") or 0)
            if not (d <= exp <= last_exp and lo_k <= k <= hi_k):
                continue
            right = "C" if r["instrument_type"] == "CE" else "P"
            seen_exp.add(exp.isoformat())
            out.append(Contract(r["instrument_key"], symbol, exp.isoformat(), k, right,
                                float(r.get("lot_size") or 1), self._label(symbol, exp.isoformat(), k, right)))

        # Contracts that expired between the replay date and today are no longer in the
        # live list. Try the expired-instruments API (needs token; may need a paid plan).
        today = datetime.now(self.market.tz).date()
        if d < today:
            self.status = "Looking up contracts that have expired since the replay date…"
            try:
                exps = self._get(f"{API}/v2/expired-instruments/expiries",
                                 {"instrument_key": und_key}).get("data") or []
                for e in exps:
                    if e in seen_exp or not (d.isoformat() <= e < today.isoformat()) or e > last_exp.isoformat():
                        continue
                    rows = self._get(f"{API}/v2/expired-instruments/option/contract",
                                     {"instrument_key": und_key, "expiry_date": e}).get("data") or []
                    for r in rows:
                        k = float(r.get("strike_price") or 0)
                        if not (lo_k <= k <= hi_k) or r.get("instrument_type") not in ("CE", "PE"):
                            continue
                        right = "C" if r["instrument_type"] == "CE" else "P"
                        out.append(Contract(r["instrument_key"], symbol, e, k, right,
                                            float(r.get("lot_size") or 1), self._label(symbol, e, k, right),
                                            {"expired": True}))
                    seen_exp.add(e)
            except ProviderError as err:
                self.status = (f"Note: contracts that expired after {d} could not be loaded "
                               f"({err}). Later expiries are available.")
        if not out:
            raise ProviderError(f"No option contracts found for {symbol} around {d}.")
        return out
