"""Indian market (NSE) via the Groww Trade API "backtesting" endpoints — REAL data.

Endpoints and headers match Groww's official Python SDK (growwapi 1.5.0):
  GET  https://api.groww.in/v1/historical/expiries   ?exchange&underlying_symbol&year[&month]
  GET  https://api.groww.in/v1/historical/contracts  ?exchange&underlying_symbol&expiry_date
  GET  https://api.groww.in/v1/historical/candles    ?exchange&segment&groww_symbol
                                                     &start_time&end_time&candle_interval
  POST https://api.groww.in/v1/token/api/access      (API key + secret -> daily access token)
  Instrument list: https://growwapi-assets.groww.in/instruments/instrument.csv

Groww's backtesting API covers expired F&O contracts back to 2020, so expiry
days replay fine. It needs a paid Groww Trade API plan; the free plan excludes
backtesting/historical data.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import threading
import time as _time
import uuid
from datetime import date, datetime, timedelta

import requests

from .base import Bar, Contract, Provider, ProviderError, IN_MARKET, CACHE_DIR

API = "https://api.groww.in/v1"
INSTRUMENT_CSV_URL = "https://growwapi-assets.groww.in/instruments/instrument.csv"
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX", "BANKEX"}
_SYMBOL_RE = re.compile(r"^(?P<ex>[A-Z]+)-(?P<und>.+)-(?P<exp>\d{1,2}[A-Za-z]{3}\d{2})-(?P<k>[\d.]+)-(?P<r>CE|PE)$")


class GrowwProvider(Provider):
    key = "groww"
    title = "India (NSE) — Groww Trade API (real data, paid API plan)"
    market = IN_MARKET
    real_data = True

    def __init__(self, settings: dict):
        super().__init__(settings)
        self.token = (settings.get("groww_access_token") or "").strip()
        self.api_key = (settings.get("groww_api_key") or "").strip()
        self.api_secret = (settings.get("groww_api_secret") or "").strip()
        self.expiry_days = int(settings.get("groww_expiry_days") or 45)
        self.strike_band = float(settings.get("groww_strike_band_pct") or 10) / 100.0
        self.exchange = "BSE" if str(settings.get("groww_exchange", "NSE")).upper() == "BSE" else "NSE"
        # NSE candles report volume as quantity (units); shown and capped in lots.
        self.option_volume_is_quantity = str(settings.get("groww_volume_is_quantity", "true")).lower() != "false"
        self._min_interval = 1.0 / max(float(settings.get("groww_calls_per_second") or 5), 0.1)
        self._lock = threading.Lock()
        self._next_ok = 0.0
        self._lots: dict[str, float] | None = None
        if not self.token and not (self.api_key and self.api_secret):
            raise ProviderError("Groww needs either an access token, or an API key + secret. "
                                "Add them in Settings (Groww → Trade API → API keys).")

    # ---------------------------------------------------------------- auth
    def _headers(self) -> dict:
        return {
            "x-request-id": str(uuid.uuid4()),
            "Authorization": "Bearer " + self._access_token(),
            "Accept": "application/json",
            "x-api-version": "1.0",
        }

    def _access_token(self) -> str:
        if self.token:
            return self.token
        ts = int(_time.time())
        checksum = hashlib.sha256((self.api_secret + str(ts)).encode()).hexdigest()
        try:
            resp = requests.post(f"{API}/token/api/access", timeout=20,
                                 headers={"Authorization": "Bearer " + self.api_key,
                                          "Content-Type": "application/json", "x-api-version": "1.0"},
                                 json={"key_type": "approval", "checksum": checksum, "timestamp": ts})
        except requests.RequestException as e:
            raise ProviderError(f"Could not reach Groww to create an access token: {e}")
        if not resp.ok:
            raise ProviderError(f"Groww refused to create an access token ({resp.status_code}): "
                                f"{resp.text[:200]}. If your key needs daily approval, approve it "
                                f"on Groww first, or paste an access token instead.")
        self.token = resp.json().get("token") or ""
        if not self.token:
            raise ProviderError("Groww returned no access token.")
        return self.token

    # ---------------------------------------------------------------- http
    def _get(self, path: str, params: dict) -> dict:
        for attempt in range(5):
            with self._lock:
                now = _time.monotonic()
                delay = self._next_ok - now
                self._next_ok = max(now, self._next_ok) + self._min_interval
            if delay > 0:
                _time.sleep(delay)
            try:
                resp = requests.get(f"{API}{path}", params=params, headers=self._headers(), timeout=30)
            except requests.RequestException as e:
                if attempt == 4:
                    raise ProviderError(f"Network error talking to Groww: {e}")
                _time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code == 429:
                self.status = "Groww rate limit hit — waiting…"
                _time.sleep(2 * (attempt + 1))
                continue
            try:
                body = resp.json()
            except ValueError:
                body = {}
            if resp.status_code in (401, 403):
                msg = (body.get("error") or {}).get("message") if isinstance(body, dict) else None
                raise ProviderError(f"Groww refused the request ({resp.status_code}){': ' + msg if msg else ''}. "
                                    f"Access tokens expire daily, and historical data needs a paid "
                                    f"Groww Trade API plan.")
            if isinstance(body, dict) and body.get("status") == "FAILURE":
                err = body.get("error") or {}
                raise ProviderError(f"Groww error {err.get('code', '')}: {err.get('message', resp.text[:200])}")
            if resp.status_code >= 400:
                raise ProviderError(f"Groww error {resp.status_code}: {resp.text[:200]}")
            return body.get("payload", body) if isinstance(body, dict) else {}
        raise ProviderError("Groww kept rate-limiting; try again shortly.")

    # ------------------------------------------------------------ parsing
    @staticmethod
    def _ts(v) -> int:
        """Candle timestamp: epoch s/ms, or ISO string (naive = IST)."""
        if isinstance(v, (int, float)):
            return int(v / 1000) if v > 1e11 else int(v)
        s = str(v).strip()
        if s.isdigit():
            return GrowwProvider._ts(int(s))
        dt = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IN_MARKET.tz)
        return int(dt.timestamp())

    @classmethod
    def parse_candles(cls, payload: dict) -> list[Bar]:
        rows = payload.get("candles") if isinstance(payload, dict) else payload
        out = []
        for c in rows or []:
            if isinstance(c, dict):
                t, o, h, l, cl = c.get("timestamp") or c.get("time"), c["open"], c["high"], c["low"], c["close"]
                v, oi = c.get("volume"), c.get("open_interest", c.get("oi"))
            else:
                t, o, h, l, cl = c[0], c[1], c[2], c[3], c[4]
                v = c[5] if len(c) > 5 else 0
                oi = c[6] if len(c) > 6 else None
            out.append(Bar(cls._ts(t), float(o), float(h), float(l), float(cl), float(v or 0),
                           float(oi) if oi is not None else None))
        return out

    def _candles(self, groww_symbol: str, segment: str, d: date) -> list[Bar]:
        m = self.market
        payload = self._get("/historical/candles", {
            "exchange": self.exchange, "segment": segment, "groww_symbol": groww_symbol,
            "start_time": f"{d.isoformat()} {m.open.strftime('%H:%M:%S')}",
            "end_time": f"{d.isoformat()} {m.close.strftime('%H:%M:%S')}",
            "candle_interval": "1minute",
        })
        return self.filter_session(self.parse_candles(payload), d)

    # -------------------------------------------------------- instruments
    def _lot_sizes(self) -> dict[str, float]:
        """groww_symbol / underlying -> lot size, from Groww's public instrument CSV."""
        if self._lots is not None:
            return self._lots
        path = CACHE_DIR / "groww" / f"instruments_{date.today().isoformat()}.csv"
        if not path.exists():
            self.status = "Downloading Groww instrument list…"
            try:
                resp = requests.get(INSTRUMENT_CSV_URL, timeout=120)
                resp.raise_for_status()
            except requests.RequestException as e:
                raise ProviderError(f"Could not download Groww's instrument list: {e}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(resp.content)
            for old in path.parent.glob("instruments_*.csv"):
                if old != path:
                    old.unlink(missing_ok=True)
        lots: dict[str, float] = {}
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                lot = r.get("lot_size")
                try:
                    lot_f = float(lot) if lot else 0.0
                except ValueError:
                    continue
                if lot_f <= 0:
                    continue
                if r.get("groww_symbol"):
                    lots[r["groww_symbol"]] = lot_f
                und = (r.get("underlying_symbol") or "").upper()
                if und and r.get("segment", "FNO") == "FNO":
                    lots.setdefault("UND:" + und, lot_f)
        self._lots = lots
        return lots

    def _lot_for(self, symbol: str, groww_symbol: str) -> float:
        lots = self._lot_sizes()
        # Expired contracts are no longer in the list: fall back to the underlying's lot size.
        return lots.get(groww_symbol) or lots.get("UND:" + symbol) or 0.0

    # ------------------------------------------------------------ provider
    def underlying_tradable_for(self, symbol: str) -> bool:
        return symbol.upper() not in INDICES

    def underlying_bars(self, symbol: str, d: date) -> list[Bar]:
        symbol = symbol.upper()
        self.status = f"Loading {symbol} minute candles for {d}…"
        gs = f"{self.exchange}-{symbol}"
        return self.cached_bars(d, f"und_{gs}", lambda: self._candles(gs, "CASH", d))

    def option_bars(self, c: Contract, d: date) -> list[Bar]:
        return self.cached_bars(d, f"opt_{c.id}", lambda: self._candles(c.id, "FNO", d))

    def contracts(self, symbol: str, d: date, ref_price: float) -> list[Contract]:
        symbol = symbol.upper()
        name = f"contracts_{symbol}_{self.expiry_days}_{self.strike_band}"
        hit = self.cache_get(d, name)
        if hit is not None:
            return [Contract(**c) for c in hit]
        last = d + timedelta(days=self.expiry_days)
        expiries: list[str] = []
        for year in sorted({d.year, last.year}):
            self.status = f"Loading {symbol} expiries ({year})…"
            p = self._get("/historical/expiries", {"exchange": self.exchange,
                                                   "underlying_symbol": symbol, "year": str(year)})
            expiries += [str(e)[:10] for e in (p.get("expiries") or [])]
        expiries = sorted({e for e in expiries if d.isoformat() <= e <= last.isoformat()})
        if not expiries:
            raise ProviderError(f"Groww returned no {symbol} expiries between {d} and {last}.")
        lo_k, hi_k = ref_price * (1 - self.strike_band), ref_price * (1 + self.strike_band)
        out: list[Contract] = []
        for e in expiries:
            self.status = f"Loading {symbol} contracts for {e}…"
            p = self._get("/historical/contracts", {"exchange": self.exchange,
                                                    "underlying_symbol": symbol, "expiry_date": e})
            for gs in p.get("contracts") or []:
                gs = gs.get("groww_symbol") if isinstance(gs, dict) else gs
                m = _SYMBOL_RE.match(str(gs))
                if not m:
                    continue
                k = float(m["k"])
                if not lo_k <= k <= hi_k:
                    continue
                right = "C" if m["r"] == "CE" else "P"
                label = f"{symbol} {datetime.fromisoformat(e).strftime('%d%b').upper()} {k:g} {m['r']}"
                out.append(Contract(gs, symbol, e, k, right, self._lot_for(symbol, gs), label))
        if not out:
            raise ProviderError(f"No {symbol} option contracts found near {ref_price:,.0f}.")
        self.cache_put(d, name, [c.__dict__ for c in out])
        return out
